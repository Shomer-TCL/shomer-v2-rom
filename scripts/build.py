#!/usr/bin/env python3
"""Shomer v2 ROM build for the TCL Flip 2 T408DL (KEKA stock super).

Phases (run in order by .github/workflows/build-rom.yml, as root):
  extract  super.gz -> raw super -> system/vendor/product images, loop-mounted read-write
  edit     remove / replace / add apps, permissions, overlay, boot and power-off animation, mac_permissions, otacerts
  sign     re-sign every APK with the production key (except the two Verizon APKs) and verify
  pack     unmount, e2fsck, write the images back into super, vbmeta, super.gz parts, SHA256SUMS, BUILD.md

Environment:
  W        work dir (big, scratch)          OUT  output dir (goes to main)
  META     dir with the stock *.fs.tsv / super-lpmetadata.json / lp-extract.json
  APKS     dir with the downloaded Shomer APKs (names as in apps.json)
  SMALL    dir with ShomerSetup.apk and ShomerDefaults-overlay.apk (unsigned, aligned)
  BOOTANIM path of the approved bootanimation.zip
  COVER_FIRMWARE path of the pinned KEKA services.jar candidate
  KS / KSPASS  keystore (PKCS#12) and its password file     BT  Android build-tools dir
  DRY=<stock tree root>  test mode: reads a checked-out stock tree, writes nothing, prints actions
"""
import hashlib, json, os, re, shutil, stat, struct, subprocess, sys, time, zipfile, io, base64
from concurrent.futures import ThreadPoolExecutor
from xml.sax.saxutils import quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from apkcert import cert_der
import cover_firmware as COVER

E = os.environ
DRY = E.get('DRY')
W = E.get('W', '/tmp/w')
BT = E.get('BT', '')
AAPT = os.path.join(BT, 'aapt')
STATE = os.path.join(W, 'state.json')

PROD_SHA = '10e9ff9c5eab7e2a12b56eb0a92a012848c3e1953c7ae1a9941cdde2809e3eda'
VERIZON_SHA = 'a66d18fd'  # prefix, stock Verizon signer
NO_RESIGN = {'/system/app/VZWAPNLib/VZWAPNLib.apk', '/system/priv-app/VZWAPNService/VZWAPNService.apk'}
SUPER_GZ_SHA = 'b754b61abcd1c01bbc6fb058ca5c053c3d1dd93306cff07fc8c3d7ab6919739e'
SUPER_SHA = '2c9ecff7f57355e852821a0df2f0b5bb6c3008754eadb8799c50acb072787bde'
PART_SHA = {'system': '954ebfa3e369fd63f26245638bdba10ce950232a0abba3e8dd179f1fdc31c676'}
LABEL = 'u:object_r:system_file:s0'
SETUP_PATH = '/system/priv-app/ShomerSetup/ShomerSetup.apk'
OVERLAY_PATH = '/product/overlay/ShomerDefaults-overlay.apk'
BOOTANIM_PATH = '/product/media/bootanimation.zip'
# Power-off (and restart) animation: MtkShutdownThread starts bootanimation again with sys.powerctl set, and
# libbootanimation then plays the first of /product/media/<persist.sys.defaultanimation>/shutdownanimation.zip (no such
# folder in stock), this file, /oem/media, /system/media. Stock is Tracfone's. No sound: stock has none in the zip either.
SHUTANIM_PATH = '/product/media/shutdownanimation.zip'
SHUTANIM_SRC = os.path.join(HERE, '..', 'media', 'shutdownanimation.zip')  # made by make_shutdownanim.py
SHUTANIM_SHA = '40b9a304f121631bea464973f6b905b8376c3e4b82940280b6f6beb180734231'
SHUTANIM_STOCK_SHA = 'ea94283174c46e85c8ac35fd994cbb0fd27779c601223ea63c698bb27e9d449b'
SHUTANIM_MAX_S = 3.4  # the screen goes dark 4 s after power off is chosen (getScreenTurnOffTime), less start-up time
# Global setting force_resizable_activities=1 from the very first start. ActivityTaskManagerService.retrieveSettings (stock
# services.jar) reads it once per start and turns apps on secondary displays (AARE) on or off with it; ShomerSetup runs
# too late for that. An init service, not critical, writes it while the system server is still starting. The script can't
# be in /system/etc/init: init reads every file there as an .rc file.
EARLY = {  # path in the image: file in init/
    '/system/etc/init/shomer-early-settings.rc': 'shomer-early-settings.rc',
    '/system/etc/shomer-early-settings.sh': 'shomer-early-settings.sh',
}
def early_data(p): return open(os.path.join(HERE, '..', 'init', EARLY[p]), 'rb').read()
OTACERTS = '/system/etc/security/otacerts.zip'
PLAT_MAC = '/system/etc/selinux/plat_mac_permissions.xml'
VENDOR_MAC = '/vendor/etc/selinux/vendor_mac_permissions.xml'
POWER_SAVE = ['com.shomer.aare', 'com.shomer.store', 'com.shomer.messages', 'com.shomer.phone', 'com.shomer.romsetup']
# Keypad layout. These lines are the only ones that differ from stock (check_image.py checks that).
KEYLAYOUT = '/system/usr/keylayout/matrix-keypad.kl'
KEYLAYOUT_STOCK_SHA = 'e894e9189eed56c0ea8ffd12a3ad23f457f3c3e95f6dd4cbf103359d426843eb'
KEYLAYOUT_OVERRIDES = ['/vendor/usr/keylayout/matrix-keypad.kl']  # searched before /system: must not exist
KEYMAP = {
    # scan code: (stock label, new label)
    138: ('FAVORITE_CONTACTS', 'F11'),  # side key: the keyboard (TT9) holds it to dictate
    30: ('MESSENGER', 'ENVELOPE'),      # messaging key: stock MESSENGER is eaten by the framework, which starts
                                        # the removed com.android.mms; ENVELOPE opens the APP_EMAIL app (Shomer Messages)
}
# TCL's install lock. The stock (unchanged) services.jar PackageManagerService refuses every install after
# boot when sys.system_server.install.enable is "1" (error -22, shown as "INSTALL_FAILED_INSUFFICIENT_STORAGE:
# Failed rename"), so the Shomer Store, adb and anything else can't install or update an app.
# Each key: (stock value, new value); the key must be in the file exactly once with the stock value.
VENDOR_PROP = '/vendor/build.prop'
VENDOR_PROPS = {'sys.system_server.install.enable': ('1', '0')}
MIN_SDK = 30  # Android 11: permissions with maxSdkVersion below this are not requested at all

log_lines = []
def log(*a):
    s = ' '.join(str(x) for x in a)
    print(s, flush=True)
    log_lines.append(s)

def die(msg):
    print('::error::' + msg, flush=True)
    sys.exit(1)

def run(*cmd, **kw):
    kw.setdefault('check', True)
    return subprocess.run(list(cmd), **kw)

