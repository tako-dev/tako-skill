#!/usr/bin/env python3
"""Tako audio helper (TTS, voice instruct, zero-shot voice clone, ASR, and Lyria 3.5 music). Uses only the Python standard library."""
import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

MAX_VOICE_SAMPLE_BYTES = 10485760  # 10 MiB
MAX_REFERENCE_AUDIO_BYTES = 41943040  # 40 MiB (Google Flow Music upload limit)
MUSIC_SUBMIT_PATH = '/v1/flow/music/generations'
MUSIC_STATUS_PATH = '/v1/flow/tasks/{task_id}'
MUSIC_ARTIFACT_PATH = '/v1/tasks/{task_id}/artifacts/{key}/content'
MUSIC_MODES = ('generate', 'cover', 'extend', 'replace', 'split_stems')
MUSIC_SUCCESS_STATES = {'success', 'succeeded', 'done', 'completed', 'finished', 'ok'}
MUSIC_FAILURE_STATES = {'failure', 'failed', 'error', 'cancelled', 'canceled', 'rejected', 'expired'}

try:
    from tako_catalog import lookup_cached_mcp_default, lookup_cached_model_spec
except ImportError:  # pragma: no cover - standalone fallback
    def lookup_cached_model_spec(base, model_id):
        return None

    def lookup_cached_mcp_default(base, slot, fallback):
        return fallback

AUDIO_MIME_TYPES = {
    '.mp3': 'audio/mpeg',
    '.wav': 'audio/wav',
    '.wave': 'audio/wav',
    '.opus': 'audio/opus',
    '.ogg': 'audio/ogg',
    '.oga': 'audio/ogg',
    '.flac': 'audio/flac',
    '.m4a': 'audio/mp4',
    '.mp4': 'audio/mp4',
    '.aac': 'audio/aac',
    '.webm': 'audio/webm',
}


class NoAPIRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('API redirect refused; check TAKO_BASE_URL')


def detect_audio_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in AUDIO_MIME_TYPES:
        return AUDIO_MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or 'application/octet-stream'


def write_atomic_new(path: Path, data: bytes) -> None:
    if path.exists():
        raise ValueError(f'output already exists: {path}; choose a new path')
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
            raise ValueError(f'output already exists: {path}; choose a new path')
        except OSError:
            if path.exists():
                raise ValueError(f'output already exists: {path}; choose a new path')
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


def resolve_tts_model(explicit_model, voice_sample, instructions, base: str = '') -> str:
    if explicit_model is not None:
        return explicit_model
    if voice_sample:
        return 'mimo-v2.5-tts-voiceclone'
    if instructions and instructions.strip():
        return 'mimo-v2.5-tts-instruct'
    return lookup_cached_mcp_default(base, 'audio', 'mimo-v2.5-tts')


