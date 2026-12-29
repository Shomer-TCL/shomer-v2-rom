#!/usr/bin/env python3
"""Pin and verify the exact KEKA cover brightness patch, offline ROM worktree only."""
import hashlib, json, os, re, stat, struct, zipfile, zlib
from pathlib import Path
HERE=Path(__file__).parent
MARKER=b'shomer_cover_brightness_v1_boot'
KEY=b'shomer_outer_brightness'
ROUTE=b'shomerBrightnessForLocked'
def load():return json.loads((HERE/'cover-firmware.json').read_text())
def sha(path):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def blob(path):
 h=hashlib.sha1();h.update(f'blob {os.path.getsize(path)}\0'.encode())
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def dex_valid(data):
 return (data.startswith(b'dex\n039\0') and len(data)>=112
         and struct.unpack_from('<I',data,32)[0]==len(data)
         and hashlib.sha1(data[32:]).digest()==data[12:32]
         and zlib.adler32(data[12:])&0xffffffff==struct.unpack_from('<I',data,8)[0])
def inspect_pair(old,new):
 with zipfile.ZipFile(old) as a,zipfile.ZipFile(new) as b:
  if len(a.namelist())!=len(set(a.namelist())) or len(b.namelist())!=len(set(b.namelist())):
   raise ValueError('duplicate services.jar ZIP entries')
  if set(a.namelist())!=set(b.namelist()) or b.testzip() is not None:
   raise ValueError('services.jar entry set or integrity differs')
  changed={n for n in a.namelist() if a.read(n)!=b.read(n)}
  if changed!={'classes.dex'}:raise ValueError('unexpected modified services.jar entries: '+str(changed))
  d,e=a.read('classes.dex'),b.read('classes.dex')
  if not dex_valid(d) or not dex_valid(e):raise ValueError('invalid complete DEX039')
  if struct.unpack_from('<I',d,96)[0]!=6143 or struct.unpack_from('<I',e,96)[0]!=6143:
   raise ValueError('unexpected services class count')
  if any(x not in e for x in (MARKER,KEY,ROUTE)):raise ValueError('missing cover fix markers')
  if any(x in d for x in (MARKER,ROUTE)):raise ValueError('unexpected patched stock input')
def version(tag):
 m=re.fullmatch(r'(?:.*-)?v?(\d+(?:\.\d+)+)',tag)
 return tuple(map(int,m.group(1).split('.'))) if m else ()
def has_markers(apk,markers):
 with zipfile.ZipFile(apk) as z:
  pending=set(markers)
  for n in z.namelist():
   if re.fullmatch(r'classes\d*\.dex',n):
    d=z.read(n);pending={m for m in pending if m not in d}
    if not pending:return True
 return False
def verify_apps(apps,apks):
 by={a['pkg']:a for a in apps}
 for pkg,minv,markers in (('com.android.systemui',(0,1,5),(MARKER,KEY)),('com.shomer.settings',(0,1,13),(KEY,))):
  a=by.get(pkg)
  if not a or version(a['tag'])<minv:raise ValueError('cover firmware requires compatible '+pkg)
  apk=Path(apks)/a['asset']
  if not apk.is_file() or sha(apk)!=a['sha256'] or not has_markers(apk,markers):
   raise ValueError('cover firmware companion mismatch: '+pkg)
def verify_inputs(pin,host,candidate):
 old=host(pin['path'])
 if not os.path.isfile(old) or os.path.islink(old) or sha(old)!=pin['stock_sha256']:
  raise ValueError('not exact stock KEKA services.jar')
 if not os.path.isfile(candidate) or os.path.getsize(candidate)!=pin['size'] or sha(candidate)!=pin['sha256']:
  raise ValueError('cover candidate size/hash mismatch')
 inspect_pair(old,candidate)
 for e in pin['stale_preopt']:
  p=host(e['path'])
  if not os.path.isfile(p) or os.path.islink(p) or os.path.getsize(p)!=e['size'] or blob(p)!=e['git_blob']:
   raise ValueError('not exact stale KEKA preopt: '+e['path'])
def metadata(path,getlabel):
 s=os.stat(path)
 return {'uid':s.st_uid,'gid':s.st_gid,'mode':stat.S_IMODE(s.st_mode),'selinux':getlabel(path)}
def apply(pin,host,candidate,overwrite,rm,getlabel,dry=False):
 verify_inputs(pin,host,candidate)
 p=host(pin['path']);before=metadata(p,getlabel)
 overwrite(pin['path'],Path(candidate).read_bytes())
 for e in pin['stale_preopt']:rm(e['path'])
 record={**pin,'metadata':before}
 if not dry:verify_installed(pin,host,getlabel,record)
 return record
def verify_installed(pin,host,getlabel,record):
 p=host(pin['path'])
 if not record or record.get('sha256')!=pin['sha256'] or record.get('source_commit')!=pin['source_commit']:
  raise ValueError('cover firmware provenance mismatch')
 if not os.path.isfile(p) or os.path.islink(p) or os.path.getsize(p)!=pin['size'] or sha(p)!=pin['sha256']:
  raise ValueError('installed services.jar mismatch')
 if metadata(p,getlabel)!=record['metadata']:raise ValueError('services.jar owner/mode/SELinux changed')
 for e in pin['stale_preopt']:
  if os.path.lexists(host(e['path'])):raise ValueError('stale preopt remains '+e['path'])
 with zipfile.ZipFile(p) as z:
  d=z.read('classes.dex')
  if not dex_valid(d) or any(x not in d for x in (MARKER,KEY,ROUTE)):
   raise ValueError('installed cover routing marker missing')
 return True
