#!/usr/bin/env python3
"""Tako image helper. Uses only the Python standard library; no automatic retries."""
import argparse
import base64
import concurrent.futures
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request
import uuid

DEFAULT_MODEL = 'gpt-image-2.5-sunburst'
MAX_PARALLEL_MODELS = 4
ALLOWED_IMAGE_MIMES = ('image/png', 'image/jpeg', 'image/webp')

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


def collect_image_paths(args):
    paths = []
    if args.command == 'edit':
        pos_image = getattr(args, '_pos_image', None)
        if pos_image:
            paths.append(pos_image)
    for extra in getattr(args, 'image', None) or []:
        if extra:
            paths.append(extra)
    return paths


def read_image_file(path_str, allowed_mimes=ALLOWED_IMAGE_MIMES, label='reference'):
    path = Path(path_str)
    data = path.read_bytes()
    mime = mimetypes.guess_type(str(path))[0] or 'application/octet-stream'
    if mime not in allowed_mimes:
        raise ValueError(f'{label} must be {"/".join(m.split("/")[1].upper() for m in allowed_mimes)}')
    return path, mime, data


def lookup_image_catalog_entry(args):
    base = os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech').rstrip('/')
    entry = lookup_cached_model_spec(base, getattr(args, 'model', ''))
    return entry if isinstance(entry, dict) else None


def build_request(args):
    image_paths = collect_image_paths(args)
    loaded_images = [read_image_file(p, ALLOWED_IMAGE_MIMES, 'reference') for p in image_paths]
    mask_data = None
    if getattr(args, 'mask', None):
        if not loaded_images:
            raise ValueError('--mask requires at least one reference image')
        mask_data = read_image_file(args.mask, ('image/png',), '--mask')

    cat_entry = lookup_image_catalog_entry(args)
    img_spec = ((cat_entry or {}).get('media_spec') or {}).get('image') if cat_entry else None
    if isinstance(img_spec, dict):
        modes = set(img_spec.get('modes') or [])
        if loaded_images and modes and not ({'image_edit', 'multi_reference', 'inpaint_mask'} & modes):
            raise ValueError(f'{args.model} does not support reference image editing')
        if mask_data is not None and modes and 'inpaint_mask' not in modes:
            raise ValueError(f'{args.model} does not support --mask')
        max_refs = int(img_spec.get('max_reference_images') or 0)
        if max_refs > 0 and len(loaded_images) > max_refs:
            raise ValueError(f'{args.model} supports at most {max_refs} reference images')
        # Live field is max_count. max_outputs is the retired client name; honor it
        # only when the live field is absent so older caches still clamp.
        raw_max = img_spec.get('max_count')
        if raw_max in (None, ''):
            raw_max = img_spec.get('max_outputs')
        try:
            max_count = int(raw_max or 0)
        except (TypeError, ValueError):
            max_count = 0
        if max_count > 0 and args.n > max_count:
            raise ValueError(f'{args.model} supports at most --n {max_count}')

    cat_endpoints = set((cat_entry or {}).get('endpoints') or [])
    is_gemini_native_image = (
        ('gemini' in cat_endpoints and 'image-generation' not in cat_endpoints)
        or (args.model.startswith('gemini-') and '-image' in args.model)
    )
    if is_gemini_native_image:
        if args.n != 1:
            raise ValueError('Gemini image requests require --n 1')
        if mask_data is not None:
            raise ValueError('Gemini native generateContent does not support --mask')
        parts = [{'text': args.prompt}]
        for _, mime, data in loaded_images:
            parts.append({'inlineData': {'mimeType': mime, 'data': base64.b64encode(data).decode()}})
        config = {'responseModalities': ['TEXT', 'IMAGE']}
        if args.size:
            ratios = {'1024x1024': '1:1', '1536x1024': '3:2', '1024x1536': '2:3', '1792x1024': '16:9', '1024x1792': '9:16'}
            ratio = ratios.get(args.size, args.size if ':' in args.size else None)
            if ratio is None:
                raise ValueError('use a supported aspect ratio for Gemini --size, e.g. 16:9')
            config['imageConfig'] = {'aspectRatio': ratio}
        body = {'contents': [{'role': 'user', 'parts': parts}], 'generationConfig': config}
        if getattr(args, '_extra_dict', None):
            body.update(args._extra_dict)
        return f'/v1beta/models/{args.model}:generateContent', json.dumps(body).encode(), 'application/json'

    fields = {'model': args.model, 'prompt': args.prompt, 'n': args.n, 'response_format': 'b64_json'}
    if args.size:
        fields['size'] = args.size
    for opt_key in ('aspect_ratio', 'upscale', 'thinking', 'background', 'output_format', 'quality'):
        val = getattr(args, opt_key, None)
        if val is not None:
            fields[opt_key] = val
    if getattr(args, 'watermark', None) is not None:
        fields['watermark'] = args.watermark
    if getattr(args, 'seed', None) is not None:
        fields['seed'] = args.seed
    if getattr(args, 'guidance_scale', None) is not None:
        fields['guidance_scale'] = args.guidance_scale
    if getattr(args, '_extra_dict', None):
        fields.update(args._extra_dict)

    if not loaded_images:
        return '/v1/images/generations', json.dumps(fields).encode(), 'application/json'

    if args.model.startswith('grok-imagine-image') and mask_data is None:
        # Grok upstream drops response_format on multipart edits, so send JSON images[].
        fields['images'] = [
            {'image_url': f'data:{mime};base64,' + base64.b64encode(data).decode()}
            for _, mime, data in loaded_images
        ]
        return '/v1/images/edits', json.dumps(fields).encode(), 'application/json'

    boundary = 'tako-image-' + uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        if isinstance(value, bool):
            serialized = 'true' if value else 'false'
        elif isinstance(value, (dict, list)):
            serialized = json.dumps(value, ensure_ascii=False)
        else:
            serialized = str(value)
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{serialized}\r\n'.encode())

    field_name = 'image' if len(loaded_images) == 1 else 'image[]'
    for idx, (path, mime, data) in enumerate(loaded_images):
        suffix = path.suffix or '.png'
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field_name}"; '
            f'filename="reference-{idx + 1}{suffix}"\r\nContent-Type: {mime}\r\n\r\n'.encode()
        )
        chunks.append(data)
        chunks.append(b'\r\n')

    if mask_data is not None:
        mask_path, mask_mime, mask_bytes = mask_data
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="mask"; '
            f'filename="mask{mask_path.suffix or ".png"}"\r\nContent-Type: {mask_mime}\r\n\r\n'.encode()
        )
        chunks.append(mask_bytes)
        chunks.append(b'\r\n')

    chunks.append(f'--{boundary}--\r\n'.encode())
    return '/v1/images/edits', b''.join(chunks), 'multipart/form-data; boundary=' + boundary


