import json, tempfile, unittest, zipfile
from pathlib import Path
from extension_store import ExtensionStore, snippet_text

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name); self.store=ExtensionStore(self.base/'myide')
        self.vscode=self.base/'vscode'; self.vscode.mkdir(); (self.vscode/'keep').write_text('unchanged')
    def package(self,version='1.0.0',name='demo',snippet=True):
        path=self.base/(version+'.vsix')
        m={'publisher':'test','name':name,'version':version,'main':'./run.js','contributes':{'snippets':[{'language':'python','path':'./snippets.json'}]} if snippet else {}}
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('extension/package.json',json.dumps(m)); z.writestr('extension/run.js','throw new Error("must not run")'); z.writestr('../outside','no extraction'); z.writestr('extension/snippets.json','''{"Print": {"prefix":"p", "body": ["print(${1:hello})", "$0"],}, // comment\n}''')
        return path
    def test_isolated_install_and_snippet(self):
        p=self.package(); self.store.install(p); x=self.store.entries()[0]
        self.assertFalse(x['enabled']); self.assertTrue(x['runtime']); self.assertEqual(self.store.snippets('a.py'),[])
        self.store.enable(x,True); self.assertEqual(self.store.snippets('a.py')[0][1],'print(hello)\n'); self.assertEqual(self.store.snippets('a.js'),[])
        self.assertFalse((self.base/'outside').exists()); self.assertEqual((self.vscode/'keep').read_text(),'unchanged')
        self.store.remove(self.store.entries()[0]); self.assertEqual(self.store.entries(),[])
    def test_version_selection(self):
        self.store.install(self.package()); self.store.enable(self.store.entries()[0],True)
        self.store.install(self.package('2.0.0')); self.store.enable(self.store.entries()[1],True)
        self.assertEqual([x['version'] for x in self.store.entries() if x['enabled']],['2.0.0'])
    def test_duplicate_and_identity(self):
        p=self.package(); self.store.install(p)
        with self.assertRaises(FileExistsError): self.store.install(p)
        with self.assertRaises(ValueError): self.store.install(p,'other.name')
    def test_unsupported(self):
        self.store.install(self.package(snippet=False)); x=self.store.entries()[0]
        with self.assertRaises(ValueError): self.store.enable(x,True)
    def test_snippet(self):
        self.assertEqual(snippet_text('${1:x} $1 $0'),('x x ',4))
        self.assertIsNone(snippet_text('${TM_FILENAME}'))
    def test_bad_manifest(self):
        with self.assertRaises(ValueError): self.store.install(self.package(name='../demo'))

if __name__=='__main__':unittest.main()
