#!/usr/bin/env python3
"""Tako dynamic model catalog client. Discovers live models, Chinese descriptions, capabilities, schemas, and CNY pricing via API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = 'https://tako.shiroha.tech'
CACHE_TTL_SECONDS = 300
CNY_PER_INTERNAL_USD = 1.0 / 3.0

CAPABILITY_META = {
    'image': {'label': '图像生成与改图', 'helper': 'scripts/tako-image.sh', 'endpoint': '/v1/images/generations, /v1/images/edits'},
    'video': {'label': '视频生成与编辑', 'helper': 'scripts/tako-video.sh', 'endpoint': '/v1/videos/generations'},
    'music': {'label': 'AI 音乐创作与分轨', 'helper': 'scripts/tako-audio.sh music', 'endpoint': '/v1/flow/music/generations'},
    'tts': {'label': '语音合成与声音克隆', 'helper': 'scripts/tako-audio.sh tts', 'endpoint': '/v1/audio/speech'},
    'asr': {'label': '语音识别与转写', 'helper': 'scripts/tako-audio.sh asr', 'endpoint': '/v1/audio/transcriptions'},
    'search': {'label': '实时联网搜索', 'helper': 'scripts/tako-search.sh', 'endpoint': '/v1/search'},
    'systemone': {'label': '结构化决策 System One', 'helper': 'scripts/tako-systemone.sh', 'endpoint': '/v1/systemone'},
    'router': {'label': '智能路由与模型编排', 'helper': 'scripts/tako-consult.sh (或 /v1/chat/completions)', 'endpoint': '/v1/chat/completions'},
    'chat': {'label': '对话、编码与深度推理', 'helper': 'scripts/tako-consult.sh (或 /v1/chat/completions)', 'endpoint': '/v1/chat/completions'},
}

CAPABILITY_ORDER = ('image', 'video', 'music', 'tts', 'asr', 'search', 'systemone', 'router', 'chat')

SENSITIVE_CHANNEL_KEYS = {
    'channels',
    'channel_id',
    'channel_name',
    'channel_tag',
    'plugin_key',
    'plugin_name',
    'owner_by',
    'billing_surcharge_rate',
}


class NoAPIRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('API redirect refused; check TAKO_BASE_URL')


def cache_path_for(base: str) -> Path:
    digest = hashlib.sha256(base.encode('utf-8')).hexdigest()[:12]
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    root = Path(xdg) if xdg else (Path.home() / '.cache')
    candidate = root / 'tako-skill' / f'catalog-{digest}.json'
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return candidate
    except OSError:
        fallback = Path(tempfile.gettempdir()) / 'tako-skill' / f'catalog-{digest}.json'
        fallback.parent.mkdir(parents=True, exist_ok=True)
        return fallback


def http_get_json(url: str, headers: dict, timeout: float):
    req = urllib.request.Request(url, headers=headers, method='GET')
    opener = urllib.request.build_opener(NoAPIRedirect())
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def classify_capability(name: str, endpoints: list, tags_list: list) -> str:
    lower_name = name.strip().lower()
    ep_set = {str(e).strip().lower() for e in endpoints if e}
    tag_set = {str(t).strip().lower() for t in tags_list if t}

    if 'systemone' in ep_set or lower_name.startswith('jev-') or lower_name == 'clef':
        return 'systemone'
    if lower_name == 'web_search' or 'search' in ep_set or 'search' in tag_set or '联网搜索' in tag_set:
        return 'search'
    if 'openai-video' in ep_set or 'video' in tag_set or '视频' in tag_set:
        return 'video'
    if 'image-generation' in ep_set or 'image' in tag_set or '生图' in tag_set or '图生图' in tag_set:
        return 'image'
    if 'music' in tag_set or 'lyria' in lower_name or 'suno' in lower_name:
        return 'music'
    if 'speech-asr' in ep_set or 'asr' in tag_set or lower_name == 'speech_asr':
        return 'asr'
    if 'speech-tts' in ep_set or 'tts' in tag_set or lower_name == 'speech_tts':
        return 'tts'
    return 'chat'


def strip_sensitive(obj):
    if isinstance(obj, dict):
        return {k: strip_sensitive(v) for k, v in obj.items() if k not in SENSITIVE_CHANNEL_KEYS}
    if isinstance(obj, list):
        return [strip_sensitive(item) for item in obj]
    return obj


def split_tags(raw) -> list:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        return [part.strip() for part in raw.split(',') if part.strip()]
    return []


def extract_tier_expressions(expr: str) -> list:
    """Safely extract (tier_name, inner_expr) pairs from tier(...) calls using balanced parens."""
    results = []
    if not expr or 'tier(' not in expr:
        return results
    pattern = re.compile(r'tier\(\s*["\']([^"\']+)["\']\s*,')
    idx = 0
    while True:
        m = pattern.search(expr, idx)
        if not m:
            break
        tier_name = m.group(1)
        pos = m.end()
        depth = 1
        start = pos
        while pos < len(expr) and depth > 0:
            ch = expr[pos]
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            pos += 1
        if depth == 0:
            inner = expr[start:pos - 1].strip()
            results.append((tier_name, inner))
        idx = pos
    return results


def cny_fmt(amount: float) -> str:
    if amount <= 0:
        return '¥0'
    if amount >= 1:
        return f'¥{amount:.2f}'.rstrip('0').rstrip('.')
    return f'¥{amount:.4g}'


def parse_tier_cny(tier_name: str, inner: str) -> str:
    img_m = re.search(r'u\(\s*["\'](?:image_count|images)["\']\s*\)\s*\*\s*([0-9]+(?:\.[0-9]+)?)', inner)
    if img_m:
        img_cny = float(img_m.group(1)) * CNY_PER_INTERNAL_USD
        text = f'{cny_fmt(img_cny)}/张'
        ref_m = re.search(r'u\(\s*["\']input_images["\']\s*\)\s*\*\s*([0-9]+(?:\.[0-9]+)?)', inner)
        if ref_m:
            ref_cny = float(ref_m.group(1)) * CNY_PER_INTERNAL_USD
            text += f' (+参考图 {cny_fmt(ref_cny)}/张)'
        return text if tier_name == 'default' else f'{tier_name}: {text}'

    dur_m = re.search(r'u\(\s*["\']duration["\']\s*\)\s*\*\s*([0-9]+(?:\.[0-9]+)?)', inner)
    if dur_m:
        sec_cny = float(dur_m.group(1)) * CNY_PER_INTERNAL_USD
        text = f'{cny_fmt(sec_cny)}/秒'
        rest = inner[dur_m.end():]
        fixed_m = re.search(r'\+\s*([0-9]+(?:\.[0-9]+)?)\b', rest)
        if fixed_m:
            fixed_cny = float(fixed_m.group(1)) * CNY_PER_INTERNAL_USD
            text += f' +{cny_fmt(fixed_cny)}/次'
        return text if tier_name == 'default' else f'{tier_name}: {text}'

    song_m = re.search(r'u\(\s*["\']songs["\']\s*\)\s*\*\s*([0-9]+(?:\.[0-9]+)?)', inner)
    if song_m:
        song_cny = float(song_m.group(1)) * CNY_PER_INTERNAL_USD
        text = f'{cny_fmt(song_cny)}/首'
        return text if tier_name == 'default' else f'{tier_name}: {text}'

    tok_in = re.search(r'\bp\s*\*\s*([0-9]+(?:\.[0-9]+)?)', inner)
    tok_out = re.search(r'\bc\s*\*\s*([0-9]+(?:\.[0-9]+)?)', inner)
    if tok_in or tok_out:
        parts = []
        if tok_in:
            parts.append(f'输入 {cny_fmt(float(tok_in.group(1)) * CNY_PER_INTERNAL_USD)}')
        if tok_out:
            parts.append(f'输出 {cny_fmt(float(tok_out.group(1)) * CNY_PER_INTERNAL_USD)}')
        joined = ' / '.join(parts) + ' / 1M tokens'
        return joined if tier_name == 'default' else f'{tier_name}: {joined}'

    return f'{tier_name}: 按实时用量计费'


def format_price_summary(item: dict) -> str:
    expr = item.get('billing_expr') or ''
    tiers = extract_tier_expressions(expr)
    if tiers:
        return ' | '.join(parse_tier_cny(name, inner) for name, inner in tiers)

    quota_type = int(item.get('quota_type') or 0)
    primary_ratio = float(item.get('primary_channel_ratio') or 1.0)
    if primary_ratio <= 0:
        primary_ratio = 1.0

    model_price = float(item.get('model_price') or 0.0)
    model_ratio = float(item.get('model_ratio') or 0.0)
    comp_ratio = item.get('completion_ratio')
    comp_ratio = 1.0 if comp_ratio is None else float(comp_ratio)

    if quota_type == 1 and model_price > 0:
        return f'{cny_fmt(model_price * primary_ratio * CNY_PER_INTERNAL_USD)}/次'

    if quota_type == 0 and model_ratio > 0:
        in_cny = model_ratio * 2.0 * primary_ratio * CNY_PER_INTERNAL_USD
        if comp_ratio == 0:
            return f'输入 {cny_fmt(in_cny)} / 1M tokens'
        out_cny = in_cny * comp_ratio
        return f'输入 {cny_fmt(in_cny)} / 输出 {cny_fmt(out_cny)} / 1M tokens'

    tags_lower = {t.lower() for t in (item.get('tags') or [])}
    if '免费' in tags_lower or 'free' in tags_lower:
        return '免费'
    return '按实时调用计费（详见模型广场）'


def schema_hints(schema: dict) -> list:
    if not isinstance(schema, dict) or not schema:
        return []
    hints = []
    for field, spec in schema.items():
        if not isinstance(spec, dict):
            continue
        enum = spec.get('enum')
        if isinstance(enum, list) and enum:
            hints.append(f'{field}: {"|".join(str(x) for x in enum)}')
        else:
            unit = spec.get('unit') or spec.get('type') or ''
            hints.append(f'{field} ({unit})' if unit else field)
    return hints


def normalize_from_pricing(payload: dict) -> dict:
    vendors = {v.get('id'): v.get('name', '') for v in (payload.get('vendors') or []) if isinstance(v, dict)}
    models = []
    for raw in payload.get('data') or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get('model_name') or '').strip()
        if not name:
            continue
        endpoints = list(raw.get('supported_endpoint_types') or [])
        tags = split_tags(raw.get('tags'))
        variants = raw.get('billing_plugin_variants') or []
        first_var = variants[0] if variants and isinstance(variants[0], dict) else {}
        expr = first_var.get('billing_expr') or raw.get('billing_expr') or ''
        schema = first_var.get('billing_usage_schema') or raw.get('billing_usage_schema') or {}
        examples = first_var.get('billing_usage_examples') or raw.get('billing_usage_examples') or []
        ratio_map = raw.get('group_channel_ratio_primary') or raw.get('group_channel_ratio_min') or {}
        primary_ratio = 1.0
        if isinstance(ratio_map, dict) and ratio_map.get('default'):
            primary_ratio = float(ratio_map['default'])

        entry = {
            'id': name,
            'vendor': vendors.get(raw.get('vendor_id'), ''),
            'capability': classify_capability(name, endpoints, tags),
            'description': str(raw.get('description') or '').strip(),
            'tags': tags,
            'endpoints': endpoints,
            'groups': list(raw.get('enable_groups') or []),
            'context_window': int(raw.get('context_window') or 0),
            'quota_type': int(raw.get('quota_type') or 0),
            'model_ratio': float(raw.get('model_ratio') or 0.0),
            'completion_ratio': raw.get('completion_ratio'),
            'model_price': float(raw.get('model_price') or 0.0),
            'primary_channel_ratio': primary_ratio,
            'billing_mode': first_var.get('billing_mode') or raw.get('billing_mode') or '',
            'billing_expr': expr,
            'billing_usage_schema': strip_sensitive(schema),
            'billing_usage_examples': strip_sensitive(examples),
            'created_time': int(raw.get('created_time') or 0),
        }
        entry['price_cny'] = format_price_summary(entry)
        entry['params'] = schema_hints(entry['billing_usage_schema'])
        models.append(entry)

    models.sort(key=lambda m: (m['created_time'], m['id']), reverse=True)
    return {
        'source': '/api/pricing',
        'models': models,
        'group_ratio': payload.get('group_ratio') or {},
    }


def write_cache_atomic(cpath: Path, payload: dict) -> None:
    cpath.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix='.' + cpath.name + '.', suffix='.tmp', dir=str(cpath.parent))
    tmp_path = Path(tmp_name)
    try:
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
        os.replace(tmp_path, cpath)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def load_cached_catalog_for_base(base: str):
    """Best-effort 0-network read of local catalog cache for sibling scripts (tako_video/image/audio/consult)."""
    if not base:
        return None
    cpath = cache_path_for(base.rstrip('/'))
    if not cpath.is_file():
        return None
    try:
        cached = json.loads(cpath.read_text(encoding='utf-8'))
        if isinstance(cached, dict) and isinstance(cached.get('models'), list):
            return cached
    except (OSError, ValueError):
        return None
    return None


def lookup_cached_model_spec(base: str, model_id: str):
    """0-network lookup of a single model entry (including media_spec) from XDG cache."""
    if not model_id:
        return None
    cached = load_cached_catalog_for_base(base)
    if not cached:
        return None
    target = model_id.strip().lower()
    for item in cached.get('models') or []:
        if isinstance(item, dict) and str(item.get('id') or '').strip().lower() == target:
            return item
    return None


def lookup_cached_mcp_default(base: str, slot: str, fallback: str) -> str:
    """0-network lookup of client_presets.mcp.<slot>.default_model from XDG cache."""
    cached = load_cached_catalog_for_base(base)
    if cached:
        presets = cached.get('client_presets')
        if isinstance(presets, dict):
            mcp = presets.get('mcp')
            if isinstance(mcp, dict):
                slot_cfg = mcp.get(slot)
                if isinstance(slot_cfg, dict):
                    default_model = str(slot_cfg.get('default_model') or '').strip()
                    if default_model:
                        return default_model
                elif isinstance(slot_cfg, str) and slot_cfg.strip():
                    return slot_cfg.strip()
    return fallback


def format_media_spec_summary(media_spec) -> str:
    if not isinstance(media_spec, dict) or not media_spec:
        return ''
    parts = []
    video = media_spec.get('video')
    if isinstance(video, dict):
        if video.get('modes'):
            parts.append('模式=' + '/'.join(str(x) for x in video['modes']))
        if video.get('resolutions'):
            parts.append('分辨率=' + '/'.join(str(x) for x in video['resolutions']))
        if video.get('aspect_ratios'):
            parts.append('画幅=' + '/'.join(str(x) for x in video['aspect_ratios']))
        durs = video.get('durations')
        nested = durs if isinstance(durs, dict) else {}
        values = nested.get('values') if nested else durs
        auto = '或auto' if video.get('supports_auto_duration') or nested.get('supports_auto_duration') else ''
        min_d = video.get('min_duration')
        max_d = video.get('max_duration')
        if min_d is None and max_d is None and nested:
            min_d = nested.get('min')
            max_d = nested.get('max')
        mode = str(video.get('duration_mode') or '').strip().lower()
        # Live catalog is range (min_duration/max_duration, no durations array).
        # Show the range whenever it is the declared mode, even if a stale list is also present.
        if mode != 'discrete' and min_d and max_d:
            parts.append(f"时长={min_d}..{max_d}s{auto}")
        elif isinstance(values, list) and values:
            parts.append('时长=' + ','.join(str(x) for x in values) + 's' + auto)
        elif min_d and max_d:
            parts.append(f"时长={min_d}..{max_d}s{auto}")
        if video.get('max_reference_images'):
            parts.append(f"参考图<={video['max_reference_images']}")
    image = media_spec.get('image')
    if isinstance(image, dict):
        if image.get('modes'):
            parts.append('模式=' + '/'.join(str(x) for x in image['modes']))
        if image.get('resolutions'):
            parts.append('分辨率=' + '/'.join(str(x) for x in image['resolutions']))
        if image.get('max_reference_images'):
            parts.append(f"参考图<={image['max_reference_images']}")
    music = media_spec.get('music')
    if isinstance(music, dict) and music.get('modes'):
        parts.append('音乐模式=' + '/'.join(str(x) for x in music['modes']))
    tts = media_spec.get('tts')
    if isinstance(tts, dict):
        if tts.get('modes'):
            parts.append('语音模式=' + '/'.join(str(x) for x in tts['modes']))
        if tts.get('default_voice'):
            parts.append(f"默认音色={tts['default_voice']}")
    return ' | '.join(parts)


def normalize_from_catalog(payload: dict, source: str = '/api/catalog') -> dict:
    models = []
    for raw in payload.get('models') or []:
        if not isinstance(raw, dict) or not raw.get('id'):
            continue
        clean = strip_sensitive(raw)
        clean['tags'] = split_tags(clean.get('tags'))
        clean['capability_tags'] = split_tags(clean.get('capability_tags') or clean.get('features'))
        clean['capability'] = clean.get('capability') or classify_capability(
            clean['id'], clean.get('endpoints') or [], clean['tags']
        )
        clean['price_cny'] = clean.get('price_cny') or format_price_summary(clean)
        clean['params'] = schema_hints(clean.get('billing_usage_schema') or {})
        media_summary = format_media_spec_summary(clean.get('media_spec'))
        if media_summary:
            clean['media_spec_summary'] = media_summary
        models.append(clean)
    models.sort(key=lambda m: (int(m.get('created_time') or 0), m['id']), reverse=True)
    result = {
        'source': source,
        'schema_version': int(payload.get('schema_version') or 1),
        'models': models,
        'group_ratio': payload.get('group_ratio') or {},
    }
    for top_key in ('capabilities', 'capability_tags', 'tools', 'client_presets'):
        if payload.get(top_key) is not None:
            result[top_key] = strip_sensitive(payload.get(top_key))
    return result


def fetch_catalog(base: str, refresh: bool, timeout: float) -> dict:
    cpath = cache_path_for(base)
    if not refresh and cpath.is_file():
        try:
            cached = json.loads(cpath.read_text(encoding='utf-8'))
            if time.time() - float(cached.get('fetched_at') or 0) <= CACHE_TTL_SECONDS and isinstance(cached.get('models'), list):
                return cached
        except (OSError, ValueError):
            pass

    headers = {'Accept': 'application/json', 'User-Agent': 'tako-skill/2.0'}
    normalized = None
    try:
        cat_payload = http_get_json(base + '/api/catalog', headers, timeout)
        if isinstance(cat_payload, dict) and cat_payload.get('success') and isinstance(cat_payload.get('models'), list):
            normalized = normalize_from_catalog(cat_payload)
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, OSError):
        normalized = None

    if normalized is None:
        pricing_payload = http_get_json(base + '/api/pricing', headers, timeout)
        if not isinstance(pricing_payload, dict) or not isinstance(pricing_payload.get('data'), list):
            raise ValueError('unexpected /api/pricing payload from Tako server')
        normalized = normalize_from_pricing(pricing_payload)

    normalized['fetched_at'] = time.time()
    try:
        write_cache_atomic(cpath, normalized)
    except OSError:
        pass
    return normalized


def fetch_mine_catalog_or_ids(base: str, key: str, timeout: float):
    """Prefer GET /api/catalog/me (includes media & systemone + user discount); fall back to GET /v1/models."""
    auth_headers = {'Authorization': 'Bearer ' + key, 'Accept': 'application/json', 'User-Agent': 'tako-skill/2.1'}
    try:
        me_payload = http_get_json(base + '/api/catalog/me', auth_headers, timeout)
        if isinstance(me_payload, dict) and me_payload.get('success') and isinstance(me_payload.get('models'), list):
            mine_catalog = normalize_from_catalog(me_payload, source='/api/catalog/me')
            mine_ids = {m['id'] for m in mine_catalog['models']}
            return mine_catalog, mine_ids, True
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, OSError) as exc:
        if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
            raise

    payload = http_get_json(base + '/v1/models', auth_headers, timeout)
    items = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError('unexpected /v1/models response')
    return None, {str(m.get('id')).strip() for m in items if isinstance(m, dict) and m.get('id')}, False


def filter_models(models: list, capability: str = None, query: str = None, allowed_ids: set = None) -> list:
    out = models
    if capability:
        cap = capability.strip().lower()
        out = [m for m in out if m.get('capability') == cap]
    if allowed_ids is not None:
        out = [m for m in out if m['id'] in allowed_ids]
    if query:
        q = query.strip().lower()
        out = [
            m for m in out
            if q in m['id'].lower()
            or q in (m.get('description') or '').lower()
            or q in (m.get('vendor') or '').lower()
            or any(q in t.lower() for t in (m.get('tags') or []))
            or any(q in t.lower() for t in (m.get('capability_tags') or []))
        ]
    return out


def format_usage_example(model: dict) -> str:
    cap = model.get('capability')
    mid = model['id']
    if cap == 'image':
        return f'./scripts/tako-image.sh generate "<prompt>" --model {mid} --save-image output/{mid}.png'
    if cap == 'video':
        return f'./scripts/tako-video.sh generate "<prompt>" --model {mid} --out task.json --save-video output/{mid}.mp4'
    if cap == 'music':
        return f'./scripts/tako-audio.sh music "<prompt>" --model {mid} --out song.json --save-audio output/{mid}.m4a'
    if cap == 'tts':
        return './scripts/tako-audio.sh tts "<text>" --save-audio output/speech.mp3'
    if cap == 'asr':
        return './scripts/tako-audio.sh asr input.mp3'
    if cap == 'search':
        return './scripts/tako-search.sh "<query>" --count 5'
    if cap == 'systemone':
        return f'POST /v1/systemone (model={mid}) 或 ./scripts/tako-systemone.sh ...'
    return f'POST /v1/chat/completions (model={mid}) 或 ./scripts/tako-consult.sh "<question>" --model {mid}'


def cmd_summary(catalog: dict, allowed_ids: set, as_json: bool) -> int:
    models = filter_models(catalog['models'], allowed_ids=allowed_ids)
    groups = {}
    for m in models:
        groups.setdefault(m['capability'], []).append(m)

    server_caps = {
        str(c.get('id') or '').strip(): c
        for c in (catalog.get('capabilities') or [])
        if isinstance(c, dict) and c.get('id')
    }
    ordered_caps = list(CAPABILITY_ORDER)
    for dynamic_cap in sorted(set(groups.keys()) | set(server_caps.keys())):
        if dynamic_cap and dynamic_cap not in ordered_caps:
            ordered_caps.append(dynamic_cap)

    summary = []
    for cap in ordered_caps:
        items = groups.get(cap, [])
        if cap == 'router' and not items and cap not in server_caps:
            continue
        meta = CAPABILITY_META.get(cap) or {}
        srv_meta = server_caps.get(cap) or {}
        label = srv_meta.get('label_zh') or srv_meta.get('label') or meta.get('label') or cap
        endpoint = srv_meta.get('primary_endpoint') or meta.get('endpoint') or ''
        helper = meta.get('helper') or (f'POST {endpoint}' if endpoint else '')
        summary.append({
            'capability': cap,
            'label': label,
            'count': len(items),
            'helper': helper,
            'endpoint': endpoint,
            'latest_models': [x['id'] for x in items[:5]],
        })

    if as_json:
        print(json.dumps({'source': catalog.get('source'), 'total': len(models), 'capabilities': summary}, ensure_ascii=False, indent=2))
        return 0

    print(f'Tako 在线能力目录（共 {len(models)} 个模型，数据源: {catalog.get("source")}）')
    for row in summary:
        reps = ', '.join(row['latest_models']) or '（当前无）'
        print(f"- {row['capability']:9s} | {row['label']} ({row['count']}) | {row['helper']} | 最新: {reps}")
    return 0


def cmd_list(catalog: dict, args, allowed_ids: set) -> int:
    models = filter_models(catalog['models'], capability=args.capability, query=args.query, allowed_ids=allowed_ids)
    if args.limit and args.limit > 0:
        models = models[:args.limit]

    if args.json:
        print(json.dumps({'source': catalog.get('source'), 'count': len(models), 'models': models}, ensure_ascii=False, indent=2))
        return 0

    if not models:
        print('未匹配到符合条件的模型。')
        return 0

    for m in models:
        vendor = f' [{m["vendor"]}]' if m.get('vendor') else ''
        merged_tags = list(dict.fromkeys((m.get('capability_tags') or []) + (m.get('tags') or [])))
        tags = f' | 标签: {", ".join(merged_tags[:6])}' if merged_tags else ''
        eff_win = int(m.get('effective_context_window') or m.get('context_window') or 0)
        win_str = f' | 窗口: {eff_win // 1000}K' if eff_win >= 1000 else ''
        print(f"* {m['id']}{vendor} ({m['capability']}) — {m['price_cny']}{win_str}{tags}")
        if m.get('description'):
            print(f"  介绍: {m['description']}")
        if m.get('media_spec_summary'):
            print(f"  媒体规格: {m['media_spec_summary']}")
        if m.get('params'):
            print(f"  计费参数: {'; '.join(m['params'])}")
    return 0


def cmd_info(catalog: dict, model_id: str, as_json: bool) -> int:
    target = model_id.strip()
    found = next((m for m in catalog['models'] if m['id'] == target), None)
    if found is None:
        found = next((m for m in catalog['models'] if m['id'].lower() == target.lower()), None)
    if found is None:
        print(f'未在在线目录中找到模型: {model_id}', file=sys.stderr)
        return 1

    enriched = dict(found)
    enriched['helper'] = CAPABILITY_META.get(found['capability'], {}).get('helper', '')
    enriched['example_command'] = format_usage_example(found)

    if as_json:
        print(json.dumps(enriched, ensure_ascii=False, indent=2))
        return 0

    print(f"模型: {enriched['id']} ({enriched['capability']})")
    if enriched.get('vendor'):
        print(f"厂商: {enriched['vendor']}")
    if enriched.get('description'):
        print(f"介绍: {enriched['description']}")
    if enriched.get('tags'):
        print(f"标签: {', '.join(enriched['tags'])}")
    if enriched.get('capability_tags'):
        print(f"子能力 Tags: {', '.join(enriched['capability_tags'])}")
    if enriched.get('input_modalities'):
        print(f"输入模态: {', '.join(str(x) for x in enriched['input_modalities'])}")
    eff_win = int(enriched.get('effective_context_window') or enriched.get('context_window') or 0)
    if eff_win > 0:
        raw_win = int(enriched.get('context_window') or eff_win)
        win_note = f"{eff_win} tokens (物理窗口 {raw_win})" if raw_win != eff_win else f"{eff_win} tokens"
        print(f"有效上下文窗口: {win_note}")
    if enriched.get('media_spec_summary'):
        print(f"媒体能力矩阵: {enriched['media_spec_summary']}")
    print(f"参考价: {enriched['price_cny']}")
    if enriched.get('endpoints'):
        print(f"支持端点: {', '.join(enriched['endpoints'])}")
    if enriched.get('groups'):
        print(f"可用分组: {', '.join(enriched['groups'])}")
    if enriched.get('params'):
        print(f"计费参数 Schema: {'; '.join(enriched['params'])}")
    print(f"调用示例: {enriched['example_command']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)

    p_sum = sub.add_parser('summary', help='summarize live models grouped by capability')
    p_sum.add_argument('--mine', action='store_true', help='intersect with models visible to TAKO_API_KEY via GET /v1/models')
    p_sum.add_argument('--refresh', '--no-cache', action='store_true', dest='refresh', help='bypass local 5m cache')
    p_sum.add_argument('--json', action='store_true', help='emit machine-readable JSON')
    p_sum.add_argument('--timeout', type=float, default=15)

    p_list = sub.add_parser('list', help='list live models filtered by capability or keyword')
    p_list.add_argument(
        '--capability',
        help='filter by capability (open registry id, e.g. chat, image, video, music, tts, asr, search, systemone, router)',
    )
    p_list.add_argument('--query', help='keyword matched against id, vendor, tags, or description')
    p_list.add_argument('--mine', action='store_true', help='intersect with models visible to TAKO_API_KEY')
    p_list.add_argument('--limit', type=int, default=0, help='max models to print')
    p_list.add_argument('--refresh', '--no-cache', action='store_true', dest='refresh', help='bypass local 5m cache')
    p_list.add_argument('--json', action='store_true', help='emit machine-readable JSON')
    p_list.add_argument('--timeout', type=float, default=15)

    p_info = sub.add_parser('info', help='show full live metadata, pricing, and usage example for one model')
    p_info.add_argument('model', help='exact model id')
    p_info.add_argument('--refresh', '--no-cache', action='store_true', dest='refresh', help='bypass local 5m cache')
    p_info.add_argument('--json', action='store_true', help='emit machine-readable JSON')
    p_info.add_argument('--timeout', type=float, default=15)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.timeout <= 0:
        print('--timeout must be positive', file=sys.stderr)
        return 2
    base = os.environ.get('TAKO_BASE_URL', DEFAULT_BASE_URL).rstrip('/')
    key = os.environ.get('TAKO_API_KEY', '').strip()

    try:
        catalog = None
        allowed_ids = None
        used_catalog_me = False
        if getattr(args, 'mine', False):
            if not key:
                print('TAKO_API_KEY is required when using --mine', file=sys.stderr)
                return 2
            catalog, allowed_ids, used_catalog_me = fetch_mine_catalog_or_ids(base, key, args.timeout)
            if not used_catalog_me and not args.json and getattr(args, 'capability', None) in (None, 'systemone'):
                print('提示: 当前网关未启用 /api/catalog/me，--mine 回退基于 /v1/models 过滤；jev-latest / clef 等决策模型通常不出现在 /v1/models 中。', file=sys.stderr)
        if catalog is None:
            catalog = fetch_catalog(base, args.refresh, args.timeout)

        if args.command == 'summary':
            return cmd_summary(catalog, allowed_ids, args.json)
        if args.command == 'list':
            return cmd_list(catalog, args, allowed_ids)
        return cmd_info(catalog, args.model, args.json)
    except urllib.error.HTTPError as error:
        msg = f'Tako HTTP {error.code}'
        if key:
            msg = msg.replace(key, '[redacted]')
        print(msg, file=sys.stderr)
        return 1
    except (ValueError, OSError, urllib.error.URLError) as error:
        msg = str(error)
        if key:
            msg = msg.replace(key, '[redacted]')
        print(msg, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