def sha256_file(p, bs=1 << 22):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while True:
            b = f.read(bs)
            if not b: break
            h.update(b)
    return h.hexdigest()

def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {}

def save_state(s):
    json.dump(s, open(STATE, 'w'), indent=1, sort_keys=True)

# ---------------------------------------------------------------- paths
def roots():
    if DRY:
        return {'system': os.path.join(DRY, 'system'), 'vendor': os.path.join(DRY, 'vendor'), 'product': os.path.join(DRY, 'product')}
    return {p: os.path.join(W, 'mnt', p) for p in ('system', 'vendor', 'product')}

R = roots()

def host(p):
    """Android path -> path on this machine."""
    for part in ('product', 'vendor'):
        if p.startswith('/' + part + '/'):
            return R[part] + p[len(part) + 1:]
    if p.startswith('/system/'):
        return R['system'] + p  # system image root holds system/
    die('bad path ' + p)

def android(hp):
    for part in ('product', 'vendor'):
        if hp.startswith(R[part] + '/'):
            return '/' + part + hp[len(R[part]):]
    if hp.startswith(R['system'] + '/system/'):
        return hp[len(R['system']):]
    return None

def partition_of(p):
    """Which privapp/permissions partition Android 11 uses for an app at android path p."""
    if p.startswith('/vendor/'): return 'vendor'
    if p.startswith('/product/'): return 'product'
    if p.startswith('/system/system_ext/'): return 'system_ext'
    return 'system'

PERM_DIR = {'system': '/system/etc/permissions', 'system_ext': '/system/system_ext/etc/permissions',
            'product': '/product/etc/permissions', 'vendor': '/vendor/etc/permissions'}
SYSCONFIG_DIRS = {'system': ['/system/etc/permissions', '/system/etc/sysconfig'],
                  'system_ext': ['/system/system_ext/etc/permissions', '/system/system_ext/etc/sysconfig'],
                  'product': ['/product/etc/permissions', '/product/etc/sysconfig'],
                  'vendor': ['/vendor/etc/permissions', '/vendor/etc/sysconfig']}

# ---------------------------------------------------------------- file ops (keep owner, mode, label)
def setlabel(hp, label=LABEL):
    run('setfattr', '-h', '-n', 'security.selinux', '-v', label, hp)

def getlabel(hp):
    r = subprocess.run(['getfattr', '-h', '--only-values', '-n', 'security.selinux', hp], capture_output=True)
    return r.stdout.rstrip(b'\0').decode() if r.returncode == 0 else None

def rm(p):
    hp = host(p)
    if not os.path.lexists(hp): die('missing ' + p)
    log('remove', p)
    if DRY: return
    if os.path.isdir(hp) and not os.path.islink(hp): shutil.rmtree(hp)
    else: os.unlink(hp)

def overwrite(p, data):
    """Replace a file's bytes in place: same inode, so owner, mode and SELinux label stay."""
    hp = host(p)
    if not os.path.isfile(hp): die('missing ' + p)
    log('overwrite', p, len(data), 'bytes')
    if DRY: return
    with open(hp, 'r+b') as f:
        f.truncate(0); f.seek(0); f.write(data)

def mkdir(p, label=LABEL):
    hp = host(p)
    if os.path.isdir(hp): return
    mkdir(os.path.dirname(p), label)
    log('mkdir', p, '0755 root:root', label)
    if DRY: return
    os.mkdir(hp); os.chown(hp, 0, 0); os.chmod(hp, 0o755); setlabel(hp, label)

def newfile(p, data, label=None, mode=0o644):
    hp = host(p)
    if os.path.lexists(hp): die('already exists ' + p)
    mkdir(os.path.dirname(p))
    if label is None:
        label = LABEL
        d = os.path.dirname(hp)
        if not DRY:
            for n in sorted(os.listdir(d)):
                if os.path.isfile(os.path.join(d, n)) and not os.path.islink(os.path.join(d, n)):
                    label = getlabel(os.path.join(d, n)) or LABEL
                    break
    log('add', p, len(data), 'bytes', oct(mode), label)
    if DRY: return
    with open(hp, 'wb') as f: f.write(data)
    os.chown(hp, 0, 0); os.chmod(hp, mode); setlabel(hp, label)

def touch_app_dirs(st):
    """Give the folder of every app we put in the image the time of this build.
    Android keeps what it read from an app (version, permissions, screens) in /data/system/package_cache and reads the app
    again only if its FOLDER is newer than that. overwrite() does not change the folder's time, so an app whose folder had
    nothing to remove (Note has no oat/) kept its old version number on a phone flashed without a wipe."""
    dirs = [os.path.dirname(a.get('replaces') or a['install']) for a in json.load(open(os.path.join(HERE, 'apps.json')))['apps']]
    dirs.append(os.path.dirname(SETUP_PATH))
    now = int(time.time())
    for d in dirs:
        if not DRY: os.utime(host(d), (now, now))
    st['app_dirs'] = {'time': now, 'dirs': sorted(dirs)}
    log('folder time set to this build for', len(dirs), 'apps')

# ---------------------------------------------------------------- power-off animation
def shutanim_check(data):
    """Power-off animation zip -> (first line of desc.txt, seconds, errors)."""
    errs, desc, secs = [], '', 0.0
    if hashlib.sha256(data).hexdigest() != SHUTANIM_SHA: errs.append('SHA-256 is not the expected one')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist(); names = [i.filename for i in infos]
            if names[0] != 'desc.txt': errs.append('desc.txt is not the first entry')
            if any(i.compress_type != zipfile.ZIP_STORED for i in infos): errs.append('not stored (no compression allowed)')
            if any(not n.endswith('.png') for n in names[1:]): errs.append('something other than PNG frames in it')
            lines = z.read('desc.txt').decode().strip().split('\n'); desc = lines[0].strip()
            w, h, fps = map(int, desc.split())
            if (w, h) != (240, 320): errs.append('desc.txt size %dx%d' % (w, h))
            parts = [l.split() for l in lines[1:]]
            if len(parts) < 2 or any(p[0] != 'p' or p[2] != '0' for p in parts) or [p[1] for p in parts] != ['1'] * (len(parts) - 1) + ['0']:
                errs.append('desc.txt parts must each play once, the last one until the phone is off')
            for p in parts:
                fr = [n for n in names if n.startswith(p[3] + '/')]
                if not fr: errs.append('no frames in ' + p[3])
                if p[1] == '1': secs += len(fr) / fps
            for n in names[1:]:
                b = z.read(n)
                if b[:8] != b'\x89PNG\r\n\x1a\n' or struct.unpack('>II', b[16:24]) != (w, h): errs.append(n + ' is not a %dx%d PNG' % (w, h))
            if secs > SHUTANIM_MAX_S: errs.append('plays %.2f s, the screen is off by then (at most %.1f)' % (secs, SHUTANIM_MAX_S))
    except Exception as e:
        errs.append('unreadable: %r' % e)
    return desc, secs, errs