def image_outputs(response):
    if 'candidates' in response:
        return [{'b64_json': part['inlineData']['data']} for candidate in response['candidates']
                for part in candidate.get('content', {}).get('parts', [])
                if part.get('inlineData', {}).get('mimeType', '').startswith('image/')]
    return response.get('data', [])


def save_images(outputs, target, timeout):
    paths = []
    for i, item in enumerate(outputs):
        if item.get('b64_json'):
            data = base64.b64decode(item['b64_json'], validate=True)
        elif item.get('url'):
            # Deliberately unauthenticated: never send the Tako key to an image CDN.
            with urllib.request.urlopen(item['url'], timeout=timeout) as resp:
                data = resp.read()
        else:
            raise ValueError('response contains no image bytes or URL')
        if data.startswith(b'\x89PNG\r\n\x1a\n'):
            suffix = '.png'
        elif data.startswith(b'\xff\xd8\xff'):
            suffix = '.jpg'
        elif data.startswith(b'RIFF') and data[8:12] == b'WEBP':
            suffix = '.webp'
        else:
            raise ValueError('downloaded output is not a recognized PNG, JPEG or WebP image')
        path = Path(target)
        if len(outputs) > 1:
            path = path.with_name(f'{path.stem}-{i + 1}{suffix}')
        else:
            path = path.with_suffix(suffix)
        if path.exists():
            raise ValueError(f'output already exists: {path}; choose a new --save-image path')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as file:
            file.write(data)
        paths.append(str(path))
    return paths


