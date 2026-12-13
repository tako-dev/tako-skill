import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tako_catalog.py'

SAMPLE_PRICING = {
    'success': True,
    'vendors': [
        {'id': 9, 'name': '字节跳动', 'icon': 'Doubao.Color'},
        {'id': 2, 'name': '阿里巴巴', 'icon': 'Wan'},
        {'id': 3, 'name': 'OpenAI', 'icon': 'OpenAI'},
    ],
    'group_ratio': {'mini': 1, '按量计费': 1},
    'data': [
        {
            'model_name': 'doubao-seedream-5.5',
            'description': '豆包 Seedream 5.5 旗舰图像生成与编辑模型',
            'tags': 'Image,生图,图生图,4K,Seedream',
            'vendor_id': 9,
            'quota_type': 0,
            'model_ratio': 0,
            'completion_ratio': 1,
            'enable_groups': ['default', 'mini'],
            'supported_endpoint_types': ['image-generation', 'openai'],
            'channels': [{'channel_id': 999, 'channel_name': 'INTERNAL-SECRET-CH', 'channel_ratio': 1}],
            'billing_plugin_variants': [{
                'plugin_key': 'secret-plugin',
                'plugin_name': 'Secret Upstream',
                'billing_expr': 'u("resolution") == "4k" ? tier("4k", u("image_count") * 1.716 + u("input_images") * 0.165) : tier("1.5k", u("image_count") * 0.429 + u("input_images") * 0.165)',
                'billing_usage_schema': {
                    'image_count': {'type': 'number', 'unit': 'count'},
                    'input_images': {'type': 'number', 'unit': 'count'},
                    'resolution': {'enum': ['1.5k', '2k', '4k']},
                },
            }],
            'created_time': 1790000200,
        },
        {
            'model_name': 'doubao-seedance-2.0',
            'description': '字节跳动豆包 Seedance 2.0 旗舰视频生成模型',
            'tags': 'Video,视频,首尾帧,4K',
            'vendor_id': 9,
            'quota_type': 0,
            'supported_endpoint_types': ['openai-video', 'openai'],
            'enable_groups': ['default'],
            'billing_plugin_variants': [{
                'plugin_key': 'secret-plugin',
                'billing_expr': 'u("resolution") == "720p" ? tier("720p", u("duration") * 2.3593) : tier("480p", u("duration") * 1.0494)',
                'billing_usage_schema': {
                    'duration': {'type': 'number', 'unit': 'second'},
                    'resolution': {'enum': ['480p', '720p']},
                },
            }],
            'created_time': 1790000100,
        },
        {
            'model_name': 'lyria-3.5',
            'description': 'Google Lyria 3.5 AI 音乐创作',
            'tags': 'Audio,Music',
            'supported_endpoint_types': ['openai'],
            'billing_expr': 'tier("default", u("songs") * 0.6)',
            'created_time': 1789000000,
        },
        {
            'model_name': 'speech_tts',
            'description': '语音合成入口',
            'tags': 'Audio,TTS',
            'supported_endpoint_types': ['speech-tts'],
            'created_time': 1788000000,
        },
        {
            'model_name': 'speech_asr',
            'description': '语音识别入口',
            'tags': 'Audio,ASR',
            'supported_endpoint_types': ['speech-asr'],
            'created_time': 1788000000,
        },
        {
            'model_name': 'web_search',
            'description': '实时联网搜索',
            'tags': 'Search',
            'supported_endpoint_types': ['openai'],
            'created_time': 1788000000,
        },
        {
            'model_name': 'jev-latest',
            'description': 'System One 结构化决策模型',
            'tags': '决策',
            'quota_type': 0,
            'model_ratio': 0.042,
            'completion_ratio': 0,
            'group_channel_ratio_primary': {'default': 23},
            'supported_endpoint_types': ['systemone'],
            'created_time': 1788000000,
        },
        {
            'model_name': 'gpt-6.2-sol',
            'description': '推理与编码旗舰模型',
            'tags': 'Vision,1M',
            'vendor_id': 3,
            'quota_type': 0,
            'model_ratio': 1.0,
            'completion_ratio': 5.0,
            'group_channel_ratio_primary': {'default': 1.5},
            'supported_endpoint_types': ['openai', 'anthropic'],
            'created_time': 1789500000,
        },
    ],
}


