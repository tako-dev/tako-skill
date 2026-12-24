import types
import base64
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tako_video.py'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aip8AAAAASUVORK5CYII=')
MP4 = b'\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41' + b'\x00' * 32


def silent(cls):
    cls.log_message = lambda self, *args: None
    return cls


class VideoHelperContract(unittest.TestCase):
    def make_env(self, port):
        return dict(os.environ, TAKO_API_KEY='test-user-key',
                    TAKO_BASE_URL=f'http://127.0.0.1:{port}')

    def run_helper(self, argv, env):
        return subprocess.run(['python3', str(SCRIPT)] + argv, env=env,
                              capture_output=True, text=True)

    def test_generate_polls_and_saves_mp4(self):
        received = []
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append(('POST', self.path, json.loads(body)))
                assert self.path == '/v1/videos/generations'
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-42'}).encode())
            def do_GET(self):
                received.append(('GET', self.path, self.headers.get('Authorization')))
                if self.path == '/v1/videos/task-42':
                    self.send_response(200); self.end_headers()
                    self.wfile.write(json.dumps({'id': 'task-42', 'status': 'SUCCESS'}).encode())
                elif self.path == '/v1/videos/task-42/content':
                    self.send_response(200); self.end_headers()
                    self.wfile.write(MP4)
                else:
                    self.send_response(404); self.end_headers()
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                env = self.make_env(server.server_port)
                run = self.run_helper(['generate', 'a red apple spins slowly',
                                       '--duration', '5', '--resolution', '480p',
                                       '--aspect-ratio', '16:9',
                                       '--out', str(root/'task.json'),
                                       '--save-video', str(root/'clip.mp4')], env)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual((root/'clip.mp4').read_bytes(), MP4)
                self.assertIn('Submitted video task: task-42', run.stderr)
                request = received[0][2]
                self.assertEqual(request['model'], 'grok-imagine-video-1.5')
                self.assertEqual(request['duration'], 5)
                self.assertEqual(request['resolution'], '480p')
                self.assertEqual(request['aspect_ratio'], '16:9')
                self.assertNotIn('image', request)
                self.assertNotIn('last_frame', request)
                self.assertNotIn('reference_images', request)
                self.assertNotIn('mode', request)
                self.assertEqual(received[1][2], 'Bearer test-user-key')
                self.assertEqual(received[2][2], 'Bearer test-user-key')
                self.assertNotIn('test-user-key', run.stderr + run.stdout)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def recording_server(self):
        bodies = []
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                bodies.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-x'}).encode())
            def do_GET(self):
                self.send_response(200); self.end_headers()
                if self.path.endswith('/content'):
                    self.wfile.write(MP4)
                else:
                    self.wfile.write(json.dumps({'status': 'SUCCESS'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        self.addCleanup(self.stop_server, server, thread)
        return server, bodies

    def stop_server(self, server, thread):
        server.shutdown(); server.server_close(); thread.join()

    def test_generate_first_last_frame_interpolation(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'first.png').write_bytes(PNG)
            (root/'last.png').write_bytes(PNG)
            env = self.make_env(server.server_port)
            run = self.run_helper(['generate', 'smooth transition',
                                   '--image', str(root/'first.png'),
                                   '--last-frame', str(root/'last.png')], env)
            self.assertEqual(run.returncode, 0, run.stderr)
            request = bodies[0][1]
            self.assertEqual(bodies[0][0], '/v1/videos/generations')
            self.assertTrue(request['image'].startswith('data:image/png;base64,'))
            self.assertTrue(request['last_frame'].startswith('data:image/png;base64,'))
            self.assertEqual(base64.b64decode(request['last_frame'].split(',', 1)[1]), PNG)
            self.assertEqual(request['prompt'], 'smooth transition')

    def test_generate_frame_pair_allows_missing_prompt(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'first.png').write_bytes(PNG)
            (root/'last.png').write_bytes(PNG)
            env = self.make_env(server.server_port)
            run = self.run_helper(['generate',
                                   '--image', str(root/'first.png'),
                                   '--last-frame', str(root/'last.png')], env)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertNotIn('prompt', bodies[0][1])

    def test_generate_last_frame_url_and_multi_reference_images(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'a.png').write_bytes(PNG)
            (root/'b.png').write_bytes(PNG)
            env = self.make_env(server.server_port)
            run = self.run_helper(['generate', 'hero from @image0 meets @image1',
                                   '--last-frame', 'https://cdn.example/last.png',
                                   '--ref-image', str(root/'a.png'),
                                   '--ref-image', str(root/'b.png')], env)
            self.assertEqual(run.returncode, 0, run.stderr)
            request = bodies[0][1]
            self.assertEqual(request['last_frame'], 'https://cdn.example/last.png')
            self.assertNotIn('image', request)
            self.assertEqual(len(request['reference_images']), 2)
            self.assertEqual(len(request['reference_image_urls']), 2)
            for entry in request['reference_images']:
                self.assertTrue(entry['url'].startswith('data:image/png;base64,'))
            for value in request['reference_image_urls']:
                self.assertTrue(value.startswith('data:image/png;base64,'))
            self.assertEqual(request['reference_images'][0]['url'],
                             request['reference_image_urls'][0])

    def test_edit_video_posts_to_edits_endpoint(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'clip.mp4').write_bytes(MP4)
            env = self.make_env(server.server_port)
            run = self.run_helper(['generate', 'turn the sky into sunset',
                                   '--edit-video', str(root/'clip.mp4')], env)
            self.assertEqual(run.returncode, 0, run.stderr)
            path, request = bodies[0]
            self.assertEqual(path, '/v1/videos/edits')
            self.assertEqual(request['mode'], 'edit')
            self.assertTrue(request['video']['url'].startswith('data:video/mp4;base64,'))
            self.assertEqual(base64.b64decode(request['video']['url'].split(',', 1)[1]), MP4)
            self.assertEqual(request['prompt'], 'turn the sky into sunset')

    def test_extend_video_posts_to_extensions_endpoint(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as temporary:
            env = self.make_env(server.server_port)
            run = self.run_helper(['generate', 'the crowd keeps cheering',
                                   '--extend-video', 'https://cdn.example/source.mp4',
                                   '--duration', '7'], env)
            self.assertEqual(run.returncode, 0, run.stderr)
            path, request = bodies[0]
            self.assertEqual(path, '/v1/videos/extensions')
            self.assertEqual(request['mode'], 'extend')
            self.assertEqual(request['video'], {'url': 'https://cdn.example/source.mp4'})
            self.assertEqual(request['duration'], 7)

    def test_edit_and_extend_argument_validation(self):
        env = dict(os.environ, TAKO_API_KEY='test-user-key')
        run = self.run_helper(['generate', 'x', '--edit-video', 'a.mp4',
                               '--extend-video', 'b.mp4'], env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('mutually exclusive', run.stderr)
        run = self.run_helper(['generate', '--extend-video', 'a.mp4'], env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('prompt', run.stderr)
        run = self.run_helper(['generate', 'x', '--extend-video', 'a.mp4',
                               '--duration', '15'], env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('2 to 10', run.stderr)
        run = self.run_helper(['generate', 'x', '--edit-video', 'a.mp4',
                               '--image', 'f.png'], env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('--image', run.stderr)
        run = self.run_helper(['generate'], env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('prompt', run.stderr)

    def test_generate_encodes_reference_image(self):
        bodies = []
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                bodies.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'task_id': 'task-9'}).encode())
            def do_GET(self):
                self.send_response(200); self.end_headers()
                if self.path.endswith('/content'):
                    self.wfile.write(MP4)
                else:
                    self.wfile.write(json.dumps({'status': 'SUCCESS'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary); (root/'ref.png').write_bytes(PNG)
                env = self.make_env(server.server_port)
                run = self.run_helper(['generate', 'make it move',
                                       '--model', 'grok-imagine-video-1.5',
                                       '--resolution', '1080p',
                                       '--image', str(root/'ref.png'),
                                       '--save-video', str(root/'out.mp4')], env)
                self.assertEqual(run.returncode, 0, run.stderr)
                request = bodies[0]
                self.assertEqual(request['model'], 'grok-imagine-video-1.5')
                self.assertEqual(base64.b64decode(request['image'].split(',', 1)[1]), PNG)
                self.assertTrue(request['image'].startswith('data:image/png;base64,'))
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_generate_15_text_to_video_without_image(self):
        bodies = []
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                bodies.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-15'}).encode())
            def do_GET(self):
                self.send_response(200); self.end_headers()
                if self.path.endswith('/content'):
                    self.wfile.write(MP4)
                else:
                    self.wfile.write(json.dumps({'status': 'SUCCESS'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                env = self.make_env(server.server_port)
                run = self.run_helper(['generate', 'a red apple spins slowly',
                                       '--model', 'grok-imagine-video-1.5',
                                       '--duration', '1', '--resolution', '480p',
                                       '--save-video', str(Path(temporary)/'clip.mp4')], env)
                self.assertEqual(run.returncode, 0, run.stderr)
                request = bodies[0]
                self.assertEqual(request['model'], 'grok-imagine-video-1.5')
                self.assertNotIn('image', request)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_generate_maps_legacy_model_name_to_15(self):
        bodies = []
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                bodies.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-legacy'}).encode())
            def do_GET(self):
                self.send_response(200); self.end_headers()
                if self.path.endswith('/content'):
                    self.wfile.write(MP4)
                else:
                    self.wfile.write(json.dumps({'status': 'SUCCESS'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                env = self.make_env(server.server_port)
                run = self.run_helper(['generate', 'a red apple spins slowly',
                                       '--model', 'grok-imagine-video',
                                       '--save-video', str(Path(temporary)/'clip.mp4')], env)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(bodies[0]['model'], 'grok-imagine-video-1.5')
                self.assertIn('grok-imagine-video-1.5', run.stderr)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_failed_task_exits_nonzero_without_download(self):
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-bad'}).encode())
            def do_GET(self):
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-bad', 'status': 'FAILURE',
                                             'error': 'moderation'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                env = self.make_env(server.server_port)
                run = self.run_helper(['generate', 'spin', '--poll-interval', '0.01',
                                       '--max-wait', '30',
                                       '--save-video', str(Path(temporary)/'clip.mp4')], env)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn('task-bad', run.stderr)
                self.assertFalse((Path(temporary)/'clip.mp4').exists())
                self.assertNotIn('test-user-key', run.stderr + run.stdout)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_status_downloads_finished_video(self):
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers()
                if self.path.endswith('/content'):
                    self.wfile.write(MP4)
                else:
                    self.wfile.write(json.dumps({'id': 'task-42', 'status': 'done'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                env = self.make_env(server.server_port)
                run = self.run_helper(['status', 'task-42',
                                       '--save-video', str(Path(temporary)/'clip.mp4')], env)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual((Path(temporary)/'clip.mp4').read_bytes(), MP4)
                run = self.run_helper(['status', 'task-42',
                                       '--save-video', str(Path(temporary)/'clip.mp4')], env)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn('already exists', run.stderr)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_status_rejects_unfinished_download(self):
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'id': 'task-7', 'status': 'RUNNING'}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                env = self.make_env(server.server_port)
                run = self.run_helper(['status', 'task-7',
                                       '--save-video', str(Path(temporary)/'clip.mp4')], env)
                self.assertNotEqual(run.returncode, 0)
                self.assertFalse((Path(temporary)/'clip.mp4').exists())
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_http_error_exits_nonzero_without_saving_success(self):
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(400); self.end_headers()
                self.wfile.write(b'{"error":{"message":"invalid prompt"}}')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                env = self.make_env(server.server_port)
                run = self.run_helper(['generate', 'draw',
                                       '--out', str(Path(temporary)/'task.json')], env)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn('HTTP 400', run.stderr)
                self.assertFalse((Path(temporary)/'task.json').exists())
                self.assertNotIn('test-user-key', run.stderr + run.stdout)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_generate_arguments_validation(self):
        env = dict(os.environ, TAKO_API_KEY='test-user-key')
        run = self.run_helper(['generate', 'spin', '--duration', '0'], env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('--duration', run.stderr)
        run = self.run_helper(['status'], env)
        self.assertNotEqual(run.returncode, 0)

    def test_content_json_url_download_has_no_tako_auth(self):
        spec = importlib.util.spec_from_file_location('tako_video', SCRIPT)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        auth = []
        @silent
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                auth.append((self.path, self.headers.get('Authorization')))
                if self.path == '/v1/videos/task-1/content':
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    url = f'http://127.0.0.1:{self.server.server_port}/cdn/video.mp4'
                    self.wfile.write(json.dumps({'url': url}).encode())
                elif self.path == '/cdn/video.mp4':
                    self.send_response(200); self.end_headers()
                    self.wfile.write(MP4)
                else:
                    self.send_response(404); self.end_headers()
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            data = module.get_content(base, 'task-1', 'test-user-key', 10)
            self.assertEqual(data, MP4)
            self.assertEqual(auth[0][1], 'Bearer test-user-key')
            self.assertIsNone(auth[1][1])
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_save_video_rejects_non_mp4_and_overwrites(self):
        spec = importlib.util.spec_from_file_location('tako_video', SCRIPT)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(ValueError):
                module.save_video(b'not a video', root/'clip.mp4')
            saved = module.save_video(MP4, root/'clip')
            self.assertTrue(saved.endswith('.mp4'))
            with self.assertRaises(ValueError):
                module.save_video(MP4, root/'clip')

    def test_google_flow_omni_defaults_and_validation(self):
        server, bodies = self.recording_server()
        env = self.make_env(server.server_port)
        run = self.run_helper(['generate', 'sunlit cafe scene', '--model', 'omni-1.2-flash'], env)
        self.assertEqual(run.returncode, 0, run.stderr)
        request = bodies[0][1]
        self.assertEqual(request['model'], 'omni-1.2-flash')
        self.assertEqual(request['duration'], 8)
        self.assertEqual(request['resolution'], '720p')

        bad_dur = self.run_helper(['generate', 'too short', '--model', 'omni-1.2-flash', '--duration', '2'], env)
        self.assertNotEqual(bad_dur.returncode, 0)
        self.assertIn('between 3 and 15', bad_dur.stderr)

        bad_edit = self.run_helper(['generate', 'edit clip', '--model', 'omni-1.2-flash', '--edit-video', 'https://cdn.example/a.mp4'], env)
        self.assertNotEqual(bad_edit.returncode, 0)
        self.assertIn('does not support --edit-video', bad_edit.stderr)

        bad_last = self.run_helper(['generate', 'tail only', '--model', 'omni-1.2-flash', '--last-frame', 'https://cdn.example/last.png'], env)
        self.assertNotEqual(bad_last.returncode, 0)
        self.assertIn('requires --image', bad_last.stderr)

    def test_seedance_and_happywan_defaults_and_validation(self):
        server, bodies = self.recording_server()
        env = self.make_env(server.server_port)

        r_sd = self.run_helper(['generate', 'ocean waves', '--model', 'doubao-seedance-2.0-mini', '--duration', '4'], env)
        self.assertEqual(r_sd.returncode, 0, r_sd.stderr)
        self.assertEqual(bodies[0][1]['resolution'], '720p')
        self.assertEqual(bodies[0][1]['duration'], 4)

        bad_sd = self.run_helper(['generate', 'too short', '--model', 'doubao-seedance-2.0', '--duration', '2'], env)
        self.assertNotEqual(bad_sd.returncode, 0)
        self.assertIn('between 4 and 15', bad_sd.stderr)

        r_hw = self.run_helper(['generate', 'auto length', '--model', 'happywan', '--duration', '-1'], env)
        self.assertEqual(r_hw.returncode, 0, r_hw.stderr)
        self.assertEqual(bodies[1][1]['duration'], -1)
        self.assertEqual(bodies[1][1]['resolution'], '720p')

        bad_hw_extend = self.run_helper(['generate', 'extend clip', '--model', 'happywan-prime', '--extend-video', 'https://cdn.example/a.mp4'], env)
        self.assertNotEqual(bad_hw_extend.returncode, 0)
        self.assertIn('does not support --extend-video', bad_hw_extend.stderr)

    def test_future_video_model_watermark_and_extra_json_passthrough(self):
        server, bodies = self.recording_server()
        env = self.make_env(server.server_port)

        r_future = self.run_helper([
            'generate', 'aerial shot',
            '--model', 'future-video-next-gen',
            '--duration', '25',
            '--resolution', '1080p',
            '--no-watermark',
            '--extra-json', '{"camera_fixed":true}',
        ], env)
        self.assertEqual(r_future.returncode, 0, r_future.stderr)
        _, body = bodies[-1]
        self.assertEqual(body['model'], 'future-video-next-gen')
        self.assertEqual(body['duration'], 25)
        self.assertEqual(body['resolution'], '1080p')
        self.assertIs(body['watermark'], False)
        self.assertIs(body['camera_fixed'], True)

        r_sd25 = self.run_helper([
            'generate', 'long orbit shot',
            '--model', 'doubao-seedance-2.5',
            '--duration', '25',
        ], env)
        self.assertEqual(r_sd25.returncode, 0, r_sd25.stderr)
        self.assertEqual(bodies[-1][1]['duration'], 25)

    def test_cached_catalog_media_spec_drives_defaults_and_validation(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as tmp:
            base = f'http://127.0.0.1:{server.server_port}'
            spec = importlib.util.spec_from_file_location(
                'tako_catalog',
                Path(__file__).resolve().parents[1] / 'scripts/tako_catalog.py',
            )
            cat_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cat_mod)
            env = dict(self.make_env(server.server_port), XDG_CACHE_HOME=tmp)
            os.environ['XDG_CACHE_HOME'] = tmp
            try:
                cpath = cat_mod.cache_path_for(base)
            finally:
                os.environ.pop('XDG_CACHE_HOME', None)

            cat_mod.write_cache_atomic(cpath, {
                'source': '/api/catalog',
                'fetched_at': 9999999999,
                'client_presets': {'mcp': {'video': {'default_model': 'cinema-x1'}}},
                'models': [{
                    'id': 'cinema-x1',
                    'capability': 'video',
                    'media_spec': {
                        'video': {
                            'modes': ['text_to_video', 'image_to_video', 'first_last_frame', 'reference_to_video'],
                            'requires_first_frame_for_last': True,
                            'max_reference_images': 2,
                            'default_duration': 12,
                            'default_resolution': '1080p',
                            'resolutions': ['720p', '1080p', '4k'],
                            'aspect_ratios': ['16:9', '21:9'],
                            'duration_mode': 'discrete',
                            'durations': [6, 12, 24],
                            'min_duration': 6,
                            'max_duration': 24,
                        },
                    },
                }],
            })

            # Uses preset default_model + media_spec default_duration/default_resolution with 0 extra HTTP requests
            r_ok = self.run_helper(['generate', 'widescreen cinema', '--aspect-ratio', '21:9'], env)
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
            self.assertEqual(bodies[-1][1]['model'], 'cinema-x1')
            self.assertEqual(bodies[-1][1]['duration'], 12)
            self.assertEqual(bodies[-1][1]['resolution'], '1080p')
            self.assertEqual(bodies[-1][1]['aspect_ratio'], '21:9')

            # Enforces discrete durations, requires_first_frame_for_last, and max_reference_images from media_spec
            r_bad_dur = self.run_helper(['generate', 'bad dur', '--duration', '7'], env)
            self.assertNotEqual(r_bad_dur.returncode, 0)
            self.assertIn('[6, 12, 24]', r_bad_dur.stderr)

            r_bad_last = self.run_helper(['generate', 'bad last', '--last-frame', 'https://cdn.example/l.png'], env)
            self.assertNotEqual(r_bad_last.returncode, 0)
            self.assertIn('requires --image when --last-frame is provided', r_bad_last.stderr)

            r_bad_edit = self.run_helper(['generate', 'no edit', '--edit-video', 'https://cdn.example/v.mp4'], env)
            self.assertNotEqual(r_bad_edit.returncode, 0)
            self.assertIn('does not support --edit-video', r_bad_edit.stderr)

            # reference_to_video mode accepts --ref-image up to max_reference_images
            r_refs = self.run_helper(['generate', 'hero from @image0 meets @image1',
                                      '--ref-image', 'https://cdn.example/a.png',
                                      '--ref-image', 'https://cdn.example/b.png'], env)
            self.assertEqual(r_refs.returncode, 0, r_refs.stderr)
            self.assertEqual(len(bodies[-1][1]['reference_images']), 2)

            # max_reference_images=2 rejects a third reference image
            r_too_many = self.run_helper(['generate', 'crowded scene',
                                          '--ref-image', 'https://cdn.example/a.png',
                                          '--ref-image', 'https://cdn.example/b.png',
                                          '--ref-image', 'https://cdn.example/c.png'], env)
            self.assertNotEqual(r_too_many.returncode, 0)
            self.assertIn('at most 2', r_too_many.stderr)

    def test_cached_catalog_range_duration_and_auto_validation(self):
        server, bodies = self.recording_server()
        with tempfile.TemporaryDirectory() as tmp:
            base = f'http://127.0.0.1:{server.server_port}'
            spec = importlib.util.spec_from_file_location(
                'tako_catalog',
                Path(__file__).resolve().parents[1] / 'scripts/tako_catalog.py',
            )
            cat_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cat_mod)
            env = dict(self.make_env(server.server_port), XDG_CACHE_HOME=tmp)
            os.environ['XDG_CACHE_HOME'] = tmp
            try:
                cpath = cat_mod.cache_path_for(base)
            finally:
                os.environ.pop('XDG_CACHE_HOME', None)

            # Server-true flat shape for happywan: durations array omitted, range via
            # top-level min_duration/max_duration + supports_auto_duration.
            cat_mod.write_cache_atomic(cpath, {
                'source': '/api/catalog',
                'fetched_at': 9999999999,
                'models': [{
                    'id': 'happywan',
                    'capability': 'video',
                    'media_spec': {
                        'video': {
                            'modes': ['text_to_video', 'image_to_video', 'first_last_frame', 'reference_to_video'],
                            'resolutions': ['480p', '720p', '1080p'],
                            'default_resolution': '720p',
                            'duration_mode': 'range',
                            'min_duration': 2,
                            'max_duration': 45,
                            'default_duration': 5,
                            'supports_auto_duration': True,
                            'max_reference_images': 50,
                        },
                    },
                }],
            })

            # Range validation: 1s is below min_duration 2 and must be rejected (was silently passed before)
            r_bad = self.run_helper(['generate', 'too short', '--model', 'happywan', '--duration', '1'], env)
            self.assertNotEqual(r_bad.returncode, 0)
            self.assertIn('between 2 and 45', r_bad.stderr)

            # In-range explicit duration is accepted
            r_ok = self.run_helper(['generate', 'waves', '--model', 'happywan', '--duration', '30'], env)
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
            self.assertEqual(bodies[-1][1]['duration'], 30)

            # supports_auto_duration accepts -1
            r_auto = self.run_helper(['generate', 'auto length', '--model', 'happywan', '--duration', '-1'], env)
            self.assertEqual(r_auto.returncode, 0, r_auto.stderr)
            self.assertEqual(bodies[-1][1]['duration'], -1)

            # Live grok spec is a range (no durations array) plus reference_to_video.
            # A flat durations list must not hide min/max, and --ref-image must be accepted.
            cat_mod.write_cache_atomic(cpath, {
                'source': '/api/catalog',
                'fetched_at': 9999999999,
                'models': [{
                    'id': 'grok-imagine-video-1.5',
                    'capability': 'video',
                    'media_spec': {
                        'video': {
                            'modes': [
                                'text_to_video', 'image_to_video', 'first_last_frame',
                                'reference_to_video', 'video_edit', 'video_extend',
                            ],
                            'resolutions': ['480p', '720p', '1080p'],
                            'default_resolution': '480p',
                            'duration_mode': 'range',
                            'min_duration': 1,
                            'max_duration': 15,
                            'default_duration': 5,
                            'max_reference_images': 14,
                            # Stale discrete list must not swallow the live range bounds.
                            'durations': [5, 10],
                        },
                    },
                }],
            })
            r_ref = self.run_helper([
                'generate', 'hero from @image0',
                '--model', 'grok-imagine-video-1.5',
                '--ref-image', 'https://cdn.example/hero.png',
                '--duration', '8',
            ], env)
            self.assertEqual(r_ref.returncode, 0, r_ref.stderr)
            self.assertEqual(bodies[-1][1]['duration'], 8)
            self.assertEqual(len(bodies[-1][1]['reference_images']), 1)

            r_over = self.run_helper([
                'generate', 'too long',
                '--model', 'grok-imagine-video-1.5',
                '--duration', '16',
            ], env)
            self.assertNotEqual(r_over.returncode, 0)
            self.assertIn('between 1 and 15', r_over.stderr)

            # Retired nested duration object still validates.
            cat_mod.write_cache_atomic(cpath, {
                'source': '/api/catalog',
                'fetched_at': 9999999999,
                'models': [{
                    'id': 'legacy-video',
                    'capability': 'video',
                    'media_spec': {
                        'video': {
                            'modes': ['text_to_video', 'multi_reference'],
                            'durations': {'values': [4, 8], 'min': 4, 'max': 8},
                            'max_reference_images': 3,
                        },
                    },
                }],
            })
            r_legacy_ok = self.run_helper([
                'generate', 'old shape',
                '--model', 'legacy-video',
                '--duration', '4',
                '--ref-image', 'https://cdn.example/old.png',
            ], env)
            self.assertEqual(r_legacy_ok.returncode, 0, r_legacy_ok.stderr)
            r_legacy_bad = self.run_helper([
                'generate', 'old shape bad',
                '--model', 'legacy-video',
                '--duration', '5',
            ], env)
            self.assertNotEqual(r_legacy_bad.returncode, 0)
            self.assertIn('[4, 8]', r_legacy_bad.stderr)


class TestFrontierVideoModels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('tako_video_mod', SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.mod = mod

    def run_cli(self, args):
        env = dict(os.environ)
        env['TAKO_API_KEY'] = 'sk-test'
        env['TAKO_BASE_URL'] = 'http://127.0.0.1:9'
        env['TAKO_VIDEO_CATALOG_CACHE'] = '/tmp/nonexistent-tako-catalog-cache.json'
        return subprocess.run(
            [sys.executable, str(SCRIPT)] + args,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_default_resolutions_for_fal_video_models(self):
        ns = types.SimpleNamespace(model='kling-4.5-preview', duration=None, resolution=None)
        model, dur, res = self.mod.resolved_model_options(ns, base='http://127.0.0.1:9')
        self.assertEqual((model, dur, res), ('kling-4.5-preview', 5, '1080p'))

        for slug in ('muse-video-2', 'pixverse-v7', 'doubao-seedance-2.6', 'doubao-seedance-2.6-flash'):
            ns2 = types.SimpleNamespace(model=slug, duration=None, resolution=None)
            m2, d2, r2 = self.mod.resolved_model_options(ns2, base='http://127.0.0.1:9')
            self.assertEqual((m2, d2, r2), (slug, 5, '720p'))

    def test_fallback_rejects_edit_and_extend_for_kling45_and_pixverse_v7(self):
        for slug in ('kling-4.5-preview', 'pixverse-v7'):
            for flag in ('--edit-video', '--extend-video'):
                r = self.run_cli([
                    'generate', 'change lighting',
                    '--model', slug,
                    flag, 'video_123',
                ])
                self.assertNotEqual(r.returncode, 0, f'{slug} {flag} should fail')
                self.assertIn('does not support', r.stderr)

    def test_fallback_duration_bounds_and_seedance_26_auto_hint(self):
        r_sd = self.run_cli([
            'generate', 'test',
            '--model', 'doubao-seedance-2.6',
            '--duration', '31',
        ])
        self.assertNotEqual(r_sd.returncode, 0)
        self.assertIn('-1 or between 4 and 30', r_sd.stderr)

        r_kling = self.run_cli([
            'generate', 'test',
            '--model', 'kling-4.5-preview',
            '--duration', '46',
        ])
        self.assertNotEqual(r_kling.returncode, 0)
        self.assertIn('between 3 and 45', r_kling.stderr)

        r_pix = self.run_cli([
            'generate', 'test',
            '--model', 'pixverse-v7',
            '--duration', '61',
        ])
        self.assertNotEqual(r_pix.returncode, 0)
        self.assertIn('between 3 and 60', r_pix.stderr)

        r_muse = self.run_cli([
            'generate', 'test',
            '--model', 'muse-video-2',
            '--duration', '31',
        ])
        self.assertNotEqual(r_muse.returncode, 0)
        self.assertIn('between 4 and 30', r_muse.stderr)


if __name__ == '__main__':
    unittest.main()
