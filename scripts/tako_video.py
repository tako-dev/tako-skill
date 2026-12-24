#!/usr/bin/env python3
"""Tako video helper. Uses only the Python standard library; no automatic retries."""
import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

SUBMIT_PATHS = {'generate': '/v1/videos/generations',
                'edit': '/v1/videos/edits',
                'extend': '/v1/videos/extensions'}
STATUSES_PATH = '/v1/videos/{task_id}'
CONTENT_PATH = '/v1/videos/{task_id}/content'
LOCAL_VIDEO_MAX_BYTES = 20 * 1024 * 1024
SUCCESS_STATES = {'success', 'succeeded', 'done', 'completed', 'finished', 'ok'}
FAILURE_STATES = {'failure', 'failed', 'error', 'cancelled', 'canceled', 'rejected', 'expired'}
DEFAULT_VIDEO_MODEL = 'grok-imagine-video-1.5'
MODEL_ALIASES = {'grok-imagine-video': 'grok-imagine-video-1.5'}

try:
    from tako_catalog import lookup_cached_mcp_default, lookup_cached_model_spec
except ImportError:  # pragma: no cover - standalone fallback
    def lookup_cached_model_spec(base, model_id):
        return None

    def lookup_cached_mcp_default(base, slot, fallback):
        return fallback


class NoAPIRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('API redirect refused; check TAKO_BASE_URL')


def task_id_of(payload):
    if isinstance(payload, list):
        for entry in payload:
            found = task_id_of(entry)
            if found:
                return found
        return None
    if not isinstance(payload, dict):
        return None
    for key in ('id', 'task_id'):
        if payload.get(key):
            return str(payload[key])
    for key in ('task', 'data'):
        found = task_id_of(payload.get(key))
        if found:
            return found
    return None


def status_of(payload):
    if isinstance(payload, list):
        for entry in payload:
            found = status_of(entry)
            if found:
                return found
        return None
    if not isinstance(payload, dict):
        return None
    for key in ('status', 'state', 'task_status'):
        if payload.get(key):
            return str(payload[key])
    for key in ('task', 'data'):
        found = status_of(payload.get(key))
        if found:
            return found
    return None


def fetch(request, timeout):
    opener = urllib.request.build_opener(NoAPIRedirect())
    try:
        with opener.open(request, timeout=timeout) as resp:
            return resp.read(), resp.headers.get('Content-Type', '')
    except urllib.error.HTTPError as error:
        raise ValueError(f'Tako HTTP {error.code}: {http_message(error)}')


def http_message(error):
    try:
        message = json.loads(error.read()).get('error', {})
        if isinstance(message, dict):
            return message.get('message', 'request rejected')
        return str(message)
    except (ValueError, AttributeError):
        return 'request rejected'


def post_json(base, path, key, body, timeout):
    request = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, method='POST')
    payload, _ = fetch(request, timeout)
    return json.loads(payload)


def get_json(base, path, key, timeout):
    request = urllib.request.Request(base + path, headers={'Authorization': 'Bearer ' + key})
    payload, _ = fetch(request, timeout)
    return json.loads(payload)


def find_video_item(node):
    if isinstance(node, list):
        for entry in node:
            found = find_video_item(entry)
            if found:
                return found
        return None
    if not isinstance(node, dict):
        return None
    if node.get('b64_json') or node.get('url') or node.get('video_url'):
        return node
    for field in ('data', 'video', 'task', 'output'):
        found = find_video_item(node.get(field))
        if found:
            return found
    return None


def get_content(base, task_id, key, timeout):
    request = urllib.request.Request(base + CONTENT_PATH.format(task_id=task_id),
                                   headers={'Authorization': 'Bearer ' + key})
    payload, content_type = fetch(request, timeout)
    if content_type.split(';')[0].strip() != 'application/json':
        return payload
    item = find_video_item(json.loads(payload))
    if not item:
        raise ValueError('content response contains no video bytes or URL')
    if item.get('b64_json'):
        return base64.b64decode(item['b64_json'], validate=True)
    # Deliberately unauthenticated: never send the Tako key to a video CDN.
    with urllib.request.urlopen(item.get('url') or item.get('video_url'), timeout=timeout) as resp:
        return resp.read()


