from pathlib import Path
from importlib import metadata as im
import shutil,json,hashlib,sys,zipfile,struct,re
# Run using the pinned public build venv. Source root, built onedir, archive path.
root=Path(sys.argv[1]).resolve(); out=Path(sys.argv[2]).resolve(); archive=Path(sys.argv[3]).resolve(); audit=root/'packaging'
if not (out/'lzt-worker.exe').is_file() or archive.exists():raise SystemExit('Expected built portable directory and a new archive path')
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def must(v,msg):
 if not v:raise RuntimeError(msg)
licenses=out/'licenses';licenses.mkdir(exist_ok=True);shutil.copytree(audit/'public-license-material',licenses/'native',dirs_exist_ok=True)
for name in ('LICENSE','NOTICE'):
 shutil.copy2(root/name,out/name)
shutil.copy2(audit/'requirements-build-public-win-x64.lock.txt',out/'build-dependency-lock.txt')
wm={}
for pkg in sorted(im.distributions(),key=lambda x:x.metadata.get('Name','').lower()):
 name=pkg.metadata['Name'];version=pkg.version; dest=licenses/'wheels'/f'{name}-{version}';files=[]
 for f in pkg.files or ():
  p=Path(pkg.locate_file(f)); parts=[x.lower() for x in f.parts];base=p.name.lower()
  if p.is_file() and (any(x=='licenses' for x in parts) or base.startswith(('license','licence','copying','notice','authors'))):
   if any('dist-info' in x for x in parts) or name.lower() in ('pyinstaller','playwright','pillow'):
    if p.stat().st_size>4*1024*1024: continue
    target=dest/Path(*f.parts);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target);files.append(target.relative_to(out).as_posix())
 must(files,('missing upstream license',name,version));wm[name]={'version':version,'license_expression':pkg.metadata.get('License-Expression') or pkg.metadata.get('License',''), 'license_files':files}
