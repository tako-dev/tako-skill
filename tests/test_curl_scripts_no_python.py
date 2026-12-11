import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


def build_minimal_bin_dir(tmp_dir: Path) -> Path:
    """Create a restricted PATH containing only POSIX tools + curl (no python/node/jq)."""
    bin_dir = tmp_dir / 'bin'
    bin_dir.mkdir(parents=True, exist_ok=True)
    needed = ('bash', 'sh', 'curl', 'awk', 'cat', 'mktemp', 'rm', 'dirname', 'tr', 'sed', 'env')
    for tool in needed:
        src = shutil.which(tool)
        if src:
            dst = bin_dir / tool
            if not dst.exists():
                os.symlink(src, dst)
    # Also ensure /bin/bash exists cleanly; note our scripts use `#!/usr/bin/env bash`
    assert not (bin_dir / 'python3').exists()
    assert not (bin_dir / 'python').exists()
    assert not (bin_dir / 'node').exists()
    assert not (bin_dir / 'jq').exists()
    return bin_dir


class PureCurlScriptsNoPythonTest(unittest.TestCase):
    def test_core_scripts_execute_without_python_or_node(self):
        requests_seen = []

        class MockHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                requests_seen.append(('GET', parsed.path, qs, self.headers.get('Authorization', '')))

                if parsed.path == '/api/catalog':
                    fmt = qs.get('format', ['json'])[0]
                    if qs.get('model') == ['missing-model']:
                        self.send_response(404)
                        self.end_headers()
                        self.wfile.write(b'model "missing-model" not found in Tako public catalog\n')
                        return
                    if fmt == 'text':
                        self.send_response(200)
                        self.send_header('Content-Type', 'text/plain; charset=utf-8')
                        self.end_headers()
                        if qs.get('model') == ['doubao-seedream-5.5']:
                            self.wfile.write(b'# Tako Model: doubao-seedream-5.5\nPlaza: https://tako.shiroha.tech/pricing/doubao-seedream-5.5\n')
                        elif qs.get('capability') == ['image']:
                            self.wfile.write(b'# Image Models\n- doubao-seedream-5.5 | \xc2\xa50.143/\xe5\xbc\xa0\n')
                        else:
                            self.wfile.write(b'# Tako Catalog Overview\n- Model Plaza: https://tako.shiroha.tech/pricing\n')
                        return
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(json.dumps({'success': True, 'models': [{'id': 'doubao-seedream-5.5'}]}).encode())
                    return

                if parsed.path == '/v1/models':
                    if self.headers.get('Authorization') != 'Bearer key-test-123':
                        self.send_response(401)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'object': 'list', 'data': [{'id': 'doubao-seedream-5.5'}]}).encode())
                    return

                if parsed.path == '/api/usage/token/':
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'code': True, 'data': {'total_available': 12345}}).encode())
                    return

                if parsed.path == '/v1/dashboard/billing/subscription':
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'hard_limit_usd': 50.0}).encode())
                    return

                if parsed.path == '/v1/dashboard/billing/usage':
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps({'total_usage': 123.45}).encode())
                    return

                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                length = int(self.headers.get('Content-Length') or '0')
                raw_body = self.rfile.read(length).decode('utf-8')
                payload = json.loads(raw_body)
                requests_seen.append(('POST', self.path, payload, self.headers.get('Authorization', '')))
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'ok': True, 'echo': payload}).encode())

        server = ThreadingHTTPServer(('127.0.0.1', 0), MockHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                bin_dir = build_minimal_bin_dir(Path(tmp))
                env = {
                    'PATH': str(bin_dir),
                    'HOME': tmp,
                    'TMPDIR': tmp,
                    'TAKO_BASE_URL': f'http://127.0.0.1:{server.server_port}',
                    'TAKO_API_KEY': 'key-test-123',
                }

                # Test both env-resolved bash and macOS /bin/bash (3.2 compat when present)
                shells = ['/bin/bash'] if Path('/bin/bash').exists() else ['bash']

                for sh in shells:
                    # 1. tako-catalog.sh summary
                    r_sum = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-catalog.sh'), 'summary'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_sum.returncode, 0, f'{sh} summary failed: {r_sum.stderr}')
                    self.assertIn('Model Plaza', r_sum.stdout)

                    # 2. tako-catalog.sh list --capability image --search seedream --limit 3
                    r_list = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-catalog.sh'), 'list', '--capability', 'image', '--search', 'seedream', '--limit', '3'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_list.returncode, 0, f'{sh} list failed: {r_list.stderr}')
                    self.assertIn('doubao-seedream-5.5', r_list.stdout)

                    # 3. tako-catalog.sh info & --mine & plaza
                    r_info = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-catalog.sh'), 'info', 'doubao-seedream-5.5'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_info.returncode, 0, r_info.stderr)
                    self.assertIn('/pricing/doubao-seedream-5.5', r_info.stdout)

                    r_mine = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-catalog.sh'), 'list', '--mine'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_mine.returncode, 0, r_mine.stderr)
                    self.assertEqual(json.loads(r_mine.stdout)['data'][0]['id'], 'doubao-seedream-5.5')

                    r_plaza = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-catalog.sh'), 'plaza', 'doubao-seedream-5.5'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_plaza.returncode, 0, r_plaza.stderr)
                    self.assertIn('/pricing?q=doubao-seedream-5.5', r_plaza.stdout)
                    self.assertIn('/pricing/doubao-seedream-5.5', r_plaza.stdout)
                    self.assertIn('/pricing/pareto', r_plaza.stdout)

                    # 4. tako-search.sh with quotes, backslash, ampersand, newlines, Chinese
                    tricky_query = 'Tokyo "capital" \\ & 100%\t东京\nsecond line'
                    r_search = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-search.sh'), tricky_query, '--provider', 'groq', '--count', '7'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_search.returncode, 0, f'{sh} search failed: {r_search.stderr}')
                    echoed = json.loads(r_search.stdout)['echo']
                    self.assertEqual(echoed['query'], tricky_query)
                    self.assertEqual(echoed['count'], 7)
                    self.assertEqual(echoed['provider'], 'groq')

                    # 5. tako-systemone.sh with tricky state & question
                    r_sys = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-systemone.sh'), 'User said: "help \\ urgent"\nline2', 'Is "this" urgent?', '--model', 'clef'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_sys.returncode, 0, f'{sh} systemone failed: {r_sys.stderr}')
                    sys_echo = json.loads(r_sys.stdout)['echo']
                    self.assertEqual(sys_echo['model'], 'clef')
                    self.assertEqual(sys_echo['state'], 'User said: "help \\ urgent"\nline2')
                    self.assertEqual(sys_echo['questions']['greeting']['instructions'], 'Is "this" urgent?')

                    # 6. tako-usage.sh token & billing
                    r_tok = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-usage.sh'), 'token'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_tok.returncode, 0, r_tok.stderr)
                    self.assertEqual(json.loads(r_tok.stdout)['data']['total_available'], 12345)

                    r_bill = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-usage.sh'), 'billing'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_bill.returncode, 0, r_bill.stderr)
                    bill_json = json.loads(r_bill.stdout)
                    self.assertEqual(bill_json['subscription']['hard_limit_usd'], 50.0)
                    self.assertEqual(bill_json['usage']['total_usage'], 123.45)

                    # 7. Optional python helper cleanly reports helpful curl fallback when python3 is absent
                    r_img = subprocess.run(
                        [sh, str(SCRIPTS / 'tako-image.sh'), '--help'],
                        env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(r_img.returncode, 127)
                    self.assertIn('pure HTTP curl', r_img.stderr)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
