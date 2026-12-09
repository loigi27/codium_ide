"""Local, inert VSIX packages and declarative snippets. No extension JS runs."""
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse, urljoin, quote
import requests
from native_extensions import native_adapter

LIMIT = 150 * 1024 * 1024
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}\Z')
VERSION = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9.+-]{0,99}\Z')
LANGS = {'.py':'python','.pyw':'python','.js':'javascript','.mjs':'javascript','.jsx':'javascriptreact','.ts':'typescript','.tsx':'typescriptreact','.html':'html','.css':'css','.scss':'scss','.json':'json','.jsonc':'jsonc','.md':'markdown','.cs':'csharp','.c':'c','.cpp':'cpp','.h':'cpp','.hpp':'cpp','.java':'java','.php':'php','.rs':'rust','.go':'go','.sh':'shellscript','.ps1':'powershell','.xml':'xml','.svg':'xml','.yaml':'yaml','.yml':'yaml','.sql':'sql','.rb':'ruby','.lua':'lua','.toml':'toml'}


def jsonc(text):
    # Strip comments and trailing commas only outside quoted strings.
    rx = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/')
    text = rx.sub(lambda m: m.group() if m.group().startswith('"') else ' ', text)
    text = re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])', lambda m: m.group() if m.group().startswith('"') else '', text)
    return json.loads(text)


def member_json(z, name, cap=2_000_000):
    info = z.getinfo(name)
    if info.file_size > cap:
        raise ValueError('JSON muito grande.')
    with z.open(info) as f:
        raw = f.read(cap + 1)
    if len(raw) > cap:
        raise ValueError('JSON muito grande.')
    return jsonc(raw.decode('utf-8-sig'))


def identity(manifest):
    p, n, v = (manifest.get(k) for k in ('publisher','name','version'))
    if not all(isinstance(s,str) for s in (p,n,v)) or not ID.fullmatch(p) or not ID.fullmatch(n) or not VERSION.fullmatch(v):
        raise ValueError('Manifesto VSIX sem identidade válida.')
    return f'{p}.{n}'.lower(), v


def inspect_package(path):
    with zipfile.ZipFile(path) as z:
        if len(z.infolist()) > 60000 or sum(i.file_size for i in z.infolist()) > 1024*1024*1024:
            raise ValueError('Pacote excede os limites de segurança.')
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError('Entradas duplicadas no pacote.')
        manifest = member_json(z, 'extension/package.json')
        ident, version = identity(manifest)
        contributions = manifest.get('contributes') or {}
        return {'id':ident,'version':version,'adapter':native_adapter(path, ident, version),'name':str(manifest.get('displayName') or ident), 'license':str(manifest.get('license') or 'Não declarada'), 'snippets':bool(contributions.get('snippets')), 'languages':bool(contributions.get('languages')),  'runtime':bool(manifest.get('main') or manifest.get('browser')), 'contributions':sorted(contributions), 'dependencies':manifest.get('extensionDependencies',[])}


def snippet_text(body):
    """Expand simple defaults and tab stops; reject advanced VS Code syntax."""
    if isinstance(body,list) and all(isinstance(s,str) for s in body): body='\n'.join(body)
    if not isinstance(body,str) or len(body)>30000: return None
    pattern = re.compile(r'\\([\\$}])|\$\{(\d+):([^{}$]*)\}|\$\{(\d+)\}|\$(\d+)')
    out=[]; pos=0; cursor=None; size=0; values={}
    for m in pattern.finditer(body):
        literal=body[pos:m.start()]
        if '$' in literal: return None
        out.append(literal); size+=len(literal)
        if m.group(1): value=m.group(1)
        else:
            number=int(m.group(2) or m.group(4) or m.group(5))
            value=m.group(3) if m.group(3) is not None else values.get(number,'')
            values[number]=value
            if number==0 and cursor is None: cursor=size
        out.append(value); size+=len(value); pos=m.end()
    tail=body[pos:]
    if '$' in tail: return None
    out.append(tail); size+=len(tail)
    return ''.join(out), cursor if cursor is not None else size