(licenses/'wheel-notices-index.json').write_text(json.dumps(wm,indent=2,ensure_ascii=False),encoding='utf8')
# Node and Playwright are directly from an unmodified official wheel; validate exact upstream Node license.
node=out/'_internal/playwright/driver';must((node/'node.exe').is_file(),'Node missing');must((node/'LICENSE').read_text(encoding='utf8')==(licenses/'native/Node-24.15.0-LICENSE').read_text(encoding='utf8'),'Node license mismatch');must((node/'package/ThirdPartyNotices.txt').stat().st_size>100,'Playwright notices missing')
notice='''# Third-party software notices — Windows portable edition

The application source is under the repository LICENSE and NOTICE. Bundled third-party components retain their respective upstream license terms; those licenses are reproduced in `licenses/` and the upstream wheels' metadata. No license is granted by this project for data hosted on third-party websites, private client materials, or trademarks.

- CPython 3.14.3 Windows official distribution; its original Windows build LICENSE plus source and official documentation license are reproduced. Python's Windows build uses Microsoft Distributable Code; see `licenses/native/CPython-LICENSE.txt` (Additional Conditions for this Windows binary build). Users and redistributors of this Windows binary agree to preserve the notices, restrict that code to Microsoft platforms, not imply endorsement, not distribute it for malicious, deceptive or unlawful programs, and to pass on equally protective restrictions for Microsoft's code. The restrictions apply to Microsoft's code only, not to the project's independent Apache-2.0 application code. This distribution omits redistributable VC runtime DLLs and UCRT/APISet DLLs; Windows 10/11 and the official Microsoft Visual C++ v14 x64 Redistributable are prerequisites. Official installer: https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist . UCRT deployment: https://learn.microsoft.com/cpp/windows/universal-crt-deployment .
- CPython 3.14.3 build dependencies verified from https://github.com/python/cpython/blob/v3.14.3/PCbuild/get_externals.bat : OpenSSL 3.0.18 (Apache-2.0; tag has LICENSE.txt/AUTHORS.md and no NOTICE), Tcl/Tk 8.6.15 (Tcl/Tk license), SQLite 3.50.4.0 (public domain, https://sqlite.org/copyright.html), libffi 3.4.4 (MIT), zlib-ng 2.2.4 (zlib), zstd 1.5.7 (BSD), bzip2 1.0.8 (BSD-like), XZ 5.2.5 liblzma (public domain), CPython vendored Expat 2.7.3 and libmpdec 4.0.0 (documented permissive licenses), Unicode 16.0.0 data (Unicode data license). See the native notice manifest; this identifies the shipped libraries, not all source distributions' tools. No XZ command line executable or GPL scripts are included.
- PyInstaller 6.22.3 runtime bootloader: GPL-2.0 with application/bundle exception; application code does not inherit that license. Its license is provided in `licenses/wheels/`. See https://pyinstaller.org/en/stable/license.html .
- Playwright 1.60.0 (Apache-2.0), Node.js 24.15.0 (upstream license and bundled dependencies' terms), pyee and greenlet: see `licenses/wheels/`, `_internal/playwright/driver/LICENSE`, `_internal/playwright/driver/package/LICENSE`, `NOTICE`, and `ThirdPartyNotices.txt`. Node LICENSE matches the official v24.15.0 tag. No browser runtime is redistributed; the installed Microsoft Edge on the user's device is used.
- Pillow 13.0.0 (MIT-CMU) includes its own wheel's collected native license notices. Portions of this software are copyright 2026 The FreeType Project (www.freetype.org). All rights reserved. XZ liblzma 5.8.4 is 0BSD; full 0BSD terms provided. This Windows portable edition excludes the optional AVIF codec, lxml, python-docx, MCP, cryptography, PyMuPDF/fitz and their dependent native modules. The full source edition supports optional user-installed extras, subject to their terms.
- Complete pinned build environment list (not all build tools are distributed): build-dependency-lock.txt. Each wheel's actual license materials are in licenses/wheels; presence of a build-tool notice is not a claim that it is part of the shipped runtime.

This binary is unsigned and experimental, not a legal conclusion or proof of website-wide clearance. It has not been independently audited for universal security or noninfringement. No customer materials, credentials, official evidence samples or competitor code are included.
'''
(out/'THIRD_PARTY_NOTICES.md').write_text(notice,encoding='utf8')
readme='''Windows x64 portable alpha / Windows 10 or 11 only
\n1. Download and extract the entire ZIP; retain _internal and lzt-worker.exe in place. Double-click the Chinese-named EXE. Python is not required. This binary is unsigned; verify SHA-256 from the official Release.
2. If VC runtime is absent, install Microsoft's official latest v14 x64 Redistributable: https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist . No system UCRT/APISet/VC DLLs or browser executable are redistributed. Existing Microsoft Edge is required for automatic checks.
3. The portable edition provides the local workbench, existing-matrix import, supported public official checks, Excel/PDF workpapers and common image formats. Word/Docx, MCP, encrypted-PDF processing, optional PyMuPDF manual-PDF attachment and AVIF are not included; use the source edition with appropriate optional dependencies instead. Do not interpret unsupported/blocked/unreviewed results as no violations.
4. Before using/redistributing this package, read THIRD_PARTY_NOTICES.md and licenses/native/CPython-LICENSE.txt (including Microsoft Distributable Code terms). By using or redistributing the Windows binary you agree to the restrictions on Microsoft Distributable Code described there; these do not alter the independent project source license.
'''
(out/'README-FIRST.txt').write_text(readme,encoding='utf8')