# ---------------------------------------------------------------- apk info
maxsdk_skipped = {}  # package -> permissions left out because of maxSdkVersion < MIN_SDK

def manifest(apk):
    t = subprocess.run([AAPT, 'dump', 'permissions', apk], capture_output=True, text=True)
    if t.returncode: die('aapt failed on ' + apk + ': ' + t.stderr[:300])
    m = re.search(r'^package: (\S+)', t.stdout, re.M)
    perms, skipped = set(), set()
    for name, mx in re.findall(r"^uses-permission(?:-sdk-23)?: name='([^']+)'(?:\s+maxSdkVersion='(\d+)')?", t.stdout, re.M):
        (skipped if mx and int(mx) < MIN_SDK else perms).add(name)
    skipped -= perms  # also requested without a limit
    if skipped: maxsdk_skipped[m.group(1)] = sorted(skipped)
    return m.group(1), sorted(perms)

def props_apply(text, props):
    """Stock build.prop text -> (new text, errors). Changes only the given keys' values."""
    lines, errs, seen = text.split('\n'), [], {}
    for i, line in enumerate(lines):
        k, eq, v = line.partition('=')
        if eq and k.strip() in props:
            k = k.strip(); seen[k] = seen.get(k, 0) + 1
            if v.strip() != props[k][0]: errs.append('%s=%s (stock value should be %s)' % (k, v.strip(), props[k][0]))
            lines[i] = k + '=' + props[k][1]
    for k in props:
        if seen.get(k, 0) != 1: errs.append('%s is in the file %d times (want 1)' % (k, seen.get(k, 0)))
    return '\n'.join(lines), errs

def keymap_apply(text):
    """Stock keylayout text -> (new text, errors). Changes only the KEYMAP lines, keeping their spacing."""
    out, seen, errs = [], {}, []
    for line in text.split('\n'):
        m = re.match(r'^(key\s+)(\d+)(\s+)(\S+)(.*)$', line)
        if m and int(m.group(2)) in KEYMAP:
            sc = int(m.group(2)); old, new = KEYMAP[sc]
            seen[sc] = seen.get(sc, 0) + 1
            if m.group(4) != old: errs.append('key %d is %s in stock, expected %s' % (sc, m.group(4), old))
            line = m.group(1) + m.group(2) + m.group(3) + new + m.group(5)
        out.append(line)
    for sc in KEYMAP:
        if seen.get(sc) != 1: errs.append('key %d appears %d times in stock' % (sc, seen.get(sc, 0)))
    return '\n'.join(out), errs

def native_libs(apk_path, app_dir):
    """Bundled apps: Android does not extract native libs from /system APKs; put them in <app>/lib/arm."""
    with zipfile.ZipFile(apk_path) as z:
        names = z.namelist()
        for abi in ('armeabi-v7a', 'armeabi'):
            libs = [n for n in names if n.startswith('lib/%s/' % abi) and n.endswith('.so')]
            if libs: break
        else:
            other = sorted({n.split('/')[1] for n in names if n.startswith('lib/') and n.count('/') >= 2})
            if other: die('%s has native code only for %s (phone is armeabi-v7a)' % (apk_path, other))
            return []
        mkdir(app_dir + '/lib'); mkdir(app_dir + '/lib/arm')
        out = []
        for n in libs:
            newfile(app_dir + '/lib/arm/' + os.path.basename(n), z.read(n))
            out.append(os.path.basename(n))
        return out

def all_apks():
    out = []
    for part, r in R.items():
        for d, dirs, files in os.walk(r):
            dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
            for f in files:
                if f.endswith('.apk') and not os.path.islink(os.path.join(d, f)):
                    out.append(android(os.path.join(d, f)))
    return sorted(out)

# ---------------------------------------------------------------- permissions
def perm_levels():
    levels = {}
    for apk in ('/system/framework/framework-res.apk',):
        t = subprocess.run([AAPT, 'dump', 'xmltree', host(apk), 'AndroidManifest.xml'], capture_output=True, text=True).stdout
        cur = None
        def flush():
            if cur and cur.get('name'): levels[cur['name']] = cur.get('pl', 0)
        for line in t.splitlines():
            s = line.strip()
            if s.startswith('E: '):
                flush(); cur = {} if s.startswith('E: permission ') else None; continue
            if cur is not None:
                m = re.search(r'A: android:name\(0x01010003\)="([^"]+)"', s)
                if m: cur['name'] = m.group(1)
                m = re.search(r'android:protectionLevel\(0x01010009\)=\(type 0x11\)0x([0-9a-f]+)', s)
                if m: cur['pl'] = int(m.group(1), 16)
        flush()
    if len(levels) < 300: die('framework permission parse found only %d' % len(levels))
    return levels

def is_priv(pl): return bool(pl & 0x10) or (pl & 0xf) == 3
def is_dangerous(pl): return (pl & 0xf) == 1
def is_appop(pl): return bool(pl & 0x40)

def privapp_config():
    """partition -> package -> (allowed set, denied set), as Android 11 SystemConfig reads it."""
    cfg = {}
    for part, dirs in SYSCONFIG_DIRS.items():
        for d in dirs:
            hd = host(d)
            if not os.path.isdir(hd): continue
            for n in sorted(os.listdir(hd)):
                if not n.endswith('.xml'): continue
                txt = open(os.path.join(hd, n), encoding='utf-8', errors='replace').read()
                for m in re.finditer(r'<privapp-permissions\s+package="([^"]+)"\s*>(.*?)</privapp-permissions>', txt, re.S):
                    a, dn = cfg.setdefault(part, {}).setdefault(m.group(1), (set(), set()))
                    body = re.sub(r'<!--.*?-->', '', m.group(2), flags=re.S)
                    a.update(re.findall(r'<permission\s+name="([^"]+)"', body))
                    dn.update(re.findall(r'<deny-permission\s+name="([^"]+)"', body))
    return cfg

