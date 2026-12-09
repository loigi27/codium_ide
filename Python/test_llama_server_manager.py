import tempfile
import unittest
from pathlib import Path
from llama_server_manager import launch_spec, health_status, DEFAULT_MODEL, HEALTH_URL

class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'engine').mkdir()
        (self.root / 'models').mkdir()
        self.exe = self.root / 'engine' / 'llama-server.exe'
        self.exe.touch()

    def test_existing_model_and_arguments(self):
        model = self.root / 'models' / DEFAULT_MODEL
        model.touch()
        exe, args = launch_spec(self.root)
        self.assertEqual(exe, self.exe)
        self.assertEqual(args, ['-m', str(model), '--host', '127.0.0.1', '--port', '8080', '--alias', 'myide-coder', '-c', '4096', '-ngl', '0', '-t', '4'])
        self.assertEqual(HEALTH_URL, 'http://127.0.0.1:8080/health')

    def test_missing_exe(self):
        self.exe.unlink()
        with self.assertRaises(FileNotFoundError): launch_spec(self.root)

    def test_no_model(self):
        with self.assertRaises(FileNotFoundError): launch_spec(self.root)

    def test_unique_model_fallback(self):
        p = self.root / 'models' / 'other model.gguf'
        p.touch()
        self.assertEqual(launch_spec(self.root)[1][1], str(p))

    def test_multiple_models_not_arbitrarily_selected(self):
        for name in ('a.gguf','b.gguf'): (self.root/'models'/name).touch()
        with self.assertRaises(FileNotFoundError): launch_spec(self.root)

    def test_default_preferred(self):
        for name in ('a.gguf',DEFAULT_MODEL): (self.root/'models'/name).touch()
        self.assertTrue(launch_spec(self.root)[1][1].endswith(DEFAULT_MODEL))

    def test_healthy(self):
        self.assertEqual(health_status(200,b'{"status":"ok"}'),'ready')

    def test_loading(self):
        self.assertEqual(health_status(503,b'{"error":{"code":503,"message":"Loading model","type":"unavailable_error"}}'),'loading')
        self.assertEqual(health_status(503,b'{"status":"loading model"}'),'loading')

    def test_invalid_responses(self):
        for status, body in [(200,b'<html>'),(200,b'[]'),(200,b'{"status":"loading"}'),(503,b'{"status":"ok"}'),(404,b'{"status":"ok"}'),(302,b'{"status":"ok"}'),(None,b'')]:
            with self.subTest(status=status,body=body): self.assertEqual(health_status(status,body),'invalid')

if __name__ == '__main__': unittest.main()