chinese='''\u975e\u8bc9\u7f51\u6838\u52a9\u624b | Windows \u4fbf\u643a\u8bd5\u7528\u7248

1. \u652f\u6301 Windows 10/11 64\u4f4d\uff0c\u5148\u5b8c\u6574\u89e3\u538b ZIP\uff0c\u4fdd\u7559 _internal \u548c lzt-worker.exe\uff0c\u518d\u53cc\u51fb\u300c\u975e\u8bc9\u7f51\u6838\u52a9\u624b.exe\u300d\u3002\u4e0d\u9700\u5355\u72ec\u5b89\u88c5 Python\u3002
2. \u81ea\u52a8\u6838\u67e5\u4f7f\u7528\u672c\u673a Microsoft Edge\u3002\u5982\u7cfb\u7edf\u7f3a\u5c11 VC \u8fd0\u884c\u5e93\uff0c\u8bf7\u901a\u8fc7\u5fae\u8f6f\u5b98\u7f51\u5b89\u88c5 x64 \u7248\uff1ahttps://learn.microsoft.com/cpp/windows/latest-supported-vc-redist\u3002
3. \u652f\u6301\u6e05\u5355\u5bfc\u5165\u3001\u5df2\u652f\u6301\u7684\u5b98\u65b9\u516c\u5f00\u7ad9\u70b9\u6838\u67e5\u3001Excel/PDF \u5e95\u7a3f\u53ca\u5e38\u7528\u56fe\u7247\u3002\u6b64\u7248\u4e0d\u542b Word \u3001MCP\u3001\u52a0\u5bc6 PDF \u5904\u7406\u548c AVIF\uff1b\u8fd9\u4e9b\u53ef\u5728\u6e90\u7801\u7248\u6309\u9700\u5b89\u88c5\u3002
4. \u8bd5\u7528\u7248\u672a\u7b7e\u540d\uff0c\u8bf7\u5bf9\u7167 GitHub Release \u53d1\u5e03\u7684 SHA-256\u3002\u67e5\u8be2\u5931\u8d25\u3001\u672a\u6838\u67e5\u3001\u5f85\u590d\u6838\u4e0d\u80fd\u4ee3\u8868\u300c\u67e5\u65e0\u300d\u3002
5. \u4f7f\u7528\u6216\u5206\u53d1\u524d\uff0c\u8bf7\u9605\u8bfb THIRD_PARTY_NOTICES.md \u548c licenses/native/CPython-LICENSE.txt \uff08\u5c24\u5176\u662f Windows Microsoft Distributable Code \u6761\u6b3e\uff09\uff1b\u4f7f\u7528\u6216\u5206\u53d1\u5c31\u8868\u793a\u540c\u610f\u76f8\u5173\u4fdd\u62a4\u9650\u5236\uff0c\u5e76\u4e0d\u6539\u53d8\u672c\u9879\u76ee\u6e90\u4ee3\u7801\u8bb8\u53ef\u3002
'''
(out/'\u5148\u8bfb-\u8fd0\u884c\u8bf4\u660e.txt').write_text(chinese,encoding='utf8')

manifest={}; home=str(Path.home()).encode('utf8'); markers=[home,home.replace(b'\\',b'/')]
for f in sorted(out.rglob('*')):
 if not f.is_file():continue
 rel=f.relative_to(out).as_posix();parts={x.lower() for x in f.relative_to(out).parts};name=f.name.lower()
 must(not parts.intersection({'lxml','docx','mcp','cryptography','pymupdf','fitz','.local-browsers'}),('unexpected optional package',rel));must(not name.startswith(('api-ms-win-','ext-ms-win-','vcruntime','msvcp140','_avif.')) and name!='ucrtbase.dll',('system or optional binary',rel))
 must(f.suffix.lower() not in ('.docx','.xlsx','.pdf','.rar'),('unexpected document',rel));data=f.read_bytes();must(not any(len(x)>8 and x.lower() in data.lower() for x in markers),('private marker',rel));manifest[rel]=hashlib.sha256(data).hexdigest()
from PyInstaller.archive.readers import CArchiveReader
for f in out.glob('*.exe'):
 reader=CArchiveReader(str(f));pyz=reader.open_embedded_archive(next(x for x in reader.toc if x.endswith('.pyz')))
 unwanted=[name for name in pyz.toc if name.split('.')[0] in {'lxml','docx','mcp','cryptography','pymupdf','fitz'} or name in {'PIL._avif','PIL.AvifImagePlugin'}]
 must(not unwanted,('excluded modules present in executable archive',unwanted))
 b=f.read_bytes();offset=struct.unpack_from('<I',b,0x3c)[0];machine=struct.unpack_from('<H',b,offset+4)[0];subsystem=struct.unpack_from('<H',b,offset+24+68)[0];must(machine==0x8664 and subsystem==(3 if f.name=='lzt-worker.exe' else 2),('PE subsystem',f.name));print('PE',f.name,h(f),machine,subsystem)
(out/'MANIFEST.sha256.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for f in sorted(out.rglob('*')):
  if f.is_file():z.write(f,out.name+'/'+f.relative_to(out).as_posix())
with zipfile.ZipFile(archive) as z:
 must(z.testzip() is None,'CRC failure');must(len(z.namelist())==len(manifest)+1 and len(set(z.namelist()))==len(z.namelist()),'member counts');
 for m in z.namelist():
  k=m.split('/',1)[1]
  if k in manifest:must(hashlib.sha256(z.read(m)).hexdigest()==manifest[k],('SHA mismatch',k))
print('ARCHIVE',archive,archive.stat().st_size,h(archive),'FILES',len(manifest)+1)
