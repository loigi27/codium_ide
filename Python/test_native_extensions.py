import tempfile, unittest, zipfile
from pathlib import Path
from extension_store import ExtensionStore
from native_extensions import clamp_delay

PACKAGE = Path(__file__).parent / 'bundled_extensions' / 'save-typing-1.0.0.vsix'

class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = ExtensionStore(self.root / 'extensions')
    def test_exact_package_activation(self):
        self.assertEqual(self.store.install(PACKAGE)['adapter'], 'save-typing')
        entry = self.store.entries()[0]
        self.assertFalse(entry['enabled'])
        self.store.enable(entry, True)
        self.assertTrue(self.store.entries()[0]['enabled'])
        self.store.enable(entry, False)
        self.assertFalse(self.store.entries()[0]['enabled'])
    def test_tampered_package_rejected(self):
        modified = self.root / 'other.vsix'
        with zipfile.ZipFile(PACKAGE) as src, zipfile.ZipFile(modified, 'w') as dst:
            for name in src.namelist():
                dst.writestr(name, src.read(name) + (b'\n' if name.endswith('extension.js') else b''))
        self.assertIsNone(self.store.install(modified)['adapter'])
        with self.assertRaises(ValueError):
            self.store.enable(self.store.entries()[0], True)
    def test_remove_active(self):
        self.store.install(PACKAGE); entry = self.store.entries()[0]
        self.store.enable(entry, True); self.store.remove(entry)
        self.assertEqual(self.store.entries(), [])
    def test_delay(self):
        for value, expected in [(0,100), (1000,1000), (100000,60000), ('bad',1000)]:
            self.assertEqual(clamp_delay(value),expected)

if __name__ == '__main__': unittest.main()
