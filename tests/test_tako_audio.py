import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SH_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tako-audio.sh'
PY_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tako_audio.py'
FAKE_MP3 = b'ID3\x03\x00\x00\x00\x00\x00\x10FAKE-MP3-AUDIO-BYTES'
FAKE_WAV = b'RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00'


class AudioHelperContract(unittest.TestCase):
    def test_tts_default_and_metadata_out(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                body = self.rfile.read(length)
                received.append((self.path, dict(self.headers), body))
                self.send_response(200)
                self.send_header('Content-Type', 'audio/mpeg')
                self.send_header('x-speech-final-text-preview', 'ni hao, welcome to bingtang tts')
                self.end_headers()
                self.wfile.write(FAKE_MP3)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                audio_out = root / 'hello.mp3'
                meta_out = root / 'meta.json'
                env = dict(
                    os.environ,
                    TAKO_API_KEY='test-user-key',
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                )
                run = subprocess.run(
                    [
                        str(SH_SCRIPT),
                        'tts',
                        '你好，欢迎使用冰糖配音',
                        '--save-audio',
                        str(audio_out),
                        '--out',
                        str(meta_out),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(audio_out.read_bytes(), FAKE_MP3)
                meta = json.loads(meta_out.read_text(encoding='utf-8'))
                self.assertEqual(meta['saved_path'], str(audio_out))
                self.assertEqual(meta['model'], 'mimo-v2.5-tts')
                self.assertEqual(meta['voice'], '冰糖')
                self.assertEqual(meta['response_format'], 'mp3')
                self.assertEqual(meta['bytes'], len(FAKE_MP3))
                self.assertEqual(meta['x-speech-final-text-preview'], 'ni hao, welcome to bingtang tts')
                path, headers, body = received[-1]
                self.assertEqual(path, '/v1/audio/speech')
                self.assertEqual(headers['Authorization'], 'Bearer test-user-key')
                payload = json.loads(body)
                self.assertEqual(payload['model'], 'mimo-v2.5-tts')
                self.assertEqual(payload['voice'], '冰糖')
                self.assertEqual(payload['input'], '你好，欢迎使用冰糖配音')
                self.assertEqual(payload['response_format'], 'mp3')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_tts_instruct_and_voiceclone_model_autoswitch_and_explicit_override(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                received.append((self.path, json.loads(body)))
                self.send_response(200)
                self.send_header('Content-Type', 'audio/wav')
                self.end_headers()
                self.wfile.write(FAKE_WAV)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                sample = root / 'sample.mp3'
                sample.write_bytes(FAKE_MP3)
                env = dict(
                    os.environ,
                    TAKO_API_KEY='test-user-key',
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                )

                # --instructions auto-switches to mimo-v2.5-tts-instruct
                run1 = subprocess.run(
                    [
                        'python3',
                        str(PY_SCRIPT),
                        'tts',
                        '窗外正下着细雨。',
                        '--instructions',
                        '语速舒缓，温柔电台口吻',
                        '--format',
                        'wav',
                        '--speed',
                        '0.95',
                        '--save-audio',
                        str(root / 'instruct.wav'),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run1.returncode, 0, run1.stderr)
                _, req1 = received[-1]
                self.assertEqual(req1['model'], 'mimo-v2.5-tts-instruct')
                self.assertEqual(req1['instructions'], '语速舒缓，温柔电台口吻')
                self.assertEqual(req1['response_format'], 'wav')
                self.assertEqual(req1['speed'], 0.95)

                # --voice-sample auto-switches to mimo-v2.5-tts-voiceclone
                run2 = subprocess.run(
                    [
                        'python3',
                        str(PY_SCRIPT),
                        'tts',
                        '用参考音色朗读这段话。',
                        '--voice-sample',
                        str(sample),
                        '--save-audio',
                        str(root / 'clone.mp3'),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run2.returncode, 0, run2.stderr)
                _, req2 = received[-1]
                self.assertEqual(req2['model'], 'mimo-v2.5-tts-voiceclone')
                self.assertTrue(req2['voice'].startswith('data:audio/mpeg;base64,'))
                self.assertEqual(base64.b64decode(req2['voice'].split(',', 1)[1]), FAKE_MP3)

                # explicit --model is preserved even when --instructions is set
                run3 = subprocess.run(
                    [
                        'python3',
                        str(PY_SCRIPT),
                        'tts',
                        '测试显式模型保留',
                        '--model',
                        'mimo-v2.5-tts',
                        '--instructions',
                        '轻快',
                        '--save-audio',
                        str(root / 'explicit.mp3'),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run3.returncode, 0, run3.stderr)
                _, req3 = received[-1]
                self.assertEqual(req3['model'], 'mimo-v2.5-tts')
                self.assertEqual(req3['instructions'], '轻快')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_tts_rejects_oversized_sample_and_overwrites_and_bad_responses(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                calls.append(self.path)
                if self.path == '/v1/audio/speech' and len(calls) == 1:
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"upstream returned json"}}')
                elif len(calls) == 2:
                    self.send_response(502)
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"bad gateway"}}')
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'')

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                env = dict(
                    os.environ,
                    TAKO_API_KEY='secret-audio-key',
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                )

                # Oversized voice sample (> 10485760 bytes) fails before any HTTP call
                big_sample = root / 'big.wav'
                with big_sample.open('wb') as f:
                    f.truncate(10485761)
                r_big = subprocess.run(
                    [
                        'python3',
                        str(PY_SCRIPT),
                        'tts',
                        'hello',
                        '--voice-sample',
                        str(big_sample),
                        '--save-audio',
                        str(root / 'out1.mp3'),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_big.returncode, 0)
                self.assertEqual(len(calls), 0)

                # Existing --save-audio refuses overwrite before HTTP call
                existing = root / 'exists.mp3'
                existing.write_bytes(b'old')
                r_exists = subprocess.run(
                    ['python3', str(PY_SCRIPT), 'tts', 'hello', '--save-audio', str(existing)],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_exists.returncode, 0)
                self.assertEqual(existing.read_bytes(), b'old')
                self.assertEqual(len(calls), 0)

                # Existing --out refuses overwrite before HTTP call
                existing_meta = root / 'exists.json'
                existing_meta.write_text('{}', encoding='utf-8')
                r_out_exists = subprocess.run(
                    [
                        'python3',
                        str(PY_SCRIPT),
                        'tts',
                        'hello',
                        '--save-audio',
                        str(root / 'fresh.mp3'),
                        '--out',
                        str(existing_meta),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_out_exists.returncode, 0)
                self.assertEqual(len(calls), 0)

                # 200 with JSON error payload must NOT write file
                bad_json_target = root / 'bad-json.mp3'
                bad_json_meta = root / 'bad-json.json'
                r_json = subprocess.run(
                    [
                        'python3',
                        str(PY_SCRIPT),
                        'tts',
                        'hello',
                        '--save-audio',
                        str(bad_json_target),
                        '--out',
                        str(bad_json_meta),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_json.returncode, 0)
                self.assertFalse(bad_json_target.exists())
                self.assertFalse(bad_json_meta.exists())

                # 502 HTTP error must NOT write file and must redact key
                http_err_target = root / 'http-err.mp3'
                r_http = subprocess.run(
                    ['python3', str(PY_SCRIPT), 'tts', 'hello', '--save-audio', str(http_err_target)],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_http.returncode, 0)
                self.assertIn('HTTP 502', r_http.stderr)
                self.assertFalse(http_err_target.exists())
                self.assertNotIn('secret-audio-key', r_http.stderr + r_http.stdout)

                # Empty 200 body must NOT write file
                empty_target = root / 'empty.mp3'
                r_empty = subprocess.run(
                    ['python3', str(PY_SCRIPT), 'tts', 'hello', '--save-audio', str(empty_target)],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_empty.returncode, 0)
                self.assertFalse(empty_target.exists())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_asr_multipart_and_error_handling(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                received.append((self.path, dict(self.headers), body))
                if len(received) == 1:
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({'text': '你好，Tako 语音转写成功。'}).encode('utf-8'))
                else:
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"invalid token"}}')

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                sample = root / 'clip.mp3'
                sample.write_bytes(FAKE_MP3)
                asr_json = root / 'asr.json'
                env = dict(
                    os.environ,
                    TAKO_API_KEY='test-asr-key',
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                )
                run = subprocess.run(
                    [
                        str(SH_SCRIPT),
                        'asr',
                        str(sample),
                        '--language',
                        'zh',
                        '--prompt',
                        'Tako Switch',
                        '--out',
                        str(asr_json),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout.strip(), '你好，Tako 语音转写成功。')
                self.assertEqual(json.loads(asr_json.read_text(encoding='utf-8'))['text'], '你好，Tako 语音转写成功。')
                path, headers, body = received[0]
                self.assertEqual(path, '/v1/audio/transcriptions')
                self.assertIn('multipart/form-data', headers['Content-Type'])
                self.assertIn(b'name="model"\r\n\r\nspeech_asr', body)
                self.assertIn(b'name="language"\r\n\r\nzh', body)
                self.assertIn(b'name="prompt"\r\n\r\nTako Switch', body)
                self.assertIn(FAKE_MP3, body)

                # Missing TAKO_API_KEY fails non-zero
                no_key_env = dict(os.environ)
                no_key_env.pop('TAKO_API_KEY', None)
                r_nokey = subprocess.run(
                    [str(SH_SCRIPT), 'asr', str(sample)],
                    env=no_key_env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_nokey.returncode, 0)

                # HTTP 401 fails non-zero and refuses to overwrite existing --out
                r_err = subprocess.run(
                    [str(SH_SCRIPT), 'asr', str(sample), '--out', str(root / 'err.json')],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_err.returncode, 0)
                self.assertFalse((root / 'err.json').exists())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_music_generate_polls_and_saves_audio_wav_cover(self):
        fake_m4a = b'\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00M4A mp42isomFAKE-M4A-DATA'
        fake_jpg = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00FAKE-JPG'
        calls = []
        polls = [0]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))).decode('utf-8'))
                calls.append(('POST', self.path, body))
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            'task_id': 'task_music_123',
                            'status': 'queued',
                            'model': body.get('model'),
                        }
                    ).encode('utf-8')
                )

            def do_GET(self):
                calls.append(('GET', self.path, None))
                if self.path == '/v1/flow/tasks/task_music_123':
                    polls[0] += 1
                    st = 'running' if polls[0] == 1 else 'SUCCESS'
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(
                        json.dumps(
                            {
                                'task_id': 'task_music_123',
                                'status': st,
                                'params': {'title': 'First Light', 'format': 'both'},
                            }
                        ).encode('utf-8')
                    )
                elif self.path == '/v1/tasks/task_music_123/artifacts/audio/content':
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/mp4')
                    self.end_headers()
                    self.wfile.write(fake_m4a)
                elif self.path == '/v1/tasks/task_music_123/artifacts/audio_wav/content':
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/wav')
                    self.end_headers()
                    self.wfile.write(FAKE_WAV)
                elif self.path == '/v1/tasks/task_music_123/artifacts/cover/content':
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/jpeg')
                    self.end_headers()
                    self.wfile.write(fake_jpg)
                else:
                    self.send_response(404)
                    self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                env = dict(
                    os.environ,
                    TAKO_API_KEY='secret-music-key',
                    TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}',
                )
                out_json = root / 'song.json'
                m4a_path = root / 'song.m4a'
                wav_path = root / 'song.wav'
                cover_path = root / 'cover.jpg'
                run = subprocess.run(
                    [
                        str(SH_SCRIPT),
                        'music',
                        'Warm acoustic folk song about sunrise',
                        '--title',
                        'First Light',
                        '--bpm',
                        '108',
                        '--length',
                        '120',
                        '--format',
                        'both',
                        '--poll-interval',
                        '0.01',
                        '--max-wait',
                        '10',
                        '--out',
                        str(out_json),
                        '--save-audio',
                        str(m4a_path),
                        '--save-wav',
                        str(wav_path),
                        '--save-cover',
                        str(cover_path),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(m4a_path.read_bytes(), fake_m4a)
                self.assertEqual(wav_path.read_bytes(), FAKE_WAV)
                self.assertEqual(cover_path.read_bytes(), fake_jpg)
                saved_doc = json.loads(out_json.read_text(encoding='utf-8'))
                self.assertEqual(saved_doc['task_id'], 'task_music_123')
                self.assertEqual(saved_doc['status'], 'SUCCESS')
                self.assertIn('audio_wav', saved_doc['saved_artifacts'])

                method, path, body = calls[0]
                self.assertEqual((method, path), ('POST', '/v1/flow/music/generations'))
                self.assertEqual(body['model'], 'lyria-3.5')
                self.assertEqual(body['title'], 'First Light')
                self.assertEqual(body['bpm'], 108)
                self.assertEqual(body['length'], 120)
                self.assertEqual(body['format'], 'both')
                self.assertFalse(body['instrumental'])
                self.assertTrue(body['include_cover'])

                # Resume via music-status --task-json without submitting a new task
                resume_m4a = root / 'resume.m4a'
                r_resume = subprocess.run(
                    [
                        str(SH_SCRIPT),
                        'music-status',
                        '--task-json',
                        str(out_json),
                        '--save-audio',
                        str(resume_m4a),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r_resume.returncode, 0, r_resume.stderr)
                self.assertEqual(resume_m4a.read_bytes(), fake_m4a)
                self.assertEqual(sum(1 for c in calls if c[0] == 'POST'), 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_music_validation_rejects_bad_args_before_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / 'taken.m4a'
            existing.write_bytes(b'old')
            env = dict(os.environ, TAKO_API_KEY='secret-music-key', TAKO_BASE_URL='http://127.0.0.1:1')
            cases = [
                ['music'],
                ['music', 'ambient', '--instrumental', '--lyrics', 'hello'],
                ['music', 'ambient', '--bpm', '300'],
                ['music', 'ambient', '--length', '5'],
                ['music', 'ambient', '--format', 'm4a', '--save-wav', str(root / 'a.wav')],
                ['music', 'ambient', '--no-cover', '--save-cover', str(root / 'c.jpg')],
                ['music', 'ambient', '--save-audio', str(existing)],
            ]
            for argv in cases:
                res = subprocess.run(
                    ['python3', str(PY_SCRIPT)] + argv,
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(res.returncode, 0, f'expected failure for {argv}')
                self.assertNotIn('secret-music-key', res.stderr + res.stdout)
            self.assertEqual(existing.read_bytes(), b'old')

    def test_music_edit_modes_cover_extend_replace_and_split_stems(self):
        fake_m4a = b'\x00\x00\x00\x20ftypM4A \x00\x00\x00\x00M4A mp42isomFAKE-STEM-M4A'
        submissions = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                payload = json.loads(self.rfile.read(length).decode('utf-8'))
                submissions.append(payload)
                tid = f"music_{payload.get('mode', 'gen')}_{len(submissions)}"
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'task_id': tid, 'status': 'queued'}).encode('utf-8'))

            def do_GET(self):
                if self.path.startswith('/v1/flow/tasks/music_split_stems_'):
                    body = {
                        'task_id': self.path.rsplit('/', 1)[-1],
                        'status': 'completed',
                        'mode': 'split_stems',
                        'files': [
                            {'artifact_key': 'audio', 'mime_type': 'audio/mp4', 'stem_type': 'vocals'},
                            {'artifact_key': 'audio_1', 'mime_type': 'audio/mp4', 'stem_type': 'drums'},
                        ],
                    }
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps(body).encode('utf-8'))
                    return
                if self.path.startswith('/v1/flow/tasks/'):
                    body = {
                        'task_id': self.path.rsplit('/', 1)[-1],
                        'status': 'completed',
                        'clip_id': 'clip_edited_1',
                        'files': [{'artifact_key': 'audio', 'mime_type': 'audio/mp4'}],
                    }
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps(body).encode('utf-8'))
                    return
                if self.path.endswith('/content'):
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/mp4')
                    self.end_headers()
                    self.wfile.write(fake_m4a)
                    return
                self.send_response(404)
                self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ref = root / 'source.mp3'
                ref.write_bytes(FAKE_MP3)
                env = dict(os.environ)
                env['TAKO_API_KEY'] = 'secret-edit-key'
                env['TAKO_BASE_URL'] = f'http://127.0.0.1:{server.server_port}'

                # 1. Cover with local reference audio + strength + auto-remove-vocals
                r_cover = subprocess.run(
                    [
                        'python3', str(PY_SCRIPT), 'music', 'Jazz remix',
                        '--mode', 'cover', '--reference-audio', str(ref),
                        '--strength', '0.7', '--auto-remove-vocals',
                        '--poll-interval', '0.01', '--save-audio', str(root / 'cover.m4a'),
                    ],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_cover.returncode, 0, r_cover.stderr)
                self.assertEqual(submissions[0]['mode'], 'cover')
                self.assertEqual(submissions[0]['strength'], 0.7)
                self.assertTrue(submissions[0]['auto_remove_vocals'])
                self.assertEqual(submissions[0]['reference_audio']['mime_type'], 'audio/mpeg')

                # 2. Extend + Replace with --region
                r_ext = subprocess.run(
                    [
                        'python3', str(PY_SCRIPT), 'music', 'Bigger outro',
                        '--mode', 'extend', '--source-clip-id', 'clip_1',
                        '--extend-seconds', '30', '--extend-from', '90',
                        '--poll-interval', '0.01', '--save-audio', str(root / 'ext.m4a'),
                    ],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_ext.returncode, 0, r_ext.stderr)
                self.assertEqual(submissions[1]['extend_seconds'], 30)
                self.assertEqual(submissions[1]['extend_from_seconds'], 90.0)

                r_rep = subprocess.run(
                    [
                        'python3', str(PY_SCRIPT), 'music', 'Guitar solo',
                        '--mode', 'replace', '--source-clip-id', 'clip_1',
                        '--region', '12:24', '--region', '40.5:52',
                        '--poll-interval', '0.01', '--save-audio', str(root / 'rep.m4a'),
                    ],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_rep.returncode, 0, r_rep.stderr)
                self.assertEqual(
                    submissions[2]['regions'],
                    [{'start_s': 12.0, 'end_s': 24.0}, {'start_s': 40.5, 'end_s': 52.0}],
                )

                # 3. Split stems into directory
                stems_dir = root / 'stems'
                r_stems = subprocess.run(
                    [
                        'python3', str(PY_SCRIPT), 'music',
                        '--mode', 'split_stems', '--source-clip-id', 'clip_1',
                        '--poll-interval', '0.01', '--save-stems-dir', str(stems_dir),
                    ],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(r_stems.returncode, 0, r_stems.stderr)
                self.assertFalse(submissions[3]['include_cover'])
                self.assertEqual((stems_dir / 'stem-vocals.m4a').read_bytes(), fake_m4a)
                self.assertEqual((stems_dir / 'stem-drums.m4a').read_bytes(), fake_m4a)

                # 4. Validation failures before network
                for bad_argv in (
                    ['music', '--mode', 'cover', 'no ref'],
                    ['music', '--mode', 'replace', '--source-clip-id', 'c1', 'no regions'],
                    ['music', '--mode', 'replace', '--source-clip-id', 'c1', '--region', '20:10'],
                    ['music', '--mode', 'extend', '--source-clip-id', 'c1', '--extend-seconds', '2'],
                    ['music', '--mode', 'cover', '--source-clip-id', 'c1', '--strength', '1.5'],
                ):
                    r_bad = subprocess.run(
                        ['python3', str(PY_SCRIPT)] + bad_argv,
                        env=env, capture_output=True, text=True,
                    )
                    self.assertNotEqual(r_bad.returncode, 0, f'expected failure for {bad_argv}')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