def save_video(data, target):
    if not data:
        raise ValueError('downloaded video is empty')
    if len(data) < 12 or data[4:8] != b'ftyp':
        raise ValueError('downloaded output is not a recognized MP4/MOV video')
    path = Path(target).with_suffix('.mp4')
    if path.exists():
        raise ValueError(f'output already exists: {path}; choose a new --save-video path')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as file:
        file.write(data)
    return str(path)


def reference_image_value(source):
    if source.startswith('http://') or source.startswith('https://'):
        return source
    image = Path(source).read_bytes()
    mime = mimetypes.guess_type(source)[0] or 'application/octet-stream'
    if mime not in ('image/png', 'image/jpeg', 'image/webp'):
        raise ValueError('reference must be PNG, JPEG or WebP')
    return f'data:{mime};base64,' + base64.b64encode(image).decode()


def video_value(source):
    if source.startswith('http://') or source.startswith('https://'):
        return source
    path = Path(source)
    data = path.read_bytes()
    if len(data) > LOCAL_VIDEO_MAX_BYTES:
        raise ValueError(f'local video exceeds {LOCAL_VIDEO_MAX_BYTES // 1024 // 1024}MB; '
                         'upload it to a public URL and pass that instead')
    if len(data) < 12 or data[4:8] != b'ftyp':
        raise ValueError('input video must be an MP4/MOV file (ftyp header)')
    return 'data:video/mp4;base64,' + base64.b64encode(data).decode()


def task_mode(args):
    if args.edit_video:
        return 'edit'
    if args.extend_video:
        return 'extend'
    return 'generate'


def is_google_flow_model(model):
    return model.strip().lower().startswith('omni-1.2')


def is_seedance_model(model):
    return 'seedance' in model.strip().lower()


def is_happywan_model(model):
    return model.strip().lower().startswith('happywan')


def is_kling_45_model(model):
    return model.strip().lower().startswith('kling-4.5')


def is_muse_video_model(model):
    return model.strip().lower().startswith('muse-video')


def is_pixverse_v7_model(model):
    return model.strip().lower().startswith('pixverse-v7')


def lookup_video_media_spec(base, model):
    entry = lookup_cached_model_spec(base, model)
    if not isinstance(entry, dict):
        return None
    media_spec = entry.get('media_spec')
    if not isinstance(media_spec, dict):
        return None
    video_spec = media_spec.get('video')
    return video_spec if isinstance(video_spec, dict) else None