# ---------------------------------------------------------------- phases
def phase_extract():
    os.makedirs(W, exist_ok=True)
    meta = E['META']
    lp = json.load(open(os.path.join(meta, 'super-lpmetadata.json')))
    lx = json.load(open(os.path.join(meta, 'lp-extract.json')))
    gz = os.path.join(W, 'super.gz')
    h = sha256_file(gz)
    if h != SUPER_GZ_SHA: die('super.gz SHA-256 mismatch: ' + h)
    log('super.gz SHA-256 OK')
    raw = os.path.join(W, 'super.img')
    run('sh', '-c', 'pigz -dc "%s" > "%s"' % (gz, raw))
    os.unlink(gz)
    if os.path.getsize(raw) != lx['raw_super_bytes']: die('raw super size')
    h = sha256_file(raw)
    if h != SUPER_SHA: die('raw super SHA-256 mismatch')
    log('raw super SHA-256 OK')
    st = {'parts': {}}
    os.makedirs(os.path.join(W, 'img'), exist_ok=True)
    for p in lp['parts']:
        if len(p['extents']) != 1: die('multi-extent partition ' + p['name'])
        ex = p['extents'][0]
        off, size = ex['start'] * 512, ex['sectors'] * 512
        img = os.path.join(W, 'img', p['name'] + '.img')
        with open(raw, 'rb') as f, open(img, 'wb') as o:
            f.seek(off); left = size
            while left:
                b = f.read(min(left, 1 << 22)); o.write(b); left -= len(b)
        want = lx.get(p['name'], {}).get('sha256') or PART_SHA.get(p['name'])
        h = sha256_file(img)
        if h != want: die('%s SHA-256 mismatch' % p['name'])
        log(p['name'], 'extracted, SHA-256 OK', size)
        st['parts'][p['name']] = {'offset': off, 'size': size}
        r = subprocess.run(['e2fsck', '-fn', img], capture_output=True, text=True)
        if r.returncode: die('stock %s e2fsck: %s' % (p['name'], r.stdout[-500:]))
        mnt = os.path.join(W, 'mnt', p['name'])
        os.makedirs(mnt, exist_ok=True)
        run('mount', '-t', 'ext4', '-o', 'loop,rw', img, mnt)
        # The stock images are nearly full; ext4 keeps min(2%, 4096) blocks back even from root
        # (vendor: ~1000 reserved, 152 free), so every write would fail with ENOSPC. Release them.
        dev = subprocess.run(['findmnt', '-n', '-o', 'SOURCE', mnt], capture_output=True, text=True, check=True).stdout.strip()
        with open('/sys/fs/ext4/%s/reserved_clusters' % os.path.basename(dev), 'w') as f: f.write('0')
    save_state(st)