class CatalogHelperContract(unittest.TestCase):
    def test_prefers_api_catalog_when_available_and_caches(self):
        hits = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                hits.append(self.path)
                if self.path == '/api/catalog':
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        'success': True,
                        'models': [{
                            'id': 'future-model-9',
                            'vendor': 'FutureLab',
                            'capability': 'image',
                            'description': '未来新上线图像模型',
                            'tags': ['Image'],
                            'endpoints': ['image-generation'],
                            'billing_expr': 'tier("default", u("image_count") * 0.9)',
                            'created_time': 1800000000,
                        }],
                    }).encode())
                    return
                self.send_response(404)
                self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                env = dict(os.environ, TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}', XDG_CACHE_HOME=tmp)
                r1 = subprocess.run(['python3', str(SCRIPT), 'list', '--capability', 'image'], env=env, capture_output=True, text=True)
                self.assertEqual(r1.returncode, 0, r1.stderr)
                self.assertIn('future-model-9', r1.stdout)
                self.assertIn('¥0.3/张', r1.stdout)
                self.assertEqual(hits, ['/api/catalog'])

                # Second call uses cache unless --refresh is passed
                r2 = subprocess.run(['python3', str(SCRIPT), 'info', 'future-model-9', '--json'], env=env, capture_output=True, text=True)
                self.assertEqual(r2.returncode, 0, r2.stderr)
                self.assertEqual(hits, ['/api/catalog'])

                r3 = subprocess.run(['python3', str(SCRIPT), 'summary', '--refresh'], env=env, capture_output=True, text=True)
                self.assertEqual(r3.returncode, 0, r3.stderr)
                self.assertEqual(hits, ['/api/catalog', '/api/catalog'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_falls_back_to_pricing_sanitizes_channels_and_filters_mine(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/api/catalog':
                    self.send_response(404)
                    self.end_headers()
                    return
                if self.path == '/api/pricing':
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps(SAMPLE_PRICING).encode())
                    return
                if self.path == '/v1/models':
                    if self.headers.get('Authorization') != 'Bearer key-abc':
                        self.send_response(401)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'object': 'list', 'data': [{'id': 'doubao-seedream-5.5'}, {'id': 'gpt-6.2-sol'}]}).encode())
                    return
                self.send_response(404)
                self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                env = dict(
                    os.environ,
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                    TAKO_API_KEY='key-abc',
                    XDG_CACHE_HOME=tmp,
                )
                r_all = subprocess.run(['python3', str(SCRIPT), 'list', '--json'], env=env, capture_output=True, text=True)
                self.assertEqual(r_all.returncode, 0, r_all.stderr)
                combined = r_all.stdout + r_all.stderr
                for forbidden in ('INTERNAL-SECRET-CH', 'secret-plugin', 'Secret Upstream', 'channel_id', 'channel_name', 'plugin_key'):
                    self.assertNotIn(forbidden, combined)

                data = json.loads(r_all.stdout)
                self.assertEqual(data['source'], '/api/pricing')
                by_id = {m['id']: m for m in data['models']}
                self.assertEqual(by_id['doubao-seedream-5.5']['capability'], 'image')
                self.assertIn('4k: ¥0.572/张 (+参考图 ¥0.055/张)', by_id['doubao-seedream-5.5']['price_cny'])
                self.assertEqual(by_id['doubao-seedance-2.0']['capability'], 'video')
                self.assertIn('720p: ¥0.7864/秒', by_id['doubao-seedance-2.0']['price_cny'])
                self.assertEqual(by_id['lyria-3.5']['capability'], 'music')
                self.assertEqual(by_id['lyria-3.5']['price_cny'], '¥0.2/首')
                self.assertEqual(by_id['speech_tts']['capability'], 'tts')
                self.assertEqual(by_id['speech_asr']['capability'], 'asr')
                self.assertEqual(by_id['web_search']['capability'], 'search')
                self.assertEqual(by_id['jev-latest']['capability'], 'systemone')
                self.assertEqual(by_id['gpt-6.2-sol']['capability'], 'chat')
                self.assertIn('输入 ¥1 / 输出 ¥5 / 1M tokens', by_id['gpt-6.2-sol']['price_cny'])

                r_mine = subprocess.run(['python3', str(SCRIPT), 'list', '--mine', '--json'], env=env, capture_output=True, text=True)
                self.assertEqual(r_mine.returncode, 0, r_mine.stderr)
                mine_ids = [m['id'] for m in json.loads(r_mine.stdout)['models']]
                self.assertEqual(sorted(mine_ids), ['doubao-seedream-5.5', 'gpt-6.2-sol'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_catalog_me_open_capabilities_media_spec_and_zero_surcharge_leak(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/api/catalog/me':
                    if self.headers.get('Authorization') != 'Bearer key-me-99':
                        self.send_response(401)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        'success': True,
                        'schema_version': 2,
                        'billing_surcharge_rate': 1.25,
                        'capabilities': [
                            {'id': 'video', 'label_zh': '视频生成', 'primary_endpoint': '/v1/videos/generations'},
                            {'id': '3d', 'label_zh': '3D 资产生成', 'primary_endpoint': '/v1/3d/generations'},
                        ],
                        'models': [
                            {
                                'id': 'jev-latest',
                                'capability': 'systemone',
                                'description': 'System One 决策模型',
                                'endpoints': ['systemone'],
                                'channel_tag': 'secret-pool',
                                'created_time': 1800000100,
                            },
                            {
                                'id': 'mesh-forge-1',
                                'capability': '3d',
                                'capability_tags': ['3d.pbr', '3d.image_to_3d'],
                                'description': '开放能力注册表新增 3D 模型',
                                'endpoints': ['3d-generation'],
                                'created_time': 1800000200,
                            },
                            {
                                'id': 'happywan-pro',
                                'capability': 'video',
                                'capability_tags': ['video.first_last_frame', 'video.audio_sync'],
                                'media_spec': {
                                    'video': {
                                        'modes': ['text_to_video', 'image_to_video', 'first_last_frame', 'reference_to_video'],
                                        'resolutions': ['480p', '720p', '1080p'],
                                        'duration_mode': 'range',
                                        'min_duration': 2,
                                        'max_duration': 45,
                                        'default_duration': 5,
                                        'supports_auto_duration': True,
                                        'max_reference_images': 50,
                                    }
                                },
                                'created_time': 1800000300,
                            },
                            {
                                'id': 'clip-steps',
                                'capability': 'video',
                                'media_spec': {
                                    'video': {
                                        'modes': ['text_to_video'],
                                        'duration_mode': 'discrete',
                                        'durations': [4, 8],
                                    }
                                },
                                'created_time': 1800000250,
                            },
                        ],
                    }).encode())
                    return
                self.send_response(404)
                self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                env = dict(
                    os.environ,
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                    TAKO_API_KEY='key-me-99',
                    XDG_CACHE_HOME=tmp,
                )
                r_3d = subprocess.run(
                    ['python3', str(SCRIPT), 'list', '--mine', '--capability', '3d', '--json'],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_3d.returncode, 0, r_3d.stderr)
                parsed = json.loads(r_3d.stdout)
                self.assertEqual(parsed['source'], '/api/catalog/me')
                self.assertEqual([m['id'] for m in parsed['models']], ['mesh-forge-1'])
                self.assertNotIn('billing_surcharge_rate', r_3d.stdout)
                self.assertNotIn('secret-pool', r_3d.stdout)

                r_sum = subprocess.run(
                    ['python3', str(SCRIPT), 'summary', '--mine', '--json'],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_sum.returncode, 0, r_sum.stderr)
                caps = {c['capability']: c for c in json.loads(r_sum.stdout)['capabilities']}
                self.assertEqual(caps['3d']['count'], 1)
                self.assertEqual(caps['3d']['label'], '3D 资产生成')
                self.assertEqual(caps['systemone']['count'], 1)

                r_list = subprocess.run(
                    ['python3', str(SCRIPT), 'list', '--mine', '--capability', 'video'],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_list.returncode, 0, r_list.stderr)
                self.assertIn('时长=2..45s或auto', r_list.stdout)
                self.assertIn('时长=4,8s', r_list.stdout)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