def model_slug(model):
    """Filesystem-safe model identifier used to keep parallel outputs distinct."""
    slug = re.sub(r'[^a-z0-9.]+', '-', model.strip().lower()).strip('-')
    return slug or 'model'


def resolve_models(args, base=None):
    """--model and --models are mutually exclusive (exit 2 when both given); returns the deduped --models list or a single-model list."""
    if args.models:
        models = []
        for raw in args.models.split(','):
            model = raw.strip()
            if model and model not in models:
                models.append(model)
        if len(models) > MAX_PARALLEL_MODELS:
            raise ValueError(f'--models supports at most {MAX_PARALLEL_MODELS} models per call')
        if models:
            return models
    effective_base = (base or os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech')).rstrip('/')
    default_model = lookup_cached_mcp_default(effective_base, 'image', DEFAULT_MODEL)
    return [args.model or default_model]


def run_one(args, key, model, suffix=None):
    """Run one paid request. Never retries; per-model failures are returned, not raised."""
    model_args = argparse.Namespace(**vars(args))
    model_args.model = model
    result = {'model': model, 'ok': False}
    try:
        path, body, content_type = build_request(model_args)
        base = os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech').rstrip('/')
        req = urllib.request.Request(base + path, data=body, headers={
            'Authorization': 'Bearer ' + key, 'Content-Type': content_type}, method='POST')
        opener = urllib.request.build_opener(NoAPIRedirect())
        with opener.open(req, timeout=model_args.timeout) as resp:
            response = json.load(resp)
        outputs = image_outputs(response)
        if response.get('error') or not outputs:
            raise ValueError('API returned an error or no image; inspect the response and do not retry blindly')
        saved = []
        # Retain a successful response before a CDN download failure, so no regeneration is needed.
        if model_args.out:
            out_path = Path(model_args.out)
            if suffix:
                out_path = out_path.with_name(f'{out_path.stem}-{suffix}{out_path.suffix}')
            out_path.write_text(json.dumps(response, ensure_ascii=False) + '\n', encoding='utf-8')
            result['out_path'] = str(out_path)
        if model_args.save_image:
            image_path = Path(model_args.save_image)
            if suffix:
                image_path = image_path.with_name(f'{image_path.stem}-{suffix}{image_path.suffix}')
            for saved_path in save_images(outputs, image_path, model_args.timeout):
                print('Saved image: ' + saved_path, file=sys.stderr)
                saved.append(saved_path)
        result.update(ok=True, saved_paths=saved, response=response)
    except urllib.error.HTTPError as error:
        try:
            message = json.loads(error.read()).get('error', {})
            if isinstance(message, dict):
                message = message.get('message', 'request rejected')
        except (ValueError, AttributeError):
            message = 'request rejected'
        result['error'] = f'Tako HTTP {error.code}: {str(message).replace(key, "[redacted]")}'
    except (ValueError, OSError, urllib.error.URLError) as error:
        result['error'] = str(error).replace(key, '[redacted]')
    return result


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='command', required=True)
    for name in ('generate', 'edit'):
        mode = modes.add_parser(name)
        if name == 'edit':
            mode.add_argument(
                'inputs',
                nargs='+',
                help='either `<image> <prompt>` or `<prompt>` combined with repeatable --image',
            )
        else:
            mode.add_argument('prompt')
        mode.add_argument('--image', action='append', default=[], metavar='PATH',
                          help='reference image path; repeat for multi-reference editing')
        mode.add_argument('--mask', metavar='PNG',
                          help='PNG mask path for inpainting (transparent alpha=0 marks edit region)')
        mode.add_argument('--model', help=f'single image model (default: {DEFAULT_MODEL}; discover live via tako-catalog.sh)')
        mode.add_argument('--models', help='comma-separated 2-4 image models; renders the same prompt in parallel for comparison')
        mode.add_argument('--n', type=int, default=1)
        mode.add_argument('--size')
        mode.add_argument('--aspect-ratio', help='aspect ratio for models that support it (e.g. 16:9, 9:16, 1:1)')
        mode.add_argument('--upscale', choices=['1k', '2k', '4k'], help='resolution tier for models that support upscale')
        mode.add_argument('--thinking', choices=['low', 'medium', 'high'], help='thinking level for reasoning image models')
        mode.add_argument('--background', choices=['auto', 'opaque', 'transparent'], help='background transparency mode')
        mode.add_argument('--output-format', choices=['png', 'jpeg', 'webp'], help='output image encoding format')
        mode.add_argument('--quality', choices=['auto', 'low', 'medium', 'high', 'standard', 'hd'], help='output quality level')
        wm = mode.add_mutually_exclusive_group()
        wm.add_argument('--watermark', dest='watermark', action='store_true', default=None, help='enable visible watermark')
        wm.add_argument('--no-watermark', dest='watermark', action='store_false', help='disable visible watermark')
        mode.add_argument('--seed', type=int, help='random seed for reproducible generations')
        mode.add_argument('--guidance-scale', type=float, help='prompt guidance scale')
        mode.add_argument('--extra-json', help='JSON object of extra model-specific fields to merge into request payload')
        mode.add_argument('--out', help='save response JSON')
        mode.add_argument('--save-image', help='save image file(s); extension follows actual bytes')
        mode.add_argument('--timeout', type=float, default=240)
    args = parser.parse_args()

    if args.command == 'edit':
        if len(args.inputs) == 1:
            args._pos_image = None
            args.prompt = args.inputs[0]
            if not args.image:
                parser.error('edit requires either `<image> <prompt>` or at least one `--image PATH`')
        elif len(args.inputs) == 2:
            args._pos_image = args.inputs[0]
            args.prompt = args.inputs[1]
        else:
            parser.error('edit accepts at most two positional arguments (`<image> <prompt>`); pass additional images via --image')
    else:
        args._pos_image = None

    args._extra_dict = None
    if args.extra_json:
        try:
            parsed_extra = json.loads(args.extra_json)
        except ValueError as exc:
            parser.error(f'--extra-json must be valid JSON: {exc}')
        if not isinstance(parsed_extra, dict):
            parser.error('--extra-json must decode to a JSON object')
        args._extra_dict = parsed_extra

    return parser, args