def phase_edit():
    st = load_state()
    apps = json.load(open(os.path.join(HERE, 'apps.json')))['apps']
    lst = json.load(open(os.path.join(HERE, 'list.json')))
    APKS, SMALL = E.get('APKS', ''), E.get('SMALL', '')
    todo = [a['pkg'] for a in apps if any(str(a.get(k, 'TBD')) == 'TBD' for k in ('tag', 'asset', 'size', 'sha256'))]
    if todo: die('apps.json: fill in tag, asset, size and sha256 for ' + ', '.join(todo))

    # Verify firmware and compatible app pins before modifying the offline image.
    cover_pin = COVER.load()
    cover_file = E.get('COVER_FIRMWARE', '')
    try:
        COVER.verify_inputs(cover_pin, host, cover_file)
        COVER.verify_apps(apps, APKS)
    except (ValueError, OSError) as e:
        die(str(e))

    # 1. every APK in the image must be the one the list expects (path and package)
    found = all_apks()
    by_path = {x['path']: x for x in lst}
    unexpected = [p for p in found if p not in by_path]
    missing = [p for p in by_path if p not in found]
    if unexpected or missing: die('APK set differs from list.json: unexpected %s missing %s' % (unexpected, missing))
    stock = {}
    for p in found:
        pkg, perms = manifest(host(p))
        if pkg != by_path[p]['pkg']: die('unexpected package %s at %s (list says %s)' % (pkg, p, by_path[p]['pkg']))
        c = cert_der(host(p))
        stock[p] = {'pkg': pkg, 'cert': c.hex() if c else None}
    log('stock APKs checked:', len(found))

    # stock signer -> seinfo (plat + vendor mac_permissions), done before anything is re-signed
    seinfo_of_cert = {}
    for mp in (PLAT_MAC, VENDOR_MAC):
        for m in re.finditer(r'<signer signature="([0-9a-fA-F]+)"><seinfo value="([^"]+)"/></signer>', open(host(mp)).read()):
            seinfo_of_cert.setdefault(m.group(1).lower(), m.group(2))
    st['tcl_certs'] = sorted({v['cert'] for v in stock.values() if v['cert'] and not hashlib.sha256(bytes.fromhex(v['cert'])).hexdigest().startswith(VERIZON_SHA)} | set(seinfo_of_cert))

    # Independent cover brightness: replace the exact stock services.jar
    # and remove only its obsolete matching preopt files.
    try:
        st['cover_brightness'] = COVER.apply(cover_pin, host, cover_file, overwrite, rm, getlabel, bool(DRY))
    except (ValueError, OSError) as e:
        die(str(e))

    # 2. remove
    removed_pkgs = set()
    for x in lst:
        if x['verdict'] != 'SAFE TO REMOVE': continue
        p = x['path']; d = os.path.dirname(p)
        rm(d if os.path.basename(d) == os.path.basename(p)[:-4] else p)
        removed_pkgs.add(x['pkg'])

    # 3. replace (same path: keeps owner/mode/label of the stock file), drop old oat and libs
    newpk = {}
    for a in apps:
        src = os.path.join(APKS, a['asset'])
        if os.path.getsize(src) != a['size'] or sha256_file(src) != a['sha256']: die('download mismatch ' + a['asset'])
        pkg, perms = manifest(src)
        if pkg != a['pkg']: die('unexpected package %s in %s (want %s)' % (pkg, a['asset'], a['pkg']))
        if hashlib.sha256(cert_der(src)).hexdigest() != PROD_SHA: die(a['asset'] + ' is not signed with the production key')
        a['perms'] = perms
        if 'replaces' in a:
            p = a['replaces']; x = by_path[p]
            if x['verdict'] != 'REPLACE WITH': die('list.json does not replace ' + p)
            if x['rep'] != a['pkg'] and not x['rep'].startswith('JoySystemUI-shomer'): die('list.json maps %s to %s' % (p, x['rep']))
            d = os.path.dirname(p)
            for sub in ('oat', 'lib'):
                if os.path.isdir(host(d + '/' + sub)): rm(d + '/' + sub)
            overwrite(p, open(src, 'rb').read())
            a['path'] = p
        else:
            p = a['install']; mkdir(os.path.dirname(p)); newfile(p, open(src, 'rb').read(), LABEL); a['path'] = p
        a['libs'] = native_libs(src, os.path.dirname(a['path']))
        newpk[a['pkg']] = a
    # all REPLACE rows must be covered
    for x in lst:
        if x['verdict'] == 'REPLACE WITH' and x['path'] not in {a.get('replaces') for a in apps}: die('no replacement for ' + x['path'])

    # 4. ROM helper app + framework overlay (built by build_small_apks.sh)
    setup_src = os.path.join(SMALL, 'ShomerSetup.apk')
    mkdir(os.path.dirname(SETUP_PATH)); newfile(SETUP_PATH, open(setup_src, 'rb').read(), LABEL)
    newfile(OVERLAY_PATH, open(os.path.join(SMALL, 'ShomerDefaults-overlay.apk'), 'rb').read(), LABEL)
    spkg, sperms = manifest(setup_src)
    newpk[spkg] = {'pkg': spkg, 'path': SETUP_PATH, 'perms': sperms, 'repo': '(built here: setup-app/)', 'tag': '-', 'asset': 'ShomerSetup.apk', 'libs': []}

    # 5. boot animation (approved file; same path, owner, mode, label as stock)
    ba = open(E['BOOTANIM'], 'rb').read()
    with zipfile.ZipFile(io.BytesIO(ba)) as z:
        if z.namelist()[0] != 'desc.txt': die('bootanimation.zip: desc.txt is not the first entry')
        if any(i.compress_type != zipfile.ZIP_STORED for i in z.infolist()): die('bootanimation.zip must be stored (no compression)')
        desc = z.read('desc.txt').decode().split('\n')[0].strip()
    overwrite(BOOTANIM_PATH, ba)
    st['bootanim'] = {'bytes': len(ba), 'sha256': hashlib.sha256(ba).hexdigest(), 'desc': desc}

    # 5a. power-off animation (same path, owner, mode, label as stock)
    if sha256_file(host(SHUTANIM_PATH)) != SHUTANIM_STOCK_SHA: die(SHUTANIM_PATH + ' is not the stock file')
    sa = open(SHUTANIM_SRC, 'rb').read()
    sdesc, secs, errs = shutanim_check(sa)
    if errs: die('shutdownanimation.zip: ' + '; '.join(errs))
    overwrite(SHUTANIM_PATH, sa)
    st['shutanim'] = {'bytes': len(sa), 'sha256': hashlib.sha256(sa).hexdigest(), 'desc': sdesc, 'seconds': secs}

    # 5b. keypad layout (KEYMAP lines only); the stock copy is kept in W for check_image.py
    for o in KEYLAYOUT_OVERRIDES:
        if os.path.lexists(host(o)): die(o + ' exists and would be used instead of ' + KEYLAYOUT)
    kl = open(host(KEYLAYOUT), 'rb').read()
    if hashlib.sha256(kl).hexdigest() != KEYLAYOUT_STOCK_SHA: die(KEYLAYOUT + ' is not the stock file')
    new_kl, errs = keymap_apply(kl.decode())
    if errs: die(KEYLAYOUT + ': ' + '; '.join(errs))
    if not DRY:
        with open(os.path.join(W, 'stock-' + os.path.basename(KEYLAYOUT)), 'wb') as f: f.write(kl)
    overwrite(KEYLAYOUT, new_kl.encode())
    st['keymap'] = {str(k): list(v) for k, v in sorted(KEYMAP.items())}

    # 5c. vendor build.prop: TCL's install lock off (VENDOR_PROPS); the stock copy is kept in W for check_image.py
    bp = open(host(VENDOR_PROP), 'rb').read()
    new_bp, errs = props_apply(bp.decode(), VENDOR_PROPS)
    if errs: die(VENDOR_PROP + ': ' + '; '.join(errs))
    if not DRY:
        with open(os.path.join(W, 'stock-vendor-build.prop'), 'wb') as f: f.write(bp)
    overwrite(VENDOR_PROP, new_bp.encode())
    st['vendor_props'] = {k: list(v) for k, v in sorted(VENDOR_PROPS.items())}

    # 6. permissions
    levels = perm_levels()
    cfg = privapp_config()
    privadd = {}  # partition -> pkg -> perms
    removed_paths = {x['path'] for x in lst if x['verdict'] == 'SAFE TO REMOVE'}
    src_of = {a['path']: os.path.join(APKS, a['asset']) for a in apps}
    src_of[SETUP_PATH] = setup_src
    paths = sorted((set(found) - removed_paths) | set(src_of))
    for p in paths:
        if '/priv-app/' not in p: continue
        pkg, perms = manifest(src_of.get(p) or host(p))
        part = partition_of(p)
        allowed, denied = cfg.get(part, {}).get(pkg, (set(), set()))
        need = [x for x in perms if x in levels and is_priv(levels[x]) and x not in allowed and x not in denied]
        if need: privadd.setdefault(part, {})[pkg] = need
    for part, pk in sorted(privadd.items()):
        body = ''.join('    <privapp-permissions package=%s>\n%s    </privapp-permissions>\n' % (
            quoteattr(pkg), ''.join('        <permission name=%s/>\n' % quoteattr(x) for x in perms)) for pkg, perms in sorted(pk.items()))
        newfile(PERM_DIR[part] + '/privapp-permissions-shomer.xml',
                ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Shomer ROM: privileged permissions (ro.control_privapp_permissions=enforce) -->\n<permissions>\n%s</permissions>\n' % body).encode())
    defperm = {}
    for pkg, a in sorted(newpk.items()):
        d = [x for x in a['perms'] if x in levels and is_dangerous(levels[x])]
        if d: defperm[pkg] = d
    body = ''.join('    <exception package=%s>\n%s    </exception>\n' % (
        quoteattr(pkg), ''.join('        <permission name=%s fixed="true" whitelisted="true"/>\n' % quoteattr(x) for x in perms)) for pkg, perms in defperm.items())
    newfile('/system/etc/default-permissions/default-permissions-shomer.xml',
            ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Shomer ROM: runtime permissions granted at first boot, fixed (no prompts) -->\n<exceptions>\n%s</exceptions>\n' % body).encode())
    newfile('/system/etc/sysconfig/shomer.xml', ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Shomer ROM: battery optimization off -->\n<config>\n%s</config>\n' % ''.join(
        '    <allow-in-power-save package="%s"/>\n' % p for p in POWER_SAVE)).encode())
    feat = '/system/etc/permissions/android.software.activities_on_secondary_displays.xml'
    if not os.path.exists(host(feat)):
        newfile(feat, b'<?xml version="1.0" encoding="utf-8"?>\n<!-- Needed by AARE (apps on its virtual display) -->\n<permissions>\n    <feature name="android.software.activities_on_secondary_displays" />\n</permissions>\n')
    for p in sorted(EARLY): newfile(p, early_data(p), LABEL)
    appops = {pkg: [x for x in a['perms'] if x in levels and is_appop(levels[x])] for pkg, a in newpk.items()}

    # 7. mac_permissions: one production signer; packages that were platform/media signed keep that seinfo
    prod_der = cert_der(os.path.join(APKS, [a for a in apps if a['pkg'] == 'com.shomer.aare'][0]['asset']))
    if hashlib.sha256(prod_der).hexdigest() != PROD_SHA: die('prod cert')
    seinfo_pkgs = {}
    for p, v in stock.items():
        if v['pkg'] in removed_pkgs or by_path[p]['verdict'] == 'SAFE TO REMOVE': continue
        si = seinfo_of_cert.get(v['cert'] or '')
        if si and si != 'default': seinfo_pkgs[v['pkg']] = si
    # replaced apps get a new package name: only systemui keeps its name (and its platform seinfo)
    for x in lst:
        if x['verdict'] == 'REPLACE WITH' and x['pkg'] != 'com.android.systemui': seinfo_pkgs.pop(x['pkg'], None)
    inner = ''.join('<package name=%s><seinfo value=%s/></package>' % (quoteattr(k), quoteattr(v)) for k, v in sorted(seinfo_pkgs.items()))
    plat = '<?xml version="1.0" encoding="iso-8859-1"?><!-- Shomer ROM: one production signer, per-package seinfo as in stock --><policy><signer signature="%s">%s</signer></policy>\n' % (prod_der.hex(), inner)
    overwrite(PLAT_MAC, plat.encode())
    overwrite(VENDOR_MAC, b'<?xml version="1.0" encoding="iso-8859-1"?><!-- Shomer ROM: production signer is in plat_mac_permissions.xml --><policy/>\n')
    st['seinfo'] = seinfo_pkgs
    # 8. otacerts: production cert instead of TCL's
    pem = '-----BEGIN CERTIFICATE-----\n' + '\n'.join(re.findall('.{1,64}', base64.b64encode(prod_der).decode())) + '\n-----END CERTIFICATE-----\n'
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w', zipfile.ZIP_DEFLATED) as z:
        zi = zipfile.ZipInfo('shomer-release.x509.pem', (2008, 1, 1, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(zi, pem)
    overwrite(OTACERTS, bio.getvalue())

    st['apps'] = {k: {kk: v[kk] for kk in ('path', 'repo', 'tag', 'asset', 'libs')} for k, v in newpk.items()}
    st['privapp'] = privadd; st['defperm'] = defperm; st['appops'] = {k: v for k, v in appops.items() if v}
    st['maxsdk_skipped'] = {k: v for k, v in sorted(maxsdk_skipped.items()) if k in newpk}
    st['removed'] = [x['path'] for x in lst if x['verdict'] == 'SAFE TO REMOVE']
    st['replaced'] = {a['replaces']: a['pkg'] for a in apps if 'replaces' in a}
    if not DRY: save_state(st)
    else: print(json.dumps({k: st[k] for k in ('privapp', 'defperm', 'appops', 'seinfo', 'bootanim', 'shutanim', 'keymap', 'vendor_props', 'maxsdk_skipped')}, indent=1))

def phase_sign():
    st = load_state()
    apks = all_apks()
    ks, kp = E['KS'], E['KSPASS']
    tmpd = os.path.join(W, 'sign'); os.makedirs(tmpd, exist_ok=True)
    def one(i_p):
        i, p = i_p
        hp = host(p)
        if p in NO_RESIGN:
            return p, 'kept', hashlib.sha256(cert_der(hp)).hexdigest()
        a, b = os.path.join(tmpd, '%d.a.apk' % i), os.path.join(tmpd, '%d.b.apk' % i)
        run(os.path.join(BT, 'zipalign'), '-f', '-p', '4', hp, a, stdout=subprocess.DEVNULL)
        r = subprocess.run([os.path.join(BT, 'apksigner'), 'sign', '--ks', ks, '--ks-type', 'PKCS12', '--ks-pass', 'file:' + kp,
                            '--v1-signing-enabled', 'true', '--v2-signing-enabled', 'true', '--v3-signing-enabled', 'true',
                            '--v4-signing-enabled', 'false', '--out', b, a], capture_output=True, text=True)
        if r.returncode: return p, 'SIGN FAILED: ' + (r.stderr or r.stdout)[-400:], None
        with open(b, 'rb') as f: data = f.read()
        with open(hp, 'r+b') as f: f.truncate(0); f.seek(0); f.write(data)
        os.unlink(a); os.unlink(b)
        return p, 'signed', None
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, enumerate(apks)))
    bad = [r for r in res if r[1].startswith('SIGN FAILED')]
    for r in bad: log(r[0], r[1])
    if bad: die('%d APKs failed to sign' % len(bad))
    log('signed', sum(1 for r in res if r[1] == 'signed'), 'kept', sum(1 for r in res if r[1] == 'kept'))
    touch_app_dirs(st)
    st['signed'] = [r[0] for r in res if r[1] == 'signed']
    save_state(st)