def resolved_model_options(args, base=None):
    effective_base = (base or os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech')).rstrip('/')
    raw_model = args.model or lookup_cached_mcp_default(effective_base, 'video', DEFAULT_VIDEO_MODEL)
    model = MODEL_ALIASES.get(raw_model, raw_model)
    video_spec = lookup_video_media_spec(effective_base, model)
    if video_spec:
        default_dur = video_spec.get('default_duration')
        if not isinstance(default_dur, int) or default_dur == 0:
            default_dur = 8 if is_google_flow_model(model) else 5
        default_res = str(video_spec.get('default_resolution') or '').strip()
        if not default_res:
            default_res = '720p' if (is_google_flow_model(model) or is_seedance_model(model) or is_happywan_model(model)) else '480p'
        duration = args.duration if args.duration is not None else default_dur
        resolution = args.resolution if args.resolution is not None else default_res
        return model, duration, resolution

    flow_model = is_google_flow_model(model)
    kling45_model = is_kling_45_model(model)
    hd_default_model = (
        flow_model
        or is_seedance_model(model)
        or is_happywan_model(model)
        or is_muse_video_model(model)
        or is_pixverse_v7_model(model)
    )
    duration = args.duration if args.duration is not None else (8 if flow_model else 5)
    if args.resolution is not None:
        resolution = args.resolution
    elif kling45_model:
        resolution = '1080p'
    elif hd_default_model:
        resolution = '720p'
    else:
        resolution = '480p'
    return model, duration, resolution


def _duration_bounds(spec):
    """Top-level min_duration/max_duration, with the retired nested object as fallback."""
    if not isinstance(spec, dict):
        return None, None
    min_d = spec.get('min_duration')
    max_d = spec.get('max_duration')
    if min_d is None and max_d is None:
        nested = spec.get('durations')
        if isinstance(nested, dict):
            min_d = nested.get('min')
            max_d = nested.get('max')
    if isinstance(min_d, (int, float)) and isinstance(max_d, (int, float)) and (min_d or max_d):
        return int(min_d), int(max_d)
    return None, None


def _discrete_durations(spec):
    """Flat durations array. The retired {values: [...]} object is still accepted."""
    if not isinstance(spec, dict):
        return []
    values = spec.get('durations')
    if isinstance(values, dict):
        values = values.get('values')
    if not isinstance(values, list):
        return []
    return [int(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]


def validate_duration_spec(duration, video_spec, label='--duration'):
    """Validate duration against the live VideoMediaSpec.

    Live catalog entries are duration_mode=range with top-level min_duration and
    max_duration (durations omitted). A flat durations array is the discrete form.
    The retired nested {values, min, max} object is still accepted.
    """
    if not isinstance(video_spec, dict):
        return None
    supports_auto = bool(video_spec.get('supports_auto_duration'))
    if duration == -1:
        if supports_auto:
            return None
        return f'{label} -1 is only allowed when the model supports auto duration'
    allowed = _discrete_durations(video_spec)
    min_d, max_d = _duration_bounds(video_spec)
    mode = str(video_spec.get('duration_mode') or '').strip().lower()
    # Live models declare duration_mode=range with top-level bounds and no durations
    # array. A leftover list must not hide those bounds or reject in-range values.
    if mode == 'range' and min_d is not None and max_d is not None:
        if not min_d <= duration <= max_d:
            if supports_auto:
                return f'{label} must be -1 or between {min_d} and {max_d} seconds'
            return f'{label} must be between {min_d} and {max_d} seconds'
        return None
    if allowed and duration not in allowed:
        allowed_str = ', '.join(str(x) for x in allowed)
        if supports_auto:
            allowed_str = '-1, ' + allowed_str
        return f'{label} must be one of [{allowed_str}] seconds'
    if min_d is not None and max_d is not None and not min_d <= duration <= max_d:
        if supports_auto:
            return f'{label} must be -1 or between {min_d} and {max_d} seconds'
        return f'{label} must be between {min_d} and {max_d} seconds'
    return None


def generate(args, base, key):
    raw_model = args.model or lookup_cached_mcp_default(base, 'video', DEFAULT_VIDEO_MODEL)
    model, duration, resolution = resolved_model_options(args, base=base)
    if model != raw_model:
        print(f'model {raw_model!r} is deprecated; submitting as {model!r}', file=sys.stderr)
    mode = task_mode(args)
    body = {'model': model,
            'duration': duration, 'resolution': resolution}
    if args.prompt:
        body['prompt'] = args.prompt
    if args.aspect_ratio:
        body['aspect_ratio'] = args.aspect_ratio
    if getattr(args, 'watermark', None) is not None:
        body['watermark'] = args.watermark
    if getattr(args, '_extra_dict', None):
        body.update(args._extra_dict)
    if mode == 'generate':
        if args.image:
            body['image'] = reference_image_value(args.image)
        if args.last_frame:
            body['last_frame'] = reference_image_value(args.last_frame)
        if args.ref_image:
            values = [reference_image_value(source) for source in args.ref_image]
            body['reference_images'] = [{'url': value} for value in values]
            body['reference_image_urls'] = values
    else:
        body['mode'] = mode
        source = args.edit_video if mode == 'edit' else args.extend_video
        body['video'] = {'url': video_value(source)}
    submitted = post_json(base, SUBMIT_PATHS[mode], key, body, args.timeout)
    if submitted.get('error'):
        raise ValueError('API returned an error; inspect the response and do not retry blindly')
    task_id = task_id_of(submitted)
    if not task_id:
        raise ValueError('submit response contains no task id; inspect the saved response')
    # Persist the submitted response first so the task can be recovered without regenerating.
    if args.out:
        Path(args.out).write_text(json.dumps(submitted, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Submitted video task: ' + task_id, file=sys.stderr)
    deadline = time.monotonic() + args.max_wait
    last_status = None
    while True:
        status_payload = get_json(base, STATUSES_PATH.format(task_id=task_id), key, args.timeout)
        status = (status_of(status_payload) or '').lower()
        if status and status != last_status:
            print(f'Task {task_id} status: {status}', file=sys.stderr)
            last_status = status
        if status in SUCCESS_STATES:
            break
        if status in FAILURE_STATES:
            raise ValueError(f'video task {task_id} failed with status {status!r}; '
                             'inspect the saved task JSON before paying for another run')
        if time.monotonic() + args.poll_interval > deadline:
            raise ValueError(f'video task {task_id} still {status or "pending"} after --max-wait '
                             f'{args.max_wait:g}s; finish it later with `tako-video.sh status {task_id}`')
        time.sleep(args.poll_interval)
    return task_id


def status_command(args, base, key):
    task_id = args.task_id
    if task_id is None:
        task_id = task_id_of(json.loads(Path(args.task_json).read_text(encoding='utf-8')))
        if not task_id:
            raise ValueError(f'no task id in {args.task_json}')
    payload = get_json(base, STATUSES_PATH.format(task_id=task_id), key, args.timeout)
    status = status_of(payload)
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False) + '\n', encoding='utf-8')
    elif not args.save_video:
        print(json.dumps(payload, ensure_ascii=False))
    if args.save_video and (status or '').lower() not in SUCCESS_STATES:
        raise ValueError(f'task {task_id} status is {status or "unknown"}, not finished; '
                         'no video downloaded')
    return task_id if args.save_video else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='command', required=True)
    gen = modes.add_parser('generate', help='submit a video task, poll it and save the MP4')
    gen.add_argument('prompt', nargs='?',
                     help='prompt; optional only when both --image and --last-frame are given')
    gen.add_argument('--model', default=None, help=f'video model (default: {DEFAULT_VIDEO_MODEL} or catalog preset)')
    gen.add_argument('--duration', type=int, default=None)
    gen.add_argument('--resolution', default=None)
    gen.add_argument('--aspect-ratio')
    gen.add_argument('--image', help='optional first-frame/reference image path or URL for image-to-video')
    gen.add_argument('--last-frame',
                     help='optional last-frame image path or URL; combine with --image for frame interpolation')
    gen.add_argument('--ref-image', action='append', default=[], metavar='IMAGE',
                     help='consistency reference image path or URL; repeat for multiple, '
                          'cite them in the prompt as @image0, @image1, ...')
    gen.add_argument('--edit-video', metavar='MP4',
                     help='edit an existing MP4 (path or URL) with a natural-language prompt')
    gen.add_argument('--extend-video', metavar='MP4',
                     help='seamlessly continue an existing MP4 (path or URL) by --duration seconds')
    wm = gen.add_mutually_exclusive_group()
    wm.add_argument('--watermark', dest='watermark', action='store_true', default=None,
                    help='enable visible watermark on models that support it')
    wm.add_argument('--no-watermark', dest='watermark', action='store_false',
                    help='disable visible watermark on models that support it')
    gen.add_argument('--extra-json', help='JSON object of extra model-specific fields to merge into request body')
    gen.add_argument('--poll-interval', type=float, default=5)
    gen.add_argument('--max-wait', type=float, default=1200)
    gen.add_argument('--out', help='save submitted task JSON')
    gen.add_argument('--save-video', help='save the finished MP4; never overwrites')
    gen.add_argument('--timeout', type=float, default=240)
    stat = modes.add_parser('status', help='read a task status or download a finished video')
    stat.add_argument('task_id', nargs='?', help='task id; or use --task-json')
    stat.add_argument('--task-json', help='JSON file saved by generate --out')
    stat.add_argument('--out', help='save status JSON')
    stat.add_argument('--save-video', help='download the MP4 when the task succeeded')
    stat.add_argument('--timeout', type=float, default=240)
    args = parser.parse_args()
    key = os.environ.get('TAKO_API_KEY', '')
    if not key:
        parser.error('TAKO_API_KEY is required; create a user token in the Tako console')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.command == 'generate':
        args._extra_dict = None
        if args.extra_json:
            try:
                parsed_extra = json.loads(args.extra_json)
            except ValueError as exc:
                parser.error(f'--extra-json must be valid JSON: {exc}')
            if not isinstance(parsed_extra, dict):
                parser.error('--extra-json must decode to a JSON object')
            args._extra_dict = parsed_extra
        if args.edit_video and args.extend_video:
            parser.error('--edit-video and --extend-video are mutually exclusive')
        mode = task_mode(args)
        base = os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech').rstrip('/')
        model, duration, resolution = resolved_model_options(args, base=base)
        video_spec = lookup_video_media_spec(base, model)
        if video_spec:
            modes = set(video_spec.get('modes') or [])
            if mode == 'edit' and modes and 'video_edit' not in modes:
                parser.error(f'{model} does not support --edit-video')
            if mode == 'extend' and modes and 'video_extend' not in modes:
                parser.error(f'{model} does not support --extend-video')
            if mode == 'generate':
                if args.last_frame and modes and 'first_last_frame' not in modes:
                    parser.error(f'{model} does not support --last-frame')
                if args.last_frame and video_spec.get('requires_first_frame_for_last') and not args.image:
                    parser.error(f'{model} requires --image when --last-frame is provided')
                if args.ref_image:
                    # Live mode name is reference_to_video. multi_reference is the image-mode
                    # name and an older client alias; accept either so cached specs keep working.
                    if modes and 'reference_to_video' not in modes and 'multi_reference' not in modes:
                        parser.error(f'{model} does not support --ref-image')
                    max_refs = int(video_spec.get('max_reference_images') or 0)
                    if max_refs > 0 and len(args.ref_image) > max_refs:
                        parser.error(f'{model} supports at most {max_refs} --ref-image inputs')
            dur_err = validate_duration_spec(
                duration,
                video_spec,
                label='--extend-video duration' if mode == 'extend' else '--duration',
            )
            if dur_err:
                parser.error(f'{dur_err} for {model}')
            elif mode == 'extend' and _duration_bounds(video_spec) == (None, None) \
                    and not _discrete_durations(video_spec) and not 2 <= duration <= 10:
                parser.error('--extend-video continues for 2 to 10 seconds; adjust --duration')
            allowed_res = [str(r) for r in (video_spec.get('resolutions') or []) if str(r).strip()]
            if args.resolution and allowed_res and resolution not in allowed_res:
                parser.error(f"{model} resolution must be one of {allowed_res}")
            allowed_ar = [str(a) for a in (video_spec.get('aspect_ratios') or []) if str(a).strip()]
            if args.aspect_ratio and allowed_ar and args.aspect_ratio not in allowed_ar:
                parser.error(f"{model} aspect ratio must be one of {allowed_ar}")
        else:
            flow_model = is_google_flow_model(model)
            seedance_model = is_seedance_model(model)
            happywan_model = is_happywan_model(model)
            grok_model = model.strip().lower().startswith('grok-imagine-video')
            if (flow_model or seedance_model or happywan_model or is_kling_45_model(model) or is_pixverse_v7_model(model)) and mode != 'generate':
                parser.error(f'{model} does not support --{mode}-video')
            if mode == 'extend':
                max_ext = 30 if is_muse_video_model(model) else 10
                min_ext = 4 if is_muse_video_model(model) else 2
                if not min_ext <= duration <= max_ext:
                    parser.error(f'--extend-video continues for {min_ext} to {max_ext} seconds; adjust --duration')
            elif flow_model:
                if not 3 <= duration <= 15:
                    parser.error('--duration must be between 3 and 15 seconds for ' + model)
            elif seedance_model:
                max_seedance = 30 if ('2.5' in model or '2.6' in model) else 15
                allow_auto = '2.6' in model
                if not ((allow_auto and duration == -1) or (4 <= duration <= max_seedance)):
                    if allow_auto:
                        parser.error(f'--duration must be -1 or between 4 and {max_seedance} seconds for {model}')
                    parser.error(f'--duration must be between 4 and {max_seedance} seconds for {model}')
            elif is_kling_45_model(model):
                if not 3 <= duration <= 45:
                    parser.error(f'--duration must be between 3 and 45 seconds for {model}')
            elif is_muse_video_model(model):
                if not 4 <= duration <= 30:
                    parser.error(f'--duration must be between 4 and 30 seconds for {model}')
            elif is_pixverse_v7_model(model):
                if not 3 <= duration <= 60:
                    parser.error(f'--duration must be between 3 and 60 seconds for {model}')
            elif happywan_model:
                if duration != -1 and not 2 <= duration <= 45:
                    parser.error('--duration must be -1 or between 2 and 45 seconds for ' + model)
            elif grok_model:
                if not 1 <= duration <= 15:
                    parser.error('--duration must be between 1 and 15 seconds')
            elif duration != -1 and duration < 1:
                parser.error('--duration must be positive (or -1 if supported)')
            if flow_model and len(args.ref_image) > 5:
                parser.error(f'{model} supports at most 5 --ref-image inputs')
            if flow_model and args.last_frame and not args.image:
                parser.error(f'{model} requires --image when --last-frame is provided')
        if mode != 'generate':
            if args.image or args.last_frame or args.ref_image:
                parser.error('--image/--last-frame/--ref-image only apply to new generations, '
                             'not --edit-video/--extend-video')
            if not args.prompt:
                parser.error(f'--{mode}-video needs a prompt describing the change')
        else:
            if not args.prompt and not (args.image and args.last_frame):
                parser.error('prompt is required unless --image and --last-frame '
                             'lock both the first and last frame')
        if args.poll_interval <= 0 or args.max_wait <= 0:
            parser.error('--poll-interval and --max-wait must be positive')
        if args.save_video and Path(args.save_video).with_suffix('.mp4').exists():
            parser.error('output already exists; choose a new --save-video path')
    else:
        if not args.task_id and not args.task_json:
            parser.error('status needs a task_id argument or --task-json')
        if args.save_video and Path(args.save_video).with_suffix('.mp4').exists():
            parser.error('output already exists; choose a new --save-video path')
    try:
        base = os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech').rstrip('/')
        if args.command == 'generate':
            task_id = generate(args, base, key)
        else:
            task_id = status_command(args, base, key)
        if task_id and args.save_video:
            data = get_content(base, task_id, key, args.timeout)
            print('Saved video: ' + save_video(data, args.save_video), file=sys.stderr)
    except urllib.error.HTTPError as error:
        print(f'Tako HTTP {error.code}: {http_message(error)}'.replace(key, '[redacted]'), file=sys.stderr)
        return 1
    except (ValueError, OSError, urllib.error.URLError, KeyError) as error:
        print(str(error).replace(key, '[redacted]'), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