def run_tts(args, base: str, key: str) -> int:
    if not args.text or not args.text.strip():
        raise ValueError('text must be non-empty')
    if args.speed is not None and args.speed <= 0:
        raise ValueError('--speed must be positive')

    save_path = Path(args.save_audio)
    if save_path.exists():
        raise ValueError(f'output already exists: {save_path}; choose a new --save-audio path')

    out_path = Path(args.out) if args.out else None
    if out_path is not None and out_path.exists():
        raise ValueError(f'output already exists: {out_path}; choose a new --out path')

    instructions = args.instructions.strip() if args.instructions and args.instructions.strip() else None
    model = resolve_tts_model(args.model, args.voice_sample, instructions, base=base)
    tts_spec = (((lookup_cached_model_spec(base, model) or {}).get('media_spec') or {}).get('tts')) or {}
    default_voice = str(tts_spec.get('default_voice') or '').strip() or '冰糖'
    resolved_voice = args.voice if args.voice is not None else default_voice

    payload = {
        'model': model,
        'input': args.text,
        'response_format': args.format,
    }

    if args.voice_sample:
        sample_path = Path(args.voice_sample)
        if not sample_path.is_file():
            raise ValueError(f'voice sample file not found: {sample_path}')
        sample_bytes = sample_path.read_bytes()
        if not sample_bytes:
            raise ValueError(f'voice sample file is empty: {sample_path}')
        if len(sample_bytes) > MAX_VOICE_SAMPLE_BYTES:
            raise ValueError(
                f'voice sample exceeds {MAX_VOICE_SAMPLE_BYTES} bytes limit (got {len(sample_bytes)} bytes)'
            )
        sample_mime = detect_audio_mime(sample_path)
        payload['voice'] = f'data:{sample_mime};base64,' + base64.b64encode(sample_bytes).decode('ascii')
        meta_voice = '<voice_sample>'
    else:
        payload['voice'] = resolved_voice
        meta_voice = resolved_voice

    if instructions:
        payload['instructions'] = instructions
    if args.speed is not None:
        payload['speed'] = args.speed

    req = urllib.request.Request(
        base + '/v1/audio/speech',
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
        audio_bytes = resp.read()
        preview = resp.headers.get('x-speech-final-text-preview')

    if not audio_bytes:
        raise ValueError('API returned empty audio response; nothing saved')
    stripped = audio_bytes.lstrip()
    if stripped.startswith(b'{'):
        detail = 'API returned JSON error payload instead of audio'
        try:
            err_json = json.loads(stripped.decode('utf-8', errors='replace'))
            if isinstance(err_json, dict):
                err = err_json.get('error', err_json)
                if isinstance(err, dict) and err.get('message'):
                    detail = str(err['message'])
                elif err:
                    detail = str(err)
        except ValueError:
            pass
        raise ValueError(f'{detail}; nothing saved')

    write_atomic_new(save_path, audio_bytes)

    metadata = {
        'saved_path': str(save_path),
        'model': model,
        'voice': meta_voice,
        'response_format': args.format,
        'bytes': len(audio_bytes),
        'x-speech-final-text-preview': preview,
    }
    if out_path is not None:
        write_atomic_new(out_path, (json.dumps(metadata, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    else:
        print(json.dumps(metadata, ensure_ascii=False))
    print('Saved audio: ' + str(save_path), file=sys.stderr)
    return 0


def run_asr(args, base: str, key: str) -> int:
    audio_path = Path(args.audio_file)
    if not audio_path.is_file():
        raise ValueError(f'audio file not found: {audio_path}')
    audio_bytes = audio_path.read_bytes()
    if not audio_bytes:
        raise ValueError(f'audio file is empty: {audio_path}')

    out_path = Path(args.out) if args.out else None
    if out_path is not None and out_path.exists():
        raise ValueError(f'output already exists: {out_path}; choose a new --out path')

    boundary = 'tako-audio-' + uuid.uuid4().hex
    chunks = []
    fields = [('model', args.model)]
    if args.language:
        fields.append(('language', args.language))
    if args.prompt:
        fields.append(('prompt', args.prompt))
    for name, value in fields:
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode('utf-8')
        )

    mime = detect_audio_mime(audio_path)
    safe_filename = audio_path.name.replace('"', '_')
    chunks.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{safe_filename}"\r\n'
        f'Content-Type: {mime}\r\n\r\n'.encode('utf-8')
    )
    chunks.append(audio_bytes)
    chunks.append(f'\r\n--{boundary}--\r\n'.encode('utf-8'))
    body = b''.join(chunks)

    req = urllib.request.Request(
        base + '/v1/audio/transcriptions',
        data=body,
        headers={
            'Authorization': 'Bearer ' + key,
            'Content-Type': f'multipart/form-data; boundary={boundary}',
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
        raise ValueError('API returned invalid JSON response for ASR') from exc

    if not isinstance(response, dict):
        raise ValueError('API returned unexpected non-object JSON response for ASR')
    if response.get('error'):
        err = response['error']
        msg = err.get('message', err) if isinstance(err, dict) else err
        raise ValueError(f'API returned error: {msg}')
    if 'text' not in response or not isinstance(response['text'], str):
        raise ValueError('API response contains no text field')

    if out_path is not None:
        write_atomic_new(out_path, (json.dumps(response, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))

    print(response['text'])
    return 0


def write_atomic_replace(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def music_task_id_of(payload):
    if isinstance(payload, list):
        for entry in payload:
            found = music_task_id_of(entry)
            if found:
                return found
        return None
    if not isinstance(payload, dict):
        return None
    for field in ('task_id', 'id'):
        if payload.get(field):
            return str(payload[field])
    for field in ('task', 'data'):
        found = music_task_id_of(payload.get(field))
        if found:
            return found
    return None


def music_status_of(payload):
    if isinstance(payload, list):
        for entry in payload:
            found = music_status_of(entry)
            if found:
                return found
        return None
    if not isinstance(payload, dict):
        return None
    for field in ('status', 'state', 'task_status'):
        if payload.get(field):
            return str(payload[field])
    for field in ('task', 'data'):
        found = music_status_of(payload.get(field))
        if found:
            return found
    return None


def api_request_json(method: str, base: str, path: str, key: str, timeout: float, body=None) -> dict:
    headers = {'Authorization': 'Bearer ' + key}
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(NoAPIRedirect())
    with opener.open(req, timeout=timeout) as resp:
        if not 200 <= resp.status < 300:
            raise ValueError(f'Tako HTTP {resp.status}: unexpected response status')
        raw = resp.read()
    try:
        parsed = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f'API returned invalid JSON response for {method} {path}') from exc
    if not isinstance(parsed, dict):
        raise ValueError(f'API returned non-object JSON response for {method} {path}')
    return parsed


def fetch_music_artifact(base: str, task_id: str, artifact_key: str, key: str, timeout: float) -> bytes:
    path = MUSIC_ARTIFACT_PATH.format(task_id=task_id, key=artifact_key)
    req = urllib.request.Request(base + path, headers={'Authorization': 'Bearer ' + key}, method='GET')
    opener = urllib.request.build_opener(NoAPIRedirect())
    with opener.open(req, timeout=timeout) as resp:
        if not 200 <= resp.status < 300:
            raise ValueError(f'Tako HTTP {resp.status}: failed to download {artifact_key}')
        payload = resp.read()
    if not payload:
        raise ValueError(f'downloaded {artifact_key} artifact is empty; nothing saved')
    if payload.lstrip().startswith(b'{'):
        detail = f'API returned JSON error instead of {artifact_key} binary'
        try:
            err_json = json.loads(payload.decode('utf-8', errors='replace'))
            if isinstance(err_json, dict):
                err = err_json.get('error', err_json)
                if isinstance(err, dict) and err.get('message'):
                    detail = str(err['message'])
                elif err:
                    detail = str(err)
        except ValueError:
            pass
        raise ValueError(f'{detail}; nothing saved')
    return payload


def validate_music_binary(data: bytes, expected_kind: str) -> None:
    if expected_kind == 'wav':
        if len(data) < 12 or data[:4] != b'RIFF' or data[8:12] != b'WAVE':
            raise ValueError('downloaded WAV artifact is not a valid RIFF/WAVE file; nothing saved')
    elif expected_kind == 'm4a':
        if len(data) < 12 or b'ftyp' not in data[:32]:
            raise ValueError('downloaded M4A artifact is not a valid MP4/M4A file; nothing saved')
    elif expected_kind == 'cover':
        is_jpg = len(data) >= 3 and data[:3] == b'\xff\xd8\xff'
        is_png = len(data) >= 8 and data[:8] == b'\x89PNG\r\n\x1a\n'
        is_webp = len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'
        if not (is_jpg or is_png or is_webp):
            raise ValueError('downloaded cover artifact is not a recognized image file; nothing saved')


def normalize_music_mode(raw_mode, has_ref: bool) -> str:
    mode = (raw_mode or '').strip().lower()
    if not mode:
        return 'cover' if has_ref else 'generate'
    if mode in ('generate', 'create', 'vocal', 'instrumental'):
        return 'cover' if has_ref else 'generate'
    if mode in ('cover', 'remix'):
        return 'cover'
    if mode == 'extend':
        return 'extend'
    if mode in ('replace', 'inpaint'):
        return 'replace'
    if mode in ('split_stems', 'stems', 'stem_split'):
        return 'split_stems'
    raise ValueError(f'unsupported --mode {raw_mode!r}; allowed: {", ".join(MUSIC_MODES)}')


def encode_reference_audio(source: str):
    cleaned = source.strip()
    if cleaned.startswith(('http://', 'https://', 'data:')):
        return cleaned
    ref_path = Path(cleaned)
    if not ref_path.is_file():
        raise ValueError(f'reference audio file not found: {ref_path}')
    ref_bytes = ref_path.read_bytes()
    if not ref_bytes:
        raise ValueError(f'reference audio file is empty: {ref_path}')
    if len(ref_bytes) > MAX_REFERENCE_AUDIO_BYTES:
        raise ValueError(
            f'reference audio exceeds {MAX_REFERENCE_AUDIO_BYTES} bytes limit (got {len(ref_bytes)} bytes)'
        )
    return {
        'b64': base64.b64encode(ref_bytes).decode('ascii'),
        'mime_type': detect_audio_mime(ref_path),
    }


def parse_music_regions(raw_regions) -> list:
    if not raw_regions:
        return []
    regions = []
    for raw in raw_regions:
        text = str(raw).strip()
        if ':' not in text:
            raise ValueError(f'--region must be START:END in seconds (got {raw!r})')
        start_s_raw, end_s_raw = text.split(':', 1)
        try:
            start_s = float(start_s_raw.strip())
            end_s = float(end_s_raw.strip())
        except ValueError as exc:
            raise ValueError(f'--region must contain numeric START:END seconds (got {raw!r})') from exc
        if start_s < 0 or end_s <= start_s:
            raise ValueError(f'--region must satisfy 0 <= START < END (got {raw!r})')
        regions.append({'start_s': start_s, 'end_s': end_s})
    return regions


def save_music_artifacts(args, base: str, task_id: str, key: str, fmt_hint: str = '', payload=None) -> dict:
    saved = {}
    if args.save_audio:
        audio_path = Path(args.save_audio)
        audio_bytes = fetch_music_artifact(base, task_id, 'audio', key, args.timeout)
        kind = 'wav' if fmt_hint == 'wav' or audio_path.suffix.lower() == '.wav' else 'm4a'
        if kind == 'm4a' and audio_bytes[:4] == b'RIFF' and audio_bytes[8:12] == b'WAVE':
            kind = 'wav'
        validate_music_binary(audio_bytes, kind)
        write_atomic_new(audio_path, audio_bytes)
        saved['audio'] = {'path': str(audio_path), 'bytes': len(audio_bytes)}
        print('Saved audio: ' + str(audio_path), file=sys.stderr)
    if args.save_wav:
        wav_path = Path(args.save_wav)
        wav_key = 'audio' if fmt_hint == 'wav' else 'audio_wav'
        wav_bytes = fetch_music_artifact(base, task_id, wav_key, key, args.timeout)
        validate_music_binary(wav_bytes, 'wav')
        write_atomic_new(wav_path, wav_bytes)
        saved['audio_wav'] = {'path': str(wav_path), 'bytes': len(wav_bytes)}
        print('Saved wav: ' + str(wav_path), file=sys.stderr)
    if args.save_cover:
        cover_path = Path(args.save_cover)
        cover_bytes = fetch_music_artifact(base, task_id, 'cover', key, args.timeout)
        validate_music_binary(cover_bytes, 'cover')
        write_atomic_new(cover_path, cover_bytes)
        saved['cover'] = {'path': str(cover_path), 'bytes': len(cover_bytes)}
        print('Saved cover: ' + str(cover_path), file=sys.stderr)
    if getattr(args, 'save_stems_dir', None):
        stems_dir = Path(args.save_stems_dir)
        if stems_dir.exists() and not stems_dir.is_dir():
            raise ValueError(f'--save-stems-dir is not a directory: {stems_dir}')
        files = payload.get('files', []) if isinstance(payload, dict) else []
        audio_entries = [
            f for f in files
            if isinstance(f, dict)
            and f.get('artifact_key')
            and not str(f.get('artifact_key', '')).startswith('cover')
            and not str(f.get('mime_type', '')).lower().startswith('image/')
        ]
        if not audio_entries:
            raise ValueError(f'task {task_id} returned no stem audio files to save into {stems_dir}')
        stems_saved = []
        for entry in audio_entries:
            art_key = str(entry['artifact_key'])
            stem_type = str(entry.get('stem_type') or '').strip()
            raw_bytes = fetch_music_artifact(base, task_id, art_key, key, args.timeout)
            is_wav = len(raw_bytes) >= 12 and raw_bytes[:4] == b'RIFF' and raw_bytes[8:12] == b'WAVE'
            kind = 'wav' if is_wav else 'm4a'
            validate_music_binary(raw_bytes, kind)
            filename = f'stem-{stem_type}.{kind}' if stem_type else f'{art_key}.{kind}'
            target = stems_dir / filename
            write_atomic_new(target, raw_bytes)
            item = {'artifact_key': art_key, 'path': str(target), 'bytes': len(raw_bytes)}
            if stem_type:
                item['stem_type'] = stem_type
            stems_saved.append(item)
            print('Saved stem: ' + str(target), file=sys.stderr)
        saved['stems'] = stems_saved
    return saved


def run_music(args, base: str, key: str) -> int:
    if args.lyrics and args.lyrics_file:
        raise ValueError('--lyrics and --lyrics-file are mutually exclusive')
    lyrics = args.lyrics
    if args.lyrics_file:
        lyrics_path = Path(args.lyrics_file)
        if not lyrics_path.is_file():
            raise ValueError(f'lyrics file not found: {lyrics_path}')
        lyrics = lyrics_path.read_text(encoding='utf-8').strip()
    if lyrics is not None:
        lyrics = lyrics.strip()
    if args.instrumental and lyrics:
        raise ValueError('--instrumental cannot be combined with --lyrics or --lyrics-file')

    ref_audio_raw = (args.reference_audio or '').strip()
    source_clip_id = (args.source_clip_id or '').strip()
    has_ref = bool(ref_audio_raw or source_clip_id)
    mode = normalize_music_mode(args.mode, has_ref)

    prompt = (args.prompt or '').strip()
    if mode == 'generate' and not prompt and not lyrics:
        raise ValueError('prompt or --lyrics/--lyrics-file is required for music generation')
    if mode != 'generate' and not has_ref:
        raise ValueError(f'--reference-audio or --source-clip-id is required for --mode {mode}')
    if args.bpm is not None and not 40 <= args.bpm <= 240:
        raise ValueError('--bpm must be between 40 and 240')
    if args.length is not None and not 10 <= args.length <= 300:
        raise ValueError('--length must be between 10 and 300 seconds')
    if args.strength is not None and not 0.01 <= args.strength <= 1.0:
        raise ValueError('--strength must be between 0.01 and 1.0')
    if args.extend_seconds is not None and not 5 <= args.extend_seconds <= 180:
        raise ValueError('--extend-seconds must be between 5 and 180')
    if args.extend_from is not None and args.extend_from < 0:
        raise ValueError('--extend-from must be >= 0')
    regions = parse_music_regions(args.region)
    if mode == 'replace' and not regions:
        raise ValueError('--region START:END (at least one) is required for --mode replace')
    if args.poll_interval <= 0 or args.max_wait <= 0:
        raise ValueError('--poll-interval and --max-wait must be positive')
    if args.save_wav and args.format == 'm4a':
        raise ValueError('--save-wav requires --format wav or --format both')
    if args.save_cover and (args.no_cover or mode == 'split_stems'):
        raise ValueError('--save-cover cannot be combined with --no-cover or --mode split_stems')
    if args.save_stems_dir and Path(args.save_stems_dir).exists() and not Path(args.save_stems_dir).is_dir():
        raise ValueError(f'--save-stems-dir is not a directory: {args.save_stems_dir}')

    for flag, raw_path in (
        ('--save-audio', args.save_audio),
        ('--save-wav', args.save_wav),
        ('--save-cover', args.save_cover),
        ('--out', args.out),
    ):
        if raw_path and Path(raw_path).exists():
            raise ValueError(f'output already exists: {raw_path}; choose a new {flag} path')

    include_cover = (not args.no_cover) and (mode != 'split_stems')
    payload = {
        'model': args.model,
        'mode': mode,
        'instrumental': bool(args.instrumental),
        'format': args.format,
        'include_cover': include_cover,
    }
    if prompt:
        payload['prompt'] = prompt
    if lyrics:
        payload['lyrics'] = lyrics
    if args.title:
        payload['title'] = args.title.strip()
    if args.bpm is not None:
        payload['bpm'] = args.bpm
    if args.length is not None:
        payload['length'] = args.length
    if args.seed is not None:
        payload['seed'] = args.seed
    if ref_audio_raw:
        payload['reference_audio'] = encode_reference_audio(ref_audio_raw)
    if source_clip_id:
        payload['source_clip_id'] = source_clip_id
    if args.strength is not None:
        payload['strength'] = args.strength
    if args.extend_seconds is not None:
        payload['extend_seconds'] = args.extend_seconds
    if args.extend_from is not None:
        payload['extend_from_seconds'] = args.extend_from
    if regions:
        payload['regions'] = regions
    if args.auto_remove_vocals is not None:
        payload['auto_remove_vocals'] = args.auto_remove_vocals

    submitted = api_request_json('POST', base, MUSIC_SUBMIT_PATH, key, args.timeout, body=payload)
    if submitted.get('error'):
        raise ValueError('API returned an error; inspect the response and do not retry blindly')
    task_id = music_task_id_of(submitted)
    if not task_id:
        raise ValueError('submit response contains no task_id; do not retry blindly')

    out_path = Path(args.out) if args.out else None
    if out_path is not None:
        write_atomic_new(out_path, (json.dumps(submitted, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    print('Submitted music task: ' + task_id, file=sys.stderr)

    deadline = time.monotonic() + args.max_wait
    last_status = None
    final_payload = submitted
    while True:
        status_payload = api_request_json(
            'GET', base, MUSIC_STATUS_PATH.format(task_id=task_id), key, args.timeout
        )
        final_payload = status_payload
        status = (music_status_of(status_payload) or '').lower()
        if status and status != last_status:
            print(f'Task {task_id} status: {status}', file=sys.stderr)
            last_status = status
        if status in MUSIC_SUCCESS_STATES:
            break
        if status in MUSIC_FAILURE_STATES:
            if out_path is not None:
                write_atomic_replace(
                    out_path, (json.dumps(status_payload, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
                )
            raise ValueError(
                f'music task {task_id} failed with status {status!r}; '
                'inspect the saved task JSON before paying for another run'
            )
        if time.monotonic() + args.poll_interval > deadline:
            raise ValueError(
                f'music task {task_id} still {status or "pending"} after --max-wait {args.max_wait:g}s; '
                f'finish it later with `tako-audio.sh music-status {task_id}`'
            )
        time.sleep(args.poll_interval)

    saved = save_music_artifacts(args, base, task_id, key, fmt_hint=args.format, payload=final_payload)
    result = dict(final_payload)
    if saved:
        result['saved_artifacts'] = saved
    if out_path is not None:
        write_atomic_replace(out_path, (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0


def run_music_status(args, base: str, key: str) -> int:
    if not args.task_id and not args.task_json:
        raise ValueError('music-status needs a task_id argument or --task-json')
    if args.save_stems_dir and Path(args.save_stems_dir).exists() and not Path(args.save_stems_dir).is_dir():
        raise ValueError(f'--save-stems-dir is not a directory: {args.save_stems_dir}')
    for flag, raw_path in (
        ('--save-audio', args.save_audio),
        ('--save-wav', args.save_wav),
        ('--save-cover', args.save_cover),
        ('--out', args.out),
    ):
        if raw_path and Path(raw_path).exists():
            raise ValueError(f'output already exists: {raw_path}; choose a new {flag} path')

    task_id = args.task_id
    if not task_id:
        task_id = music_task_id_of(json.loads(Path(args.task_json).read_text(encoding='utf-8')))
        if not task_id:
            raise ValueError(f'no task_id in {args.task_json}')

    payload = api_request_json('GET', base, MUSIC_STATUS_PATH.format(task_id=task_id), key, args.timeout)
    status = (music_status_of(payload) or '').lower()
    wants_download = bool(args.save_audio or args.save_wav or args.save_cover or args.save_stems_dir)
    if wants_download and status not in MUSIC_SUCCESS_STATES:
        raise ValueError(f'task {task_id} status is {status or "unknown"}, not finished; no artifacts downloaded')

    fmt_hint = ''
    params = payload.get('params')
    if isinstance(params, dict) and params.get('format'):
        fmt_hint = str(params['format']).lower()
    saved = save_music_artifacts(args, base, task_id, key, fmt_hint=fmt_hint, payload=payload) if wants_download else {}
    result = dict(payload)
    if saved:
        result['saved_artifacts'] = saved
    if args.out:
        write_atomic_new(Path(args.out), (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='command', required=True)

    tts = modes.add_parser('tts', help='synthesize speech via POST /v1/audio/speech')
    tts.add_argument('text', help='text to synthesize into speech')
    tts.add_argument(
        '--model',
        default=None,
        help='TTS model (default: mimo-v2.5-tts; auto-switches to mimo-v2.5-tts-voiceclone with --voice-sample or mimo-v2.5-tts-instruct with --instructions)',
    )
    tts.add_argument('--voice', default=None, help='preset voice name (default: model media_spec default_voice or 冰糖)')
    tts.add_argument('--instructions', help='emotion, pacing, or tone instructions')
    tts.add_argument('--voice-sample', help='local audio sample file (<= 10485760 bytes) for voice cloning')
    tts.add_argument('--format', choices=('mp3', 'wav', 'opus'), default='mp3', help='output format (default: mp3)')
    tts.add_argument('--speed', type=float, help='optional speech speed multiplier')
    tts.add_argument('--save-audio', required=True, help='output audio file path; never overwrites')
    tts.add_argument('--out', help='optional metadata JSON output path; never overwrites')
    tts.add_argument('--timeout', type=float, default=120, help='HTTP timeout in seconds (default: 120)')

    asr = modes.add_parser('asr', help='transcribe audio via POST /v1/audio/transcriptions')
    asr.add_argument('audio_file', help='local audio file path to transcribe')
    asr.add_argument('--model', default='speech_asr', help='ASR model (default: speech_asr)')
    asr.add_argument('--language', help='optional ISO language code, e.g. zh or en')
    asr.add_argument('--prompt', help='optional context or vocabulary hint')
    asr.add_argument('--out', help='optional full JSON response output path; never overwrites')
    asr.add_argument('--timeout', type=float, default=120, help='HTTP timeout in seconds (default: 120)')

    music = modes.add_parser('music', help='generate or edit songs via Google Flow Lyria 3.5')
    music.add_argument('prompt', nargs='?', help='style, mood, instrumentation, or edit instruction prompt')
    music.add_argument('--model', default='lyria-3.5', help='music model (default: lyria-3.5)')
    music.add_argument(
        '--mode',
        choices=MUSIC_MODES,
        default=None,
        help='operation mode: generate (default), cover (default with reference audio/clip), extend, replace, or split_stems',
    )
    music.add_argument('--lyrics', help='optional custom lyrics text')
    music.add_argument('--lyrics-file', help='optional UTF-8 text file containing custom lyrics')
    music.add_argument('--instrumental', action='store_true', help='generate instrumental music without vocals')
    music.add_argument('--title', help='optional song title')
    music.add_argument('--bpm', type=int, help='optional tempo in BPM (40..240)')
    music.add_argument('--length', type=int, help='optional target duration in seconds (10..300)')
    music.add_argument('--seed', type=int, help='optional integer random seed')
    music.add_argument('--reference-audio', help='reference audio local path (<= 40 MiB), data URI, or public URL for editing')
    music.add_argument('--source-clip-id', help='existing Flow Music clip_id from a prior task for follow-up editing')
    music.add_argument('--strength', type=float, help='edit/cover strength (0.01..1.0)')
    music.add_argument('--extend-seconds', type=int, help='seconds to add in extend mode (5..180)')
    music.add_argument('--extend-from', type=float, help='timestamp in seconds to start extending from (>= 0)')
    music.add_argument(
        '--region',
        action='append',
        default=[],
        metavar='START:END',
        help='time range in seconds to replace in replace mode (repeatable, e.g. --region 12:24)',
    )
    vocals_group = music.add_mutually_exclusive_group()
    vocals_group.add_argument(
        '--auto-remove-vocals',
        dest='auto_remove_vocals',
        action='store_true',
        default=None,
        help='strip source vocals before remixing in cover mode',
    )
    vocals_group.add_argument(
        '--no-auto-remove-vocals',
        dest='auto_remove_vocals',
        action='store_false',
        help='preserve source vocals in cover mode',
    )
    music.add_argument('--format', choices=('m4a', 'wav', 'both'), default='m4a', help='output format (default: m4a)')
    music.add_argument('--no-cover', action='store_true', help='disable automatic cover art generation')
    music.add_argument('--poll-interval', type=float, default=5, help='poll interval in seconds (default: 5)')
    music.add_argument('--max-wait', type=float, default=600, help='maximum wait time in seconds (default: 600)')
    music.add_argument('--save-audio', help='output main audio path (M4A or WAV); never overwrites')
    music.add_argument('--save-wav', help='output lossless WAV path (requires --format both or wav); never overwrites')
    music.add_argument('--save-cover', help='output cover image path (JPEG); never overwrites')
    music.add_argument('--save-stems-dir', help='directory to save separated stems (vocals/drums/bass/other); never overwrites')
    music.add_argument('--out', help='save task JSON (written on submit for crash recovery); never overwrites')
    music.add_argument('--timeout', type=float, default=180, help='HTTP timeout in seconds (default: 180)')

    mstat = modes.add_parser('music-status', help='check a music task or download finished audio/cover/stem artifacts')
    mstat.add_argument('task_id', nargs='?', help='music task id; or pass --task-json')
    mstat.add_argument('--task-json', help='task JSON saved by `music --out`')
    mstat.add_argument('--save-audio', help='download main audio artifact when succeeded; never overwrites')
    mstat.add_argument('--save-wav', help='download lossless WAV artifact when succeeded; never overwrites')
    mstat.add_argument('--save-cover', help='download cover art artifact when succeeded; never overwrites')
    mstat.add_argument('--save-stems-dir', help='download separated stem artifacts into directory; never overwrites')
    mstat.add_argument('--out', help='save status JSON; never overwrites')
    mstat.add_argument('--timeout', type=float, default=180, help='HTTP timeout in seconds (default: 180)')
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    key = os.environ.get('TAKO_API_KEY', '')
    if not key:
        parser.error('TAKO_API_KEY is required; create a user token in the Tako console')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')

    base = os.environ.get('TAKO_BASE_URL', 'https://tako.shiroha.tech').rstrip('/')
    try:
        if args.command == 'tts':
            return run_tts(args, base, key)
        if args.command == 'asr':
            return run_asr(args, base, key)
        if args.command == 'music':
            return run_music(args, base, key)
        return run_music_status(args, base, key)
    except urllib.error.HTTPError as error:
        msg = http_error_message(error)
        print(f'Tako HTTP {error.code}: {msg}'.replace(key, '[redacted]'), file=sys.stderr)
        return 1
    except (ValueError, OSError, urllib.error.URLError) as error:
        print(str(error).replace(key, '[redacted]'), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