def signer(p):
    """apksigner verify + first signer cert of the APK at android path p -> (path, returncode, cert sha or mismatch, output tail)."""
    r = subprocess.run([os.path.join(BT, 'apksigner'), 'verify', '--print-certs', host(p)], capture_output=True, text=True)
    # apksigner's wording differs between build-tools versions; take every printed cert digest,
    # and read the first signer cert from the signing block too; they must agree
    found = set(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})', r.stdout))
    try: own = hashlib.sha256(cert_der(host(p))).hexdigest()
    except Exception: own = None
    # the 2 Verizon APKs keep their stock v1 signature, which has two signers (APNAPIKE + SSO)
    if p in NO_RESIGN and own and (not found or own in found): sha = own
    elif own and (not found or found == {own}): sha = own
    elif len(found) == 1 and not own: sha = found.pop()
    else: sha = 'mismatch(%s|%s)' % (','.join(sorted(found)), own)
    return p, r.returncode, sha, (r.stderr or r.stdout)[-300:]

def phase_check():
    st = load_state()
    apks = all_apks()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(signer, apks))
    errs = []
    for p, rc, sha, out in res:
        if rc: errs.append('%s: apksigner verify failed: %s' % (p, out)); continue
        if p in NO_RESIGN:
            if not (sha or '').startswith(VERIZON_SHA): errs.append('%s: expected the Verizon signer' % p)
        elif sha != PROD_SHA: errs.append('%s: signer %s is not the production key' % (p, sha))
    # no TCL (or other stock) certificate left in signers or in config files
    tcl = [bytes.fromhex(c) for c in st['tcl_certs']]
    needles = [c.hex().encode() for c in tcl] + [c.hex().upper().encode() for c in tcl]
    for part, r in R.items():
        for d, dirs, files in os.walk(r):
            for f in files:
                hp = os.path.join(d, f)
                if os.path.islink(hp) or not f.endswith(('.xml', '.zip', '.pem', '.x509', '.cer', '.der')): continue
                if f.endswith('.zip') and android(hp) != OTACERTS: continue
                data = open(hp, 'rb').read()
                if any(n in data for n in needles) or any(c in data for c in tcl): errs.append('stock signing cert still in ' + android(hp))
    with zipfile.ZipFile(host(OTACERTS)) as z:
        for n in z.namelist():
            b64 = re.sub(rb'-----[^-]+-----|\s', b'', z.read(n))
            if hashlib.sha256(base64.b64decode(b64)).hexdigest() != PROD_SHA: errs.append('otacerts: %s is not the production cert' % n)
    if errs:
        for e in errs: log('CHECK FAILED', e)
        die('%d checks failed: nothing will be committed' % len(errs))
    log('apksigner verify OK for', len(res), 'APKs; production signer on all but the 2 Verizon APKs; no stock certificate left')
    st['verified'] = len(res)
    save_state(st)

