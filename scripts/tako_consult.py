#!/usr/bin/env python3
"""Tako external-brain consultation helper via POST /v1/chat/completions. Uses only the Python standard library."""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Optional
import urllib.error
import urllib.request

DEFAULT_CONSULT_MODEL = 'gpt-6.2-sol'
MAX_IMAGES = 8
MAX_IMAGE_BYTES = 10 * 1024 * 1024
# Used when --image is present and the requested model cannot take vision input.
VISION_FALLBACK_MODEL = 'gemini-4-neon'
IMAGE_MIME_BY_EXT = {
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
}
ALLOWED_DATA_MIMES = {'image/png', 'image/jpeg', 'image/jpg', 'image/webp', 'image/gif'}

try:
    from tako_catalog import lookup_cached_mcp_default
except ImportError:  # pragma: no cover - standalone fallback
    def lookup_cached_mcp_default(base, slot, fallback):
        return fallback

SYSTEM_PROMPT = (
    'You are an independent senior architecture and code consultation advisor. '
    'Challenge implicit assumptions and blind spots, uncover concurrency, state-machine, '
    'and edge-case hazards, and provide concrete, actionable fixes. When images are '
    'attached, describe only what is actually visible and quote on-screen text verbatim.'
)


class NoAPIRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('API redirect refused; check TAKO_BASE_URL')


def write_atomic_new(path: Path, data: bytes) -> None:
    if path.exists():
        raise ValueError(f'output already exists: {path}; choose a new --out path')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp_path, path)
        except FileExistsError:
            raise ValueError(f'output already exists: {path}; choose a new --out path')
        except OSError:
            if path.exists():
                raise ValueError(f'output already exists: {path}; choose a new --out path')
            os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def http_error_message(error: urllib.error.HTTPError) -> str:
    try:
        raw = error.read()
        parsed = json.loads(raw)
        err = parsed.get('error', parsed)
        if isinstance(err, dict):
            return str(err.get('message') or err)
        return str(err)
    except (ValueError, AttributeError):
        return 'request rejected'


def extract_message_content(response: dict) -> str:
    choices = response.get('choices')
    if not isinstance(choices, list) or not choices:
        raise ValueError('API response contains no choices')
    message = choices[0].get('message') if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise ValueError('API response choices[0] contains no message')
    content = message.get('content')
    if isinstance(content, str):
        if not content.strip():
            raise ValueError('API response choices[0].message.content is empty')
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get('text'), str):
                parts.append(item['text'])
        joined = ''.join(parts)
        if joined.strip():
            return joined
    raise ValueError('API response contains no valid choices[0].message.content')


def assemble_user_message(
    question: str,
    context: Optional[str],
    context_file: Optional[str],
    focus: Optional[str],
) -> str:
    sections = [question.strip()]
    context_blocks = []
    if context and context.strip():
        context_blocks.append(context.strip())
    if context_file:
        ctx_path = Path(context_file)
        if not ctx_path.is_file():
            raise ValueError(f'context file not found: {ctx_path}')
        file_text = ctx_path.read_text(encoding='utf-8').strip()
        if file_text:
            context_blocks.append(f'[file: {ctx_path}]\n{file_text}')
    if context_blocks:
        sections.append('<context>\n' + '\n\n'.join(context_blocks) + '\n</context>')
    if focus and focus.strip():
        sections.append('<focus>\n' + focus.strip() + '\n</focus>')
    return '\n\n'.join(sections)


def model_rejects_vision(model: str) -> bool:
    lower = model.strip().lower()
    return lower.startswith((
        'deepseek-', 'mimo-', 'swe-', 'glm-', 'hy3', 'hy4', 'kimi-', 'minimax-', 'amazon-',
    ))


def sniff_image_mime(data: bytes) -> Optional[str]:
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    if data.startswith(b'GIF87a') or data.startswith(b'GIF89a'):
        return 'image/gif'
    return None


