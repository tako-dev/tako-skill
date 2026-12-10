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


class NoAPIRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('API redirect refused; check TAKO_BASE_URL')


def build_request(args):
    image = None
    if args.command == 'edit':
        image = Path(args.image).read_bytes()
        mime = mimetypes.guess_type(args.image)[0] or 'application/octet-stream'
        if mime not in ('image/png', 'image/jpeg', 'image/webp'):
            raise ValueError('reference must be PNG, JPEG or WebP')
    if args.model.startswith('gemini-') and '-image' in args.model:
        if args.n != 1:
            raise ValueError('Gemini image requests require --n 1')
        parts = [{'text': args.prompt}]
        if image is not None:
            parts.append({'inlineData': {'mimeType': mime, 'data': base64.b64encode(image).decode()}})
        config = {'responseModalities': ['TEXT', 'IMAGE']}
        if args.size:
            ratios = {'1024x1024':'1:1', '1536x1024':'3:2', '1024x1536':'2:3', '1792x1024':'16:9', '1024x1792':'9:16'}
            ratio = ratios.get(args.size, args.size if ':' in args.size else None)
            if ratio is None:
                raise ValueError('use a supported aspect ratio for Gemini --size, e.g. 16:9')
            config['imageConfig'] = {'aspectRatio': ratio}
        body = {'contents': [{'role':'user', 'parts':parts}], 'generationConfig':config}
        return f'/v1beta/models/{args.model}:generateContent', json.dumps(body).encode(), 'application/json'
    fields = {'model':args.model, 'prompt':args.prompt, 'n':args.n, 'response_format':'b64_json'}
    if args.size:
        fields['size'] = args.size
    if getattr(args, 'aspect_ratio', None):
        fields['aspect_ratio'] = args.aspect_ratio
    if getattr(args, 'upscale', None):
        fields['upscale'] = args.upscale
    if getattr(args, 'thinking', None):
        fields['thinking'] = args.thinking
    if image is None:
        return '/v1/images/generations', json.dumps(fields).encode(), 'application/json'
    if args.model.startswith('grok-imagine-image'):
        # The current upstream drops response_format when translating multipart edits.
        fields['images'] = [{'image_url': f'data:{mime};base64,' + base64.b64encode(image).decode()}]
        return '/v1/images/edits', json.dumps(fields).encode(), 'application/json'
    boundary = 'tako-image-' + uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="reference{Path(args.image).suffix}"\r\nContent-Type: {mime}\r\n\r\n'.encode())
    chunks += [image, f'\r\n--{boundary}--\r\n'.encode()]
    return '/v1/images/edits', b''.join(chunks), 'multipart/form-data; boundary=' + boundary


def image_outputs(response):
    if 'candidates' in response:
        return [{'b64_json':part['inlineData']['data']} for candidate in response['candidates']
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
            path = path.with_name(f'{path.stem}-{i+1}{suffix}')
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


def resolve_models(args):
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
    return [args.model or DEFAULT_MODEL]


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='command', required=True)
    for name in ('generate', 'edit'):
        mode = modes.add_parser(name)
        if name == 'edit':
            mode.add_argument('image')
        mode.add_argument('prompt')
        mode.add_argument('--model', help=f'single image model (default: {DEFAULT_MODEL})')
        mode.add_argument('--models', help='comma-separated 2-4 image models; renders the same prompt in parallel for comparison')
        mode.add_argument('--n', type=int, default=1)
        mode.add_argument('--size')
        mode.add_argument('--aspect-ratio', help='aspect ratio for models that support it (e.g. 16:9, 9:16, 1:1)')
        mode.add_argument('--upscale', choices=['1k', '2k', '4k'], help='resolution tier for Google Flow image models')
        mode.add_argument('--thinking', choices=['low', 'medium', 'high'], help='thinking level for Nano Banana 2.1')
        mode.add_argument('--out', help='save response JSON')
        mode.add_argument('--save-image', help='save image file(s); extension follows actual bytes')
        mode.add_argument('--timeout', type=float, default=240)
    args = parser.parse_args()
    key = os.environ.get('TAKO_API_KEY', '')
    if not key:
        parser.error('TAKO_API_KEY is required; create a user token in the Tako console')
    if not 1 <= args.n <= 128:
        parser.error('--n must be between 1 and 128')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.model and args.models:
        parser.error('use either --model or --models, not both')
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
