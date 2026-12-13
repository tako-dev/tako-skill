import argparse
import base64
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tako_image.py'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aip8AAAAASUVORK5CYII=')


class ImageHelperContract(unittest.TestCase):
    def test_routes_reference_images_and_saves_outputs(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append((self.path, dict(self.headers), body))
                self.send_response(200)
                self.end_headers()
                if ':generateContent' in self.path:
                    result = {'candidates':[{'content':{'parts':[{'inlineData':{'mimeType':'image/png','data':base64.b64encode(PNG).decode()}}]}}]}
                else:
                    result = {'data':[{'b64_json':base64.b64encode(PNG).decode()}]}
                self.wfile.write(json.dumps(result).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary); (root/'reference.png').write_bytes(PNG)
                env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}')
                for model in ('gpt-image-2', 'gemini-3.1-flash-image', 'grok-imagine-image-quality'):
                    output = root/(model+'.png')
                    run = subprocess.run(['python3',str(SCRIPT),'edit',str(root/'reference.png'),'keep the blue circle','--model',model,'--out',str(root/(model+'.json')),'--save-image',str(output)],env=env,capture_output=True,text=True)
                    self.assertEqual(run.returncode,0,run.stderr)
                    self.assertEqual(output.read_bytes(),PNG)
                    self.assertEqual(received[-1][1]['Authorization'],'Bearer test-user-key')
                    path, headers, body = received[-1]
                    if model.startswith('gemini-'):
                        self.assertEqual(path,f'/v1beta/models/{model}:generateContent')
                        request=json.loads(body)
                        self.assertEqual(base64.b64decode(request['contents'][0]['parts'][1]['inlineData']['data']),PNG)
                        self.assertEqual(request['generationConfig']['responseModalities'],['TEXT','IMAGE'])
                    elif model.startswith('grok-'):
                        request=json.loads(body)
                        self.assertEqual(request['response_format'],'b64_json')
                        self.assertEqual(base64.b64decode(request['images'][0]['image_url'].split(',',1)[1]),PNG)
                    else:
                        self.assertIn('multipart/form-data',headers['Content-Type'])
                        self.assertIn(PNG,body)
                        self.assertIn(b'name="response_format"',body)
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_http_error_exits_nonzero_without_saving_success(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                self.send_response(400);self.end_headers()
                self.wfile.write(b'{"error":{"message":"invalid image"}}')
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                out=Path(temporary)/'response.json'
                env=dict(os.environ,TAKO_API_KEY='test-user-key',TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}')
                run=subprocess.run(['python3',str(SCRIPT),'generate','draw','--out',str(out)],env=env,capture_output=True,text=True)
                self.assertNotEqual(run.returncode,0)
                self.assertIn('HTTP 400',run.stderr)
                self.assertFalse(out.exists())
                self.assertNotIn('test-user-key',run.stderr+run.stdout)
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_default_model_is_sunburst(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append(json.loads(body)['model'])
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'data':[{'b64_json':base64.b64encode(PNG).decode()}]}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary)/'default.png'
                env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}')
                run = subprocess.run(['python3',str(SCRIPT),'generate','draw','--save-image',str(output)],env=env,capture_output=True,text=True)
                self.assertEqual(run.returncode,0,run.stderr)
                self.assertEqual(received,['gpt-image-2.5-sunburst'])
                self.assertEqual(output.read_bytes(),PNG)
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_parallel_models_keep_partial_success_and_suffix_files(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                model = json.loads(body)['model']
                received.append(model)
                if model == 'nano-banana-2.1':
                    self.send_response(500)
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"upstream exploded"}}')
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'data':[{'b64_json':base64.b64encode(PNG).decode()}]}).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}')
                run = subprocess.run(
                    ['python3',str(SCRIPT),'generate','compare prompt',
                     '--models','gpt-image-2.5-sunburst,nano-banana-2.1',
                     '--save-image',str(root/'compare.png')],
                    env=env,capture_output=True,text=True)
                self.assertEqual(run.returncode,0,run.stderr)
                self.assertIn('[tako-image] 并行生成 2 个模型 × 1 张/模型 = 2 张付费图片: gpt-image-2.5-sunburst, nano-banana-2.1',run.stderr)
                summary = json.loads(run.stdout)
                self.assertEqual(summary['succeeded'],1)
                self.assertEqual(summary['failed'],1)
                by_model = {result['model']: result for result in summary['results']}
                self.assertTrue(by_model['gpt-image-2.5-sunburst']['ok'])
                self.assertFalse(by_model['nano-banana-2.1']['ok'])
                self.assertIn('500', by_model['nano-banana-2.1']['error'])
                self.assertEqual((root/'compare-gpt-image-2.5-sunburst.png').read_bytes(),PNG)
                self.assertFalse((root/'compare-nano-banana-2.1.png').exists())
                self.assertFalse((root/'compare.png').exists())
                # Exactly one paid request per model: failures are never retried.
                self.assertEqual(sorted(received),['gpt-image-2.5-sunburst','nano-banana-2.1'])
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_model_selection_guards(self):
        env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL='http://127.0.0.1:9')
        run = subprocess.run(['python3',str(SCRIPT),'generate','draw','--model','gpt-image-2','--models','a,b'],env=env,capture_output=True,text=True)
        self.assertEqual(run.returncode,2)
        self.assertIn('not both',run.stderr)
        run = subprocess.run(['python3',str(SCRIPT),'generate','draw','--models','a,b,c,d,e'],env=env,capture_output=True,text=True)
        self.assertEqual(run.returncode,2)
        self.assertIn('at most 4',run.stderr)

    def test_model_slug_and_model_resolution(self):
        spec=importlib.util.spec_from_file_location('tako_image',SCRIPT)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.assertEqual(module.model_slug('gpt-image-2.5-sunburst'),'gpt-image-2.5-sunburst')
        self.assertEqual(module.model_slug('google/nano banana'),'google-nano-banana')
        self.assertEqual(module.model_slug('  '),'model')
        self.assertEqual(module.resolve_models(argparse.Namespace(models='a,b,a', model=None)),['a','b'])
        self.assertEqual(module.resolve_models(argparse.Namespace(models=None, model='gpt-image-2')),['gpt-image-2'])
        self.assertEqual(module.resolve_models(argparse.Namespace(models=None, model=None)),['gpt-image-2.5-sunburst'])

    def test_image_download_does_not_send_tako_auth(self):
        spec=importlib.util.spec_from_file_location('tako_image',SCRIPT)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        auth=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_GET(self):
                auth.append(self.headers.get('Authorization'))
                self.send_response(200);self.end_headers();self.wfile.write(PNG)
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                output=Path(temporary)/'image.png'
                module.save_images([{'url':f'http://127.0.0.1:{server.server_port}/image'}],output,10)
                self.assertEqual(output.read_bytes(),PNG)
                self.assertEqual(auth,[None])
        finally:
            server.shutdown();server.server_close();thread.join()

    def test_google_flow_nano_banana_flags_forwarded(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append((self.path, dict(self.headers), body))
                self.send_response(200)
                self.end_headers()
                result = {'data': [{'b64_json': base64.b64encode(PNG).decode()}]}
                self.wfile.write(json.dumps(result).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}')
                out = root / 'banana.png'
                run = subprocess.run([
                    'python3', str(SCRIPT), 'generate', 'portrait in soft morning light',
                    '--model', 'nano-banana-2.1', '--aspect-ratio', '9:16',
                    '--upscale', '2k', '--thinking', 'high', '--n', '1',
                    '--save-image', str(out)
                ], env=env, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(out.read_bytes(), PNG)
                path, _, body = received[-1]
                self.assertEqual(path, '/v1/images/generations')
                payload = json.loads(body)
                self.assertEqual(payload['model'], 'nano-banana-2.1')
                self.assertEqual(payload['aspect_ratio'], '9:16')
                self.assertEqual(payload['upscale'], '2k')
                self.assertEqual(payload['thinking'], 'high')
                self.assertEqual(payload['response_format'], 'b64_json')
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_seedream_multi_ref_advanced_flags_and_mask(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append((self.path, dict(self.headers), body))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'data': [{'b64_json': base64.b64encode(PNG).decode()}]}).encode())

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / 'r1.png').write_bytes(PNG)
                (root / 'r2.png').write_bytes(PNG)
                (root / 'mask.png').write_bytes(PNG)
                env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL=f'http://127.0.0.1:{server.server_port}')

                # 1. Multi-reference edit with Seedream 5.5 + advanced params
                run1 = subprocess.run([
                    'python3', str(SCRIPT), 'edit',
                    'merge @image1 and @image2 with transparent bg',
                    '--image', str(root / 'r1.png'),
                    '--image', str(root / 'r2.png'),
                    '--model', 'doubao-seedream-5.5',
                    '--size', '2K',
                    '--background', 'transparent',
                    '--output-format', 'png',
                    '--no-watermark',
                    '--seed', '42108',
                    '--guidance-scale', '5.5',
                    '--extra-json', '{"sequential_image_generation":"disabled"}',
                    '--save-image', str(root / 'out1.png'),
                ], env=env, capture_output=True, text=True)
                self.assertEqual(run1.returncode, 0, run1.stderr)
                path1, hdr1, body1 = received[-1]
                self.assertEqual(path1, '/v1/images/edits')
                self.assertIn('multipart/form-data', hdr1['Content-Type'])
                self.assertEqual(body1.count(b'name="image[]"'), 2)
                self.assertIn(b'name="background"\r\n\r\ntransparent', body1)
                self.assertIn(b'name="output_format"\r\n\r\npng', body1)
                self.assertIn(b'name="watermark"\r\n\r\nfalse', body1)
                self.assertIn(b'name="seed"\r\n\r\n42108', body1)
                self.assertIn(b'name="guidance_scale"\r\n\r\n5.5', body1)
                self.assertIn(b'name="sequential_image_generation"\r\n\r\ndisabled', body1)

                # 2. Single-ref inpaint with --mask and --quality
                run2 = subprocess.run([
                    'python3', str(SCRIPT), 'edit', str(root / 'r1.png'),
                    'change color only',
                    '--mask', str(root / 'mask.png'),
                    '--model', 'gpt-image-2',
                    '--quality', 'high',
                    '--save-image', str(root / 'out2.png'),
                ], env=env, capture_output=True, text=True)
                self.assertEqual(run2.returncode, 0, run2.stderr)
                _, _, body2 = received[-1]
                self.assertIn(b'name="image";', body2)
                self.assertIn(b'name="mask";', body2)
                self.assertIn(b'name="quality"\r\n\r\nhigh', body2)

                # 3. Mask without reference image fails before request
                run3 = subprocess.run([
                    'python3', str(SCRIPT), 'generate', 'draw',
                    '--mask', str(root / 'mask.png'),
                ], env=env, capture_output=True, text=True)
                self.assertEqual(run3.returncode, 2)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_cached_catalog_max_count_and_reference_limits(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append(body)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'data': [{'b64_json': base64.b64encode(PNG).decode()}]}).encode())

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                base = f'http://127.0.0.1:{server.server_port}'
                spec = importlib.util.spec_from_file_location(
                    'tako_catalog',
                    Path(__file__).resolve().parents[1] / 'scripts/tako_catalog.py',
                )
                cat_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(cat_mod)
                env = dict(os.environ, TAKO_API_KEY='test-user-key', TAKO_BASE_URL=base, XDG_CACHE_HOME=temporary)
                os.environ['XDG_CACHE_HOME'] = temporary
                try:
                    cpath = cat_mod.cache_path_for(base)
                finally:
                    os.environ.pop('XDG_CACHE_HOME', None)

                # Server-true image media_spec shape: max_count (not max_outputs).
                cat_mod.write_cache_atomic(cpath, {
                    'source': '/api/catalog',
                    'fetched_at': 9999999999,
                    'models': [{
                        'id': 'doubao-seedream-5.5',
                        'capability': 'image',
                        'media_spec': {
                            'image': {
                                'modes': ['text_to_image', 'image_edit', 'multi_reference'],
                                'resolutions': ['1.5k', '2k', '4k'],
                                'max_count': 4,
                                'max_reference_images': 10,
                            },
                        },
                    }],
                })

                # --n within max_count is accepted
                run_ok = subprocess.run(
                    ['python3', str(SCRIPT), 'generate', 'four variations',
                     '--model', 'doubao-seedream-5.5', '--n', '4'],
                    env=env, capture_output=True, text=True)
                self.assertEqual(run_ok.returncode, 0, run_ok.stderr)

                # --n above max_count is rejected before any paid request
                run_bad = subprocess.run(
                    ['python3', str(SCRIPT), 'generate', 'too many',
                     '--model', 'doubao-seedream-5.5', '--n', '5'],
                    env=env, capture_output=True, text=True)
                self.assertNotEqual(run_bad.returncode, 0)
                self.assertIn('at most --n 4', run_bad.stderr)
                self.assertEqual(len(received), 1, 'rejected --n must not reach the server')

                # Retired max_outputs still clamps when the live max_count field is absent.
                cat_mod.write_cache_atomic(cpath, {
                    'source': '/api/catalog',
                    'fetched_at': 9999999999,
                    'models': [{
                        'id': 'legacy-image',
                        'capability': 'image',
                        'media_spec': {
                            'image': {
                                'modes': ['text_to_image'],
                                'max_outputs': 2,
                            },
                        },
                    }],
                })
                run_legacy = subprocess.run(
                    ['python3', str(SCRIPT), 'generate', 'legacy clamp',
                     '--model', 'legacy-image', '--n', '3'],
                    env=env, capture_output=True, text=True)
                self.assertNotEqual(run_legacy.returncode, 0)
                self.assertIn('at most --n 2', run_legacy.stderr)
                self.assertEqual(len(received), 1, 'legacy max_outputs must still block the request')
        finally:
            server.shutdown(); server.server_close(); thread.join()


if __name__ == '__main__':
    unittest.main()