def resolve_image_reference(raw: str) -> str:
    """Turn one --image value into an OpenAI image_url.url.

    Local files are read and base64-encoded here so the caller never pastes base64.
    https:// URLs and data:image/...;base64 URLs pass through after validation.
    """
    trimmed = raw.strip()
    if not trimmed:
        raise ValueError('image reference is empty; pass a local path, https:// URL, or data:image URL')
    lower = trimmed.lower()
    if lower.startswith('https://'):
        return trimmed
    if lower.startswith('http://'):
        raise ValueError('image URLs must use https://; plain http:// is refused')
    if lower.startswith('data:'):
        meta, sep, payload = trimmed.partition(',')
        if not sep:
            raise ValueError('image data URL is missing the comma: data:image/<mime>;base64,<data>')
        meta_body = meta[5:]
        meta_lower = meta_body.lower()
        if not meta_lower.startswith('image/') or ';base64' not in meta_lower:
            raise ValueError('image data URL must be data:image/<png|jpeg|webp|gif>;base64,...')
        declared = meta_body.split(';', 1)[0].strip().lower()
        if declared not in ALLOWED_DATA_MIMES:
            raise ValueError(f'image data URL type {declared} is not allowed; use png/jpeg/webp/gif')
        try:
            decoded = base64.b64decode(payload.strip(), validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError('image data URL base64 could not be decoded') from exc
        if not decoded:
            raise ValueError('image data URL decoded to empty bytes')
        if len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError(f'image data URL is {len(decoded)} bytes, over the 10MB limit')
        sniffed = sniff_image_mime(decoded)
        if sniffed is None:
            raise ValueError('image data URL does not decode to png/jpeg/webp/gif bytes')
        return 'data:' + sniffed + ';base64,' + base64.b64encode(decoded).decode('ascii')

    path = Path(trimmed).expanduser()
    if not path.is_file():
        raise ValueError(f'image file not found: {path}')
    if path.suffix.lower() not in IMAGE_MIME_BY_EXT:
        raise ValueError(f'image file extension must be png/jpg/jpeg/webp/gif: {path}')
    size = path.stat().st_size
    if size == 0:
        raise ValueError(f'image file is empty: {path}')
    if size > MAX_IMAGE_BYTES:
        raise ValueError(f'image file is {size} bytes, over the 10MB limit: {path}')
    data = path.read_bytes()
    sniffed = sniff_image_mime(data)
    if sniffed is None:
        raise ValueError(f'image file is not png/jpeg/webp/gif (magic bytes mismatch): {path}')
    return 'data:' + sniffed + ';base64,' + base64.b64encode(data).decode('ascii')


def build_user_content(text: str, image_urls: list[str]):
    if not image_urls:
        return text
    parts = [{'type': 'text', 'text': text}]
    for url in image_urls:
        parts.append({'type': 'image_url', 'image_url': {'url': url}})
    return parts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('question', help='question, architecture dilemma, or review prompt')
    parser.add_argument('--model', default=None, help=f'consultation model (default: {DEFAULT_CONSULT_MODEL} or catalog preset)')
    parser.add_argument('--context', help='inline context (code, logs, constraints)')
    parser.add_argument('--context-file', help='path to a UTF-8 file to include as context')
    parser.add_argument('--focus', help='specific review angle or risk area to focus on')
    parser.add_argument(
        '--image',
        action='append',
        default=[],
        help=(
            'image to review, repeatable up to 8: a local png/jpeg/webp/gif path '
            '(read and encoded here; do not paste base64), an https:// URL, or a '
            'data:image/<mime>;base64 URL. A text-only --model is switched to a vision model.'
        ),
    )
    parser.add_argument('--out', help='optional path to save full JSON response; never overwrites')
    parser.add_argument('--timeout', type=float, default=180, help='HTTP timeout in seconds (default: 180)')
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    key = os.environ.get('TAKO_API_KEY', '')
    if not key:
        parser.error('TAKO_API_KEY is required; create a user token in the Tako console')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if not args.question or not args.question.strip():
        parser.error('question must be non-empty')
    if len(args.image) > MAX_IMAGES:
        parser.error(f'at most {MAX_IMAGES} --image values are allowed, got {len(args.image)}')

    out_path = Path(args.out) if args.out else None
    if out_path is not None and out_path.exists():
        parser.error(f'output already exists: {out_path}; choose a new --out path')

    base = os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech').rstrip('/')
    resolved_model = args.model or lookup_cached_mcp_default(base, 'consult', DEFAULT_CONSULT_MODEL)
    vision_note = ''
    try:
        image_urls = [resolve_image_reference(item) for item in args.image]
        if image_urls and model_rejects_vision(resolved_model):
            vision_note = (
                f'Note: `{resolved_model}` cannot read images, so this call used vision model '
                f'`{VISION_FALLBACK_MODEL}`. Pass --model to pick a different vision model.'
            )
            resolved_model = VISION_FALLBACK_MODEL
        user_text = assemble_user_message(args.question, args.context, args.context_file, args.focus)
        payload = {
            'model': resolved_model,
            'stream': False,
            'messages': [
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user', 'content': build_user_content(user_text, image_urls)},
            ],
        }
        req = urllib.request.Request(
            base + '/v1/chat/completions',
            data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={
                'Authorization': 'Bearer ' + key,
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        opener = urllib.request.build_opener(NoAPIRedirect())
        with opener.open(req, timeout=args.timeout) as resp:
            if not 200 <= resp.status < 300:
                raise ValueError(f'Tako HTTP {resp.status}: unexpected response status')
            raw = resp.read()

        try:
            response = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError('API returned invalid JSON response') from exc

        if not isinstance(response, dict):
            raise ValueError('API returned unexpected non-object JSON response')
        if response.get('error'):
            err = response['error']
            msg = err.get('message', err) if isinstance(err, dict) else err
            raise ValueError(f'API returned error: {msg}')

        reply = extract_message_content(response)
        if out_path is not None:
            write_atomic_new(out_path, (json.dumps(response, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))

        print(reply)
        if vision_note:
            print('\n' + vision_note, file=sys.stderr)
        return 0
    except urllib.error.HTTPError as error:
        msg = http_error_message(error)
        print(f'Tako HTTP {error.code}: {msg}'.replace(key, '[redacted]'), file=sys.stderr)
        return 1
    except (ValueError, OSError, urllib.error.URLError) as error:
        print(str(error).replace(key, '[redacted]'), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