def phase_pack():
    st = load_state()
    OUT = E['OUT']
    os.makedirs(OUT, exist_ok=True)
    for p in ('product', 'vendor', 'system'):
        run('sync'); run('umount', os.path.join(W, 'mnt', p))
        img = os.path.join(W, 'img', p + '.img')
        r = subprocess.run(['e2fsck', '-fn', img], capture_output=True, text=True)
        if r.returncode: die('%s e2fsck -fn failed: %s' % (p, r.stdout[-800:]))
        log(p, 'e2fsck -fn clean:', r.stdout.strip().splitlines()[-1])
        # Zero the free blocks (deleted apps' old data) so super.gz compresses like stock.
        run('zerofree', img)
        r = subprocess.run(['e2fsck', '-fn', img], capture_output=True, text=True)
        if r.returncode: die('%s e2fsck -fn failed after zerofree: %s' % (p, r.stdout[-800:]))
        log(p, 'e2fsck -fn clean after zerofree:', r.stdout.strip().splitlines()[-1])
        h = subprocess.run(['dumpe2fs', '-h', img], capture_output=True, text=True).stdout
        g = lambda k: int(re.search(r'^%s:\s+(\d+)' % k, h, re.M).group(1))
        bs, bc, fb = g('Block size'), g('Block count'), g('Free blocks')
        st.setdefault('fs', {})[p] = {'used': (bc - fb) * bs, 'fs': bc * bs, 'free': fb * bs}
        log(p, 'data %d bytes used of %d-byte filesystem (%d free, zeroed)' % ((bc - fb) * bs, bc * bs, fb * bs))
        if os.path.getsize(img) != st['parts'][p]['size']: die('image size changed')
        with open(img, 'rb') as f, open(os.path.join(W, 'super.img'), 'r+b') as o:
            o.seek(st['parts'][p]['offset'])
            while True:
                b = f.read(1 << 22)
                if not b: break
                o.write(b)
        os.unlink(img)
    run('python3', E['AVBTOOL'], 'make_vbmeta_image', '--flags', '2', '--padding_size', '4096', '--output', os.path.join(OUT, 'vbmeta.img'))
    st['super_sha256'] = sha256_file(os.path.join(W, 'super.img'))
    run('sh', '-c', 'pigz -6 -n -c "%s/super.img" > "%s/super.gz" && rm -f "%s/super.img"' % (W, W, W))
    st['super_gz_sha256'] = sha256_file(os.path.join(W, 'super.gz'))
    st['super_gz_bytes'] = os.path.getsize(os.path.join(W, 'super.gz'))
    run('split', '-b', '95m', '-d', '-a', '3', os.path.join(W, 'super.gz'), os.path.join(OUT, 'super.gz.part-'))
    save_state(st)

SPECIAL = {
    'com.shomer.store': 'Device owner (Store admin com.shomer.store/.core.AdminReceiver), set by ShomerSetup at first boot before setup is finished.',
    'com.shomer.phone': 'Device admin (ScreenOffAdminReceiver) turned on by ShomerSetup; default Phone app (config_defaultDialer overlay; its in-call service is named com.android.incallui.InCallServiceImpl, the class stock Telecom binds for the system dialer); call screening app (config_defaultCallScreening overlay, and the CALL_SCREENING role from ShomerSetup); Do Not Disturb access (config_defaultDndAccessPackages overlay).',
    'com.shomer.gallery': 'System gallery (config_systemGallery overlay: SYSTEM_GALLERY role); app ops write_media_images and write_media_video allowed by ShomerSetup, so it can edit and delete photos and videos without a prompt.',
    'com.shomer.recorder': 'App op project_media allowed by ShomerSetup (no screen-capture prompt).',
    'com.shomer.settings': 'The Settings app (privileged, /system/priv-app/ShomerSettings). ShomerSetup turns off the stock Settings launcher entry (com.android.settings.Settings); the stock app stays for system dialogs.',
    'com.shomer.messages': 'Default SMS app (config_defaultSms overlay).',
    'com.shomer.launcher': 'Home app (replaces Launcher3); notification access and Do Not Disturb access by default (overlay: config_defaultListenerAccessPackages, config_defaultDndAccessPackages).',
    'com.shomer.keyboard': 'Turned on and made the default keyboard by ShomerSetup.',
    'com.shomer.aare': 'Global setting force_resizable_activities=1 (written during the first start by the init service shomer_early_settings, /system/etc/shomer-early-settings.sh; ShomerSetup also sets it) and feature android.software.activities_on_secondary_displays.',
    'com.shomer.romsetup': 'The ROM helper itself (setup-app/): WRITE_SECURE_SETTINGS, app-op, device-admin, role and component-state rights. At every boot it also turns off the launcher entries of com.mediatek.gnss.nonframeworklbs/.MainActivity and com.android.settings/.Settings.',
}