class ExtensionStore:
    def __init__(self, root=None):
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')
        self.root = Path(root) if root is not None else base/'MyIDE'/'extensions'
        self.root.mkdir(parents=True, exist_ok=True)

    def entries(self):
        result=[]
        for p in sorted(self.root.glob('*.vsix')):
            try:
                item=inspect_package(p); item['path']=p
                item['enabled']=p.with_suffix('.enabled').is_file()
                result.append(item)
            except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile): continue
        return result

    def install(self, path, expected=None):
        path=Path(path)
        if path.stat().st_size>LIMIT: raise ValueError('Limite: 150 MiB por extensão.')
        info=inspect_package(path)
        if expected and info['id']!=expected.lower(): raise ValueError('Identidade do pacote diferente da selecionada.')
        dest=self.root/(info['id']+'@'+info['version']+'.vsix')
        # Never overwrite existing versions. Packages remain inert archives.
        if dest.exists(): raise FileExistsError('Esta versão já está instalada.')
        import shutil
        with tempfile.NamedTemporaryFile(dir=self.root, suffix='.tmp',delete=False) as f:
            tmp=Path(f.name)
        try:
            shutil.copyfile(path,tmp)
            # Same-directory move; existing files checked again.
            if dest.exists(): raise FileExistsError('Versão já instalada.')
            tmp.rename(dest)
        finally: tmp.unlink(missing_ok=True)
        return info

    def _installed_path(self, entry):
        p=Path(entry['path']).resolve()
        if p.parent != self.root.resolve() or p.suffix!='.vsix': raise ValueError('Pacote inválido.')
        return p

    def enable(self, entry, enabled):
        p=self._installed_path(entry)
        if not p.is_file(): raise FileNotFoundError(p)
        verified = inspect_package(p)
        if enabled and not (verified['snippets'] or verified.get('languages') or verified.get('adapter')): raise ValueError('Nenhuma contribuição nativa suportada.')
        marker=p.with_suffix('.enabled')
        if enabled:
            # At most one enabled version per extension ID.
            for old in self.entries():
                if old['id']==verified['id']: old['path'].with_suffix('.enabled').unlink(missing_ok=True)
            marker.touch()
        else: marker.unlink(missing_ok=True)

    def remove(self, entry):
        p=self._installed_path(entry); p.with_suffix('.enabled').unlink(missing_ok=True); p.unlink()

    def search(self, query):
        r=requests.get('https://open-vsx.org/api/-/search',params={'query':query,'size':40},timeout=(5,25)); r.raise_for_status()
        return [x for x in r.json().get('extensions',[]) if isinstance(x,dict)]

    def download(self, item):
        p,n=item.get('namespace'),item.get('name')
        if not isinstance(p,str) or not isinstance(n,str) or not ID.fullmatch(p) or not ID.fullmatch(n): raise ValueError('Identidade inválida.')
        version=item.get('version')
        if not isinstance(version,str) or not VERSION.fullmatch(version): raise ValueError('Versão inválida.')
        meta=requests.get(f'https://open-vsx.org/api/{quote(p)}/{quote(n)}/{quote(version)}',timeout=(5,25)); meta.raise_for_status()
        url=meta.json()['files']['download']
        if urlparse(url).scheme!='https' or urlparse(url).hostname!='open-vsx.org': raise ValueError('URL inicial de download inválida.')
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'download.vsix'; total=0
            # Allow registry CDN redirects only over HTTPS, never execute anything.
            for _ in range(6):
                r=requests.get(url,stream=True,allow_redirects=False,timeout=(8,45))
                if r.is_redirect:
                    url=urljoin(url,r.headers['Location']); r.close()
                    if urlparse(url).scheme!='https': raise ValueError('Redirecionamento inseguro.')
                    continue
                break
            else: raise ValueError('Muitos redirecionamentos.')
            with r:
                r.raise_for_status()
                with target.open('wb') as f:
                    for chunk in r.iter_content(65536):
                        total+=len(chunk)
                        if total>LIMIT: raise ValueError('Pacote excede 150 MiB.')
                        f.write(chunk)
            return self.install(target,f'{p}.{n}')

    def language(self, filename):
        """Read declarative language registrations; no extension JS or grammar execution."""
        name=Path(filename).name.lower(); ext=Path(filename).suffix.lower()
        base={'id': LANGS.get(ext,''), 'name':'', 'aliases':[], 'pairs':None}
        # Do not override built-in recognition with a third-party registration.
        for entry in self.entries():
            if not entry['enabled'] or not entry.get('languages'): continue
            try:
                with zipfile.ZipFile(entry['path']) as z:
                    manifest=member_json(z,'extension/package.json')
                    for lang in manifest.get('contributes',{}).get('languages',[]):
                        if not isinstance(lang,dict): continue
                        ident=lang.get('id'); aliases=lang.get('aliases',[])
                        if not isinstance(ident,str) or not re.fullmatch(r'[\w.+-]{1,80}',ident): continue
                        if not isinstance(aliases,list): aliases=[]
                        aliases=[x for x in aliases if isinstance(x,str) and len(x)<=100][:8]
                        filenames=lang.get('filenames',[]); exts=lang.get('extensions',[])
                        if not isinstance(filenames,list) or not isinstance(exts,list): continue
                        if not (name in [x.lower() for x in filenames if isinstance(x,str)] or ext in [x.lower() for x in exts if isinstance(x,str)]): continue
                        if base['id'] and base['id']!=ident: continue
                        pairs=None; raw=lang.get('configuration','')
                        if isinstance(raw,str) and raw and not ('\\' in raw or ':' in raw or '..' in PurePosixPath(raw).parts or raw.startswith('/')):
                            try:
                                config=member_json(z,'extension/'+str(PurePosixPath(raw)))
                                simple={}
                                for pair in config.get('autoClosingPairs',[]):
                                    if isinstance(pair,dict):
                                        if pair.get('notIn'): continue
                                        a,b=pair.get('open'),pair.get('close')
                                    elif isinstance(pair,list) and len(pair)==2: a,b=pair
                                    else: continue
                                    if isinstance(a,str) and isinstance(b,str) and len(a)==len(b)==1 and a in '([{\"\'' and b in ')]}\"\'': simple[a]=b
                                if simple: pairs=simple
                            except (OSError,ValueError,TypeError,KeyError,AttributeError): pass
                        return {'id':ident,'name':aliases[0] if aliases else ident,'aliases':aliases,'pairs':pairs}
            except (OSError,ValueError,TypeError,KeyError,AttributeError,zipfile.BadZipFile): continue
        return base

    def snippets(self, filename):
        lang=self.language(filename)['id']
        result=[]
        for entry in self.entries():
            if not entry['enabled'] or not entry['snippets']: continue
            try:
                with zipfile.ZipFile(entry['path']) as z:
                    m=member_json(z,'extension/package.json')
                    for c in m.get('contributes',{}).get('snippets',[]):
                        if c.get('language') and c['language']!=lang: continue
                        raw=c.get('path',''); parts=PurePosixPath(raw).parts
                        if not raw or '\\' in raw or ':' in raw or '..' in parts or raw.startswith('/'): continue
                        data=member_json(z,'extension/'+str(PurePosixPath(raw)))
                        for name,s in data.items():
                            if not isinstance(s,dict): continue
                            scope=s.get('scope')
                            if isinstance(scope,str) and lang not in [v.strip() for v in scope.split(',')]: continue
                            rendered=snippet_text(s.get('body'))
                            if rendered is None: continue
                            prefix=s.get('prefix',name); prefix=', '.join(map(str,prefix)) if isinstance(prefix,list) else str(prefix)
                            result.append((f'{prefix} — {name} [{entry["id"]}]', *rendered))
                            if len(result)>=1000: return result
            except (OSError,ValueError,KeyError,TypeError,AttributeError,zipfile.BadZipFile): continue
        return result