def main():
    parser, args = parse_args()
    key = os.environ.get('TAKO_API_KEY', '')
    if not key:
        parser.error('TAKO_API_KEY is required; create a user token in the Tako console')
    if not 1 <= args.n <= 128:
        parser.error('--n must be between 1 and 128')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.model and args.models:
        parser.error('use either --model or --models, not both')
    if args.mask and not collect_image_paths(args):
        parser.error('--mask requires at least one reference image')
    try:
        models = resolve_models(args)
    except ValueError as error:
        parser.error(str(error))
    parallel = len(models) > 1
    if not parallel and args.save_image and Path(args.save_image).exists():
        parser.error('output already exists; choose a new --save-image path')
    if parallel and args.save_image:
        base = Path(args.save_image)
        for model in models:
            candidate = base.with_name(f'{base.stem}-{model_slug(model)}')
            for suffix in (base.suffix, '.png', '.jpg', '.webp'):
                if candidate.with_suffix(suffix).exists():
                    parser.error(f'output already exists: {candidate.with_suffix(suffix)}; choose a new --save-image path')

    if not parallel:
        result = run_one(args, key, models[0])
        if not result['ok']:
            print(result['error'], file=sys.stderr)
            return 1
        if not args.out:
            print(json.dumps(result['response'], ensure_ascii=False))
        return 0

    print(f'[tako-image] 并行生成 {len(models)} 个模型 × {args.n} 张/模型 = {len(models) * args.n} 张付费图片: {", ".join(models)}', file=sys.stderr)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(models)) as pool:
        futures = [pool.submit(run_one, args, key, model, model_slug(model)) for model in models]
        results = [future.result() for future in futures]

    for result in results:
        if not result['ok']:
            print(f"{result['model']}: {result['error']}", file=sys.stderr)
    summary = {
        'models': models,
        'succeeded': sum(1 for result in results if result['ok']),
        'failed': sum(1 for result in results if not result['ok']),
        'results': [{key_: value for key_, value in result.items() if key_ != 'response'} for result in results],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary['succeeded'] else 1


if __name__ == '__main__':
    sys.exit(main())