def phase_docs():
    st = load_state()
    OUT = E['OUT']
    parts = sorted(n for n in os.listdir(OUT) if n.startswith('super.gz.part-'))
    files = parts + ['vbmeta.img']
    with open(os.path.join(OUT, 'SHA256SUMS'), 'w') as f:
        for n in files: f.write('%s  %s\n' % (sha256_file(os.path.join(OUT, n)), n))
    L = []
    a = L.append
    a('# Shomer v2 ROM: TCL Flip 2 T408DL (stock KEKA)\n')
    a('Built by `.github/workflows/build-rom.yml` (run %s, %s), from the stock super in release `stock-keka` (SHA-256 `%s`).\n' % (E.get('RUN_URL', '-'), E.get('BUILD_DATE', '-'), SUPER_GZ_SHA))
    a('## Files\n')
    a('- `super.gz.part-000` ... `%s`: the new `super` (gzip), split under 100 MB. Join: `cat super.gz.part-* > super.gz`.' % parts[-1])
    a('- `super.gz`: %d bytes, SHA-256 `%s`. Raw `super` (2147483648 bytes) SHA-256 `%s`.' % (st['super_gz_bytes'], st['super_gz_sha256'], st['super_sha256']))
    for p in ('system', 'vendor', 'product'):
        if p in st.get('fs', {}):
            f = st['fs'][p]; a('- `%s`: %d bytes of data used in a %d-byte ext4 filesystem; the %d free bytes were zeroed (zerofree) so they compress away.' % (p, f['used'], f['fs'], f['free']))
    a('- `vbmeta.img`: empty vbmeta with verification turned off (avbtool `--flags 2`). The system, vendor and product images were changed, so the stock verity data no longer matches them.')
    a('- `SHA256SUMS`: checksums of the parts and vbmeta.img (`sha256sum -c SHA256SUMS`).')
    a('- This build\'s release has two files: `super.raw.gz` (the same bytes as `super.gz`: one gzip of the raw `super`) and `SHA256SUMS` (SHA-256 of `super.raw.gz` and of the raw `super.img`). `vbmeta.img` is here on main.\n')
    a('## Flashing\n')
    a('Needs an unlocked bootloader. The signing keys changed, so user data must be wiped (factory reset).\n')
    a('```\ncat super.gz.part-* | gunzip > super.img\nfastboot flash vbmeta vbmeta.img\nfastboot flash super super.img\nfastboot -w\nfastboot reboot\n```\n')
    a('Not yet tested on a phone.\n')
    a('## What changed\n')
    if st.get('cover_brightness'):
        c = st['cover_brightness']
        a('- Independent outer brightness: exact KEKA display-service replacement %s (SHA-256 %s), with only its two stale preopt files removed. Settings and SystemUI are paired; physical verification still required.' % (c['path'], c['sha256']))
    a('- Partition layout is unchanged: system, vendor and product were edited in place (ext4, loop mount) and written back at their stock offsets. Every stock file keeps its owner, mode and SELinux label; new files are root:root, 0644 (dirs 0755), `u:object_r:system_file:s0`.')
    a('- Removed (%d):' % len(st['removed']))
    for p in st['removed']: a('  - `%s`' % p)
    a('- Replaced (%d), same path, old `oat/` removed:' % len(st['replaced']))
    for p, k in sorted(st['replaced'].items()): a('  - `%s` -> `%s` (%s %s)' % (p, k, st['apps'][k]['repo'], st['apps'][k]['tag']))
    a('- Added:')
    for k, v in sorted(st['apps'].items()):
        if v['path'] not in st['replaced']: a('  - `%s` (`%s`, %s %s)' % (v['path'], k, v['repo'], v['tag']))
    a('  - `%s` (framework defaults overlay, overlay/)' % OVERLAY_PATH)
    for k, v in sorted(st['apps'].items()):
        if v['libs']: a('  - native libraries of `%s` in `%s/lib/arm/` (%d files)' % (k, os.path.dirname(v['path']), len(v['libs'])))
    ba = st['bootanim']
    a('- Boot animation `%s` replaced with the approved one (release `bootanim`, %d bytes, SHA-256 `%s`, desc.txt `%s`).' % (BOOTANIM_PATH, ba['bytes'], ba['sha256'], ba['desc']))
    if 'shutanim' in st:
        sa = st['shutanim']
        a('- Power-off animation `%s` (Tracfone\'s in stock) replaced with the Shomer one (`media/shutdownanimation.zip`, %d bytes, SHA-256 `%s`, desc.txt `%s`, %.2f s, no sound).' % (SHUTANIM_PATH, sa['bytes'], sa['sha256'], sa['desc'], sa['seconds']))
    a('- `%s` now holds the production certificate instead of TCL\'s.' % OTACERTS)
    if 'keymap' in st:
        a('- Keypad layout `%s`: %s; every other line is as in stock.' % (KEYLAYOUT, '; '.join(
            'key %s %s -> %s' % (k, v[0], v[1]) for k, v in sorted(st['keymap'].items(), key=lambda kv: int(kv[0])))))
    if 'vendor_props' in st:
        a('- `%s`: %s, so apps can be installed and updated after boot (TCL\'s stock install lock is off; the framework overlay also sets `def_allow_install_app` true and ShomerSetup sets the system setting `install_enable` to 0). Every other line is as in stock.' % (VENDOR_PROP, '; '.join(
            '`%s` %s -> %s' % (k, v[0], v[1]) for k, v in sorted(st['vendor_props'].items()))))
    a('')
    a('## Signing\n')
    a('- Every APK (%d, including framework-res.apk, mediatek-res and the flattened APEX apps) was zipaligned and signed v1+v2+v3 with the Shomer production key (cert SHA-256 `%s`).' % (len(st['signed']), PROD_SHA))
    a('- Not re-signed (they must keep Verizon\'s signature): `%s`.' % '`, `'.join(sorted(NO_RESIGN)))
    a('- `plat_mac_permissions.xml`: one production signer; packages that were platform- or media-signed in stock keep seinfo `platform` / `media` (%d packages). `vendor_mac_permissions.xml` is empty (the signer would otherwise be listed twice).' % len(st['seinfo']))
    a('- Checked before commit: `apksigner verify` on all %d APKs, signer is the production key on all but the 2 Verizon APKs, no stock TCL certificate left in any XML or otacerts, `e2fsck -fn` clean on all three images.\n' % st['verified'])
    a('## Permissions: what each app was given, and how\n')
    a('No prompts: everything below is granted by the system at first boot.\n')
    a('- **Privileged permissions**: `privapp-permissions-shomer.xml` in each partition\'s `etc/permissions` (the phone enforces this list: `ro.control_privapp_permissions=enforce`).')
    a('- **Runtime (dangerous) permissions**: `/system/etc/default-permissions/default-permissions-shomer.xml`, `fixed="true"` (granted, user is never asked) and `whitelisted="true"` (restricted ones like SMS and call log).')
    a('- **Signature permissions**: all Shomer apps are signed with the production key, which is now the platform key, so they hold every signature permission they ask for.')
    a('- **Special access** (app ops like display over other apps, all-files access, modify system settings, usage access, install unknown apps): set to allowed by ShomerSetup (`com.shomer.romsetup`, a small privileged app in `/system/priv-app/ShomerSetup`) at every boot for each app that asks, again after an app update. A choice the user makes later is kept.')
    a('- **Battery optimization off** (`/system/etc/sysconfig/shomer.xml`): %s.\n' % ', '.join(POWER_SAVE))
    pk = sorted(set(st['apps']) | {k for d in st['privapp'].values() for k in d})
    for k in pk:
        a('### `%s`\n' % k)
        for part, d in sorted(st['privapp'].items()):
            if k in d: a('- Privileged (%s): %s' % (PERM_DIR[part] + '/privapp-permissions-shomer.xml', ', '.join(x.split('.')[-1] for x in d[k])))
        if k in st['defperm']: a('- Runtime, fixed: %s' % ', '.join(x.split('.')[-1] for x in st['defperm'][k]))
        if k in st['appops']: a('- Special access (app ops, ShomerSetup): %s' % ', '.join(x.split('.')[-1] for x in st['appops'][k]))
        if k in SPECIAL: a('- ' + SPECIAL[k])
        if k in st['seinfo']: a('- SELinux seinfo: %s' % st['seinfo'][k])
        a('')
    if st.get('maxsdk_skipped'):
        a('Not granted because Android 11 ignores them (maxSdkVersion below 30): %s.\n' % '; '.join(
            '`%s` %s' % (k, ', '.join(x.split('.')[-1] for x in v)) for k, v in sorted(st['maxsdk_skipped'].items())))
    a('Stock apps that were kept keep their stock grants. Apps installed later from the Store get their special access from ShomerSetup when they are installed.\n')
    open(os.path.join(OUT, 'BUILD.md'), 'w').write('\n'.join(L))
    log('BUILD.md and SHA256SUMS written')

def main():
    ph = sys.argv[1]
    {'extract': phase_extract, 'edit': phase_edit, 'sign': phase_sign, 'check': phase_check, 'pack': phase_pack, 'docs': phase_docs}[ph]()

if __name__ == '__main__':
    main()
