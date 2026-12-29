#!/usr/bin/env python3
"""Static checks of the finished image. build-rom.yml runs this after "sign" and "check" and before "pack";
any FAIL stops the build, so nothing is committed or released.

Checks:
  apps         every apps.json app is at its path, is the package apps.json names, is signed with the
               production key, and its versionName is the version in its apps.json asset name
  folder times every apps.json app's folder has the time of this build, so a phone flashed without a wipe reads the app again
  settings     Shomer Settings is in the image
  overlay      the framework defaults overlay has the expected values
  install lock /vendor/build.prop differs from stock in exactly the build.py VENDOR_PROPS lines, and the
               overlay sets def_allow_install_app true (TCL's lock on installs after boot is off)
  launcher     every MAIN/LAUNCHER activity and activity-alias in the image belongs to a Shomer app, is in KEEP_LAUNCHER,
               or is turned off by ShomerSetup (BootReceiver.DISABLE)
  menubar      the dex of every Shomer app with an activity has "removeMenuBar" and "android.widget.MenuBar"
               (the TCL bottom-bar fix)
  labels       app names shown in the launcher
  power-off    shutdownanimation.zip is the Shomer one, plays before the screen goes dark, keeps the stock owner, mode and
               SELinux label, and no other shutdownanimation.zip in the image would be played instead
  early        the init service that turns on force_resizable_activities during the first start is there with its script
               (bytes, owner, mode, SELinux label), nothing else in the image uses its name, and what it needs is there
  keymap       matrix-keypad.kl differs from stock in exactly the build.py KEYMAP lines
  messaging key  exactly one MAIN + APP_EMAIL activity in the image, in Shomer Messages (others only if in DISABLE)
  telecom      the phone app's in-call service is the class stock Telecom binds (incall_default_class)
  grants       every dangerous permission a Shomer app asks for is in default-permissions, every privileged
               one (priv-app) in privapp-permissions, and every app with app-op permissions is in ShomerSetup's list

Environment: W and BT as for build.py. DRY=<stock tree root> runs the checks on a stock tree (for trying
the script; many checks fail there, as they should).
"""
import hashlib, json, os, re, subprocess, sys, zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build as B

AAPT2 = os.path.join(B.BT, 'aapt2')
ANDROID_NS = 'http://schemas.android.com/apk/res/android'
SETUP_SRC = os.path.join(HERE, '..', 'setup-app', 'src', 'com', 'shomer', 'romsetup', 'BootReceiver.java')
SETTINGS_PKG = 'com.shomer.settings'
PHONE_PKG = 'com.shomer.phone'
TELECOM_PKG = 'com.android.server.telecom'
INCALL_CLASS = 'com.android.incallui.InCallServiceImpl'  # stock Telecom's incall_default_class
EMAIL_PKG = 'com.shomer.messages'  # the messaging key (ENVELOPE) opens the APP_EMAIL app
# Stock launcher entries kept as on the stock phone (list.json verdict KEEP), reviewed:
KEEP_LAUNCHER = {
    # Wireless emergency alerts (FPWea): the list of past alerts; alerts themselves pop up regardless.
    'com.android.cellbroadcastreceiver/com.android.cellbroadcastreceiver.CellBroadcastListLauncherActivity',
}
BAR_STRINGS = (b'removeMenuBar', b'android.widget.MenuBar')
LABELS = {'com.shomer.camera': 'Camera', 'com.shomer.calendar': 'Calendar', 'com.shomer.files': 'Files',
          'com.shomer.messages': 'Messages', 'com.shomer.store': 'Store', 'com.shomer.aare': 'Car'}
OVERLAY = {'config_defaultDialer': 'com.shomer.phone', 'config_defaultSms': 'com.shomer.messages',
           'config_defaultCallScreening': 'com.shomer.phone', 'config_systemGallery': 'com.shomer.gallery'}
OVERLAY_LISTS = {'config_defaultDndAccessPackages': {'com.shomer.launcher', 'com.shomer.phone'},
                 'config_defaultListenerAccessPackages': {'com.shomer.launcher'}}
DEFPERM_DIRS = ['/system/etc/default-permissions', '/product/etc/default-permissions', '/vendor/etc/default-permissions']

rows = []

def add(status, check, detail=''):
    rows.append((status, check, detail))

# ---------------------------------------------------------------- aapt2 manifest tree
class Node:
    def __init__(self, tag):
        self.tag, self.attrs, self.children = tag, {}, []
    def all(self, *tags):
        for c in self.children:
            if c.tag in tags: yield c
    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()
    def get(self, name, default=None):
        return self.attrs.get(name, default)

def _value(v):
    v = v.strip()
    if v.startswith('"'):
        i = v.find('" (Raw:')
        return v[1:i] if i > 0 else v[1:v.rfind('"')]
    if v in ('true', '(type 0x12)0xffffffff', '(type 0x12)0x1'): return True
    if v in ('false', '(type 0x12)0x0'): return False
    return v

def xmltree(apk):
    """AndroidManifest.xml of apk as a Node tree (root: <manifest>), or None if aapt2 can't read it."""
    r = subprocess.run([AAPT2, 'dump', 'xmltree', '--file', 'AndroidManifest.xml', apk], capture_output=True, text=True)
    if r.returncode: return None
    stack, root = [], None
    for line in r.stdout.splitlines():
        ind = len(line) - len(line.lstrip(' '))
        s = line.strip()
        if s.startswith('E: '):
            n = Node(s[3:].split(' ')[0])
            while stack and stack[-1][0] >= ind: stack.pop()
            if stack: stack[-1][1].children.append(n)
            elif root is None: root = n
            stack.append((ind, n))
        elif s.startswith('A: ') and stack:
            m = re.match(r'A: (?:[^=]*:)?([\w-]+)(?:\(0x[0-9a-f]+\))?=(.*)$', s)
            if m:
                while stack and stack[-1][0] >= ind: stack.pop()
                if stack: stack[-1][1].attrs[m.group(1)] = _value(m.group(2))
    return root

def full_name(pkg, name):
    if not name: return name
    if name.startswith('.'): return pkg + name
    if '.' not in name: return pkg + '.' + name
    return name

def launcher_entries(tree):
    """[(component, enabled)] of MAIN/LAUNCHER activities and activity-aliases."""
    pkg = tree.get('package')
    out = []
    for app in tree.all('application'):
        app_on = app.get('enabled', True) is not False
        for a in app.all('activity', 'activity-alias'):
            for f in a.all('intent-filter'):
                acts = {x.get('name') for x in f.all('action')}
                cats = {x.get('name') for x in f.all('category')}
                if 'android.intent.action.MAIN' in acts and 'android.intent.category.LAUNCHER' in cats:
                    out.append(('%s/%s' % (pkg, full_name(pkg, a.get('name'))), app_on and a.get('enabled', True) is not False))
                    break
    return out

def has_activity(tree):
    return any(True for app in tree.all('application') for _ in app.all('activity', 'activity-alias'))

def dex_has(apk, needles):
    found = set()
    with zipfile.ZipFile(apk) as z:
        for n in z.namelist():
            if re.match(r'^classes\d*\.dex$', n):
                d = z.read(n)
                found |= {x for x in needles if x in d}
    return found

def badging(apk):
    t = subprocess.run([B.AAPT, 'dump', 'badging', apk], capture_output=True, text=True).stdout
    m = re.search(r"^package: name='([^']*)'.*?versionName='([^']*)'", t, re.M)
    lab = re.search(r"^application-label:'([^']*)'", t, re.M) or re.search(r"^application: label='([^']*)'", t, re.M)
    return (m.group(1) if m else None), (m.group(2) if m else None), (lab.group(1) if lab else None)

def string_values(apk, name, typ='string'):
    t = subprocess.run([AAPT2, 'dump', 'resources', apk], capture_output=True, text=True).stdout
    vals, take = [], False
    for line in t.splitlines():
        s = line.strip()
        if s.startswith('resource '):
            take = s.split(' ')[2] == typ + '/' + name
            continue
        if take:
            m = re.match(r'^\(([^)]*)\) "(.*)"$', s) if typ == 'string' else re.match(r'^\(([^)]*)\) (\S+)$', s)
            if m: vals.append(m.group(2))
    return vals

def java_array(src, name):
    m = re.search(r'\b%s\s*=\s*\{(.*?)\};' % re.escape(name), src, re.S)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else None

# ---------------------------------------------------------------- checks
def main():
    apps = json.load(open(os.path.join(HERE, 'apps.json')))['apps']
    for a in apps:
        a['path'] = a.get('replaces') or a.get('install')
    shomer = {a['pkg'] for a in apps if a['pkg'].startswith('com.shomer.')}
    setup_src = open(SETUP_SRC).read()
    disable = java_array(setup_src, 'DISABLE') or []
    setup_apps = set(java_array(setup_src, 'APPS') or [])

    image = B.all_apks()
    with ThreadPoolExecutor(4) as ex:
        trees = dict(zip(image, ex.map(lambda p: xmltree(B.host(p)), image)))
    unreadable = [p for p, t in trees.items() if t is None]
    if unreadable: add('WARN', 'manifests', 'aapt2 could not read %d APKs (skipped in the launcher check): %s' % (len(unreadable), ', '.join(unreadable[:10])))

    # Verify the coordinated cover firmware and exact companion marker contract.
    try:
        B.COVER.verify_installed(B.COVER.load(), B.host, B.getlabel,
                                  B.load_state().get('cover_brightness'))
        for pkg, markers in (('com.android.systemui', (B.COVER.MARKER, B.COVER.KEY)),
                             ('com.shomer.settings', (B.COVER.KEY,))):
            a = next(x for x in apps if x['pkg'] == pkg)
            if not B.COVER.has_markers(B.host(a['path']), markers):
                raise ValueError('installed companion marker missing: ' + pkg)
        add('PASS', 'cover brightness firmware', 'exact patched services.jar; stock preopt removed; compatible companions')
    except (ValueError, OSError, KeyError, StopIteration) as e:
        add('FAIL', 'cover brightness firmware', str(e))

    # apps: path, package, production signer, versionName == asset version
    present = {}
    with ThreadPoolExecutor(4) as ex:
        signers = dict((r[0], r) for r in ex.map(B.signer, [a['path'] for a in apps if os.path.isfile(B.host(a['path']))]))
    for a in apps:
        name = 'app %s' % a['pkg']
        if any(str(a.get(k)) == 'TBD' for k in ('tag', 'asset', 'size', 'sha256')):
            add('FAIL', name, 'apps.json still has TBD'); continue
        hp = B.host(a['path'])
        if not os.path.isfile(hp):
            add('FAIL', name, 'missing at ' + a['path']); continue
        pkg, ver, _ = badging(hp)
        want = re.findall(r'\d+(?:\.\d+)+', a['asset'][:-4] if a['asset'].endswith('.apk') else a['asset'])
        want = want[-1] if want else None
        _, rc, sha, out = signers[a['path']]
        errs = []
        if pkg != a['pkg']: errs.append('package is %s' % pkg)
        if rc: errs.append('apksigner verify failed: ' + out.strip()[-120:])
        elif sha != B.PROD_SHA: errs.append('signer %s is not the production key' % sha)
        if not want: errs.append('no version in asset name ' + a['asset'])
        elif ver != want: errs.append('versionName %s, asset %s is %s' % (ver, a['asset'], want))
        if errs: add('FAIL', name, '; '.join(errs))
        else:
            present[a['pkg']] = a
            add('PASS', name, '%s versionName %s (%s %s), production key' % (a['path'], ver, a['repo'], a['tag']))

    # app folders newer than anything an earlier ROM left in the phone's package cache (build.py touch_app_dirs)
    ad = B.load_state().get('app_dirs') if not B.DRY else None
    if not ad: add('FAIL', 'folder times', 'build.py did not set them')
    else:
        want = {os.path.dirname(a['path']) for a in apps}
        bad = sorted(d for d in want if d not in ad['dirs'] or int(os.stat(B.host(d)).st_mtime) < ad['time'])
        add('FAIL' if bad else 'PASS', 'folder times', ('older than this build: ' + ', '.join(bad)) if bad else '%d app folders carry the time of this build' % len(want))

    # settings
    st = [a for a in apps if a['pkg'] == SETTINGS_PKG]
    if not st: add('FAIL', 'settings', SETTINGS_PKG + ' is not in apps.json')
    elif SETTINGS_PKG not in present: add('FAIL', 'settings', SETTINGS_PKG + ' is not in the image as expected (see its app row)')
    else: add('PASS', 'settings', SETTINGS_PKG + ' at ' + st[0]['path'])

    # overlay
    ov = B.host(B.OVERLAY_PATH)
    if not os.path.isfile(ov): add('FAIL', 'overlay', 'missing ' + B.OVERLAY_PATH)
    else:
        errs = []
        for k, v in OVERLAY.items():
            got = string_values(ov, k)
            if got != [v]: errs.append('%s=%s (want %s)' % (k, got, v))
        for k, v in OVERLAY_LISTS.items():
            got = string_values(ov, k)
            if len(got) != 1 or not v <= set(got[0].split(':')): errs.append('%s=%s (must hold %s)' % (k, got, ','.join(sorted(v))))
        add('FAIL' if errs else 'PASS', 'overlay', '; '.join(errs) or ', '.join('%s=%s' % kv for kv in OVERLAY.items()))

    # install lock: vendor build.prop (only the VENDOR_PROPS lines differ from stock) and the overlay bool
    errs = []
    bp_hp = B.host(B.VENDOR_PROP)
    saved = os.path.join(B.W, 'stock-vendor-build.prop')
    if not os.path.isfile(bp_hp): errs.append('missing ' + B.VENDOR_PROP)
    else:
        got = open(bp_hp, 'rb').read().decode(errors='replace')
        if os.path.isfile(saved):
            want, e2 = B.props_apply(open(saved, 'rb').read().decode(errors='replace'), B.VENDOR_PROPS)
            errs += e2
            if got != want:
                diff = ['line %d: "%s" (want "%s")' % (i + 1, g, w) for i, (g, w) in enumerate(zip(got.split('\n'), want.split('\n'))) if g != w]
                errs.append('differs: ' + '; '.join(diff[:8]))
        else:
            errs.append('no saved stock copy ' + saved)
        for k, (old, new) in B.VENDOR_PROPS.items():
            vals = [l.partition('=')[2].strip() for l in got.split('\n') if l.partition('=')[0].strip() == k]
            if vals != [new]: errs.append('%s=%s (want %s)' % (k, vals, new))
    if os.path.isfile(ov):
        got = string_values(ov, 'def_allow_install_app', 'bool')
        if got != ['true']: errs.append('overlay def_allow_install_app=%s (want true)' % got)
    add('FAIL' if errs else 'PASS', 'install lock', '; '.join(errs) or '%s; overlay def_allow_install_app=true' % ', '.join(
        '%s=%s (stock %s)' % (k, v[1], v[0]) for k, v in sorted(B.VENDOR_PROPS.items())))

    # launcher entries
    setup_hp = B.host(B.SETUP_PATH)
    if not disable: add('FAIL', 'launcher', 'no DISABLE list found in ' + SETUP_SRC)
    elif not os.path.isfile(setup_hp): add('FAIL', 'launcher', 'ShomerSetup missing at ' + B.SETUP_PATH)
    else:
        miss = [c for c in disable if c.encode() not in b''.join(zipfile.ZipFile(setup_hp).read(n) for n in zipfile.ZipFile(setup_hp).namelist() if n.endswith('.dex'))]
        if miss: add('FAIL', 'launcher', 'ShomerSetup in the image does not have DISABLE entries %s (built from other sources?)' % miss)
    entries = []
    for p, t in sorted(trees.items()):
        if t is not None: entries += [(p, c, on) for c, on in launcher_entries(t)]
    bad, off, ours, kept = [], [], [], []
    for p, c, on in entries:
        pkg = c.split('/')[0]
        if not on: continue
        if pkg in shomer: ours.append(c)
        elif c in disable: off.append(c)
        elif c in KEEP_LAUNCHER: kept.append(c)
        else: bad.append('%s (%s)' % (c, p))
    stale = [c for c in disable if c not in {c for _, c, on in entries if on}]
    if bad: add('FAIL', 'launcher', 'not a Shomer app and not turned off by ShomerSetup: ' + '; '.join(bad))
    else: add('PASS', 'launcher', '%d Shomer launcher entries; turned off by ShomerSetup: %s; stock kept: %s' % (len(ours), ', '.join(off) or '-', ', '.join(kept) or '-'))
    if stale: add('WARN', 'launcher', 'ShomerSetup DISABLE entries not found as launcher entries in the image: ' + ', '.join(stale))

    # messaging key: ENVELOPE makes PhoneWindowManager start MAIN + CATEGORY_APP_EMAIL; exactly one handler, Shomer Messages
    email = []
    for p, t in sorted(trees.items()):
        if t is None: continue
        pkg = t.get('package')
        for app in t.all('application'):
            for a in app.all('activity', 'activity-alias'):
                for f in a.all('intent-filter'):
                    if 'android.intent.action.MAIN' in {x.get('name') for x in f.all('action')} and \
                       'android.intent.category.APP_EMAIL' in {x.get('name') for x in f.all('category')}:
                        email.append(('%s/%s' % (pkg, full_name(pkg, a.get('name'))), p)); break
    ours = [c for c, _ in email if c.split('/')[0] == EMAIL_PKG]
    extra = ['%s (%s)' % (c, p) for c, p in email if c.split('/')[0] != EMAIL_PKG and c not in disable]
    off = [c for c, _ in email if c.split('/')[0] != EMAIL_PKG and c in disable]
    if len(ours) == 1 and not extra:
        add('PASS', 'messaging key', 'APP_EMAIL handler: %s%s' % (ours[0], ('; turned off by ShomerSetup: ' + ', '.join(off)) if off else ''))
    else:
        add('FAIL', 'messaging key', '%d APP_EMAIL handlers in %s (want exactly 1)%s' % (
            len(ours), EMAIL_PKG, ('; other handlers: ' + '; '.join(extra)) if extra else ''))

    # TCL MenuBar fix in the dex
    by_pkg_path = {a['pkg']: a['path'] for a in apps}
    for a in apps:
        p = a['path']; t = trees.get(p)
        if t is None or not os.path.isfile(B.host(p)): continue
        if not has_activity(t): add('PASS', 'menubar %s' % a['pkg'], 'no activities'); continue
        got = dex_has(B.host(p), BAR_STRINGS)
        miss = [x.decode() for x in BAR_STRINGS if x not in got]
        if a['pkg'] in shomer:
            add('FAIL' if miss else 'PASS', 'menubar %s' % a['pkg'], ('missing ' + ', '.join(miss)) if miss else 'both strings in dex')
        else:  # the system UI is TCL's own app with Shomer changes, not a Shomer app
            add('WARN' if miss else 'PASS', 'menubar %s' % a['pkg'], ('missing ' + ', '.join(miss) + ' (TCL system UI, not a Shomer app)') if miss else 'both strings in dex')

    # labels
    for pkg, want in sorted(LABELS.items()):
        p = by_pkg_path.get(pkg)
        if not p or not os.path.isfile(B.host(p)): add('FAIL', 'label %s' % pkg, 'app missing'); continue
        got = badging(B.host(p))[2]
        add('PASS' if got == want else 'FAIL', 'label %s' % pkg, '"%s"' % got + ('' if got == want else ' (want "%s")' % want))

    # power-off animation
    errs = []; hp = B.host(B.SHUTANIM_PATH)
    if not os.path.isfile(hp): errs.append('missing ' + B.SHUTANIM_PATH)
    else:
        desc, secs, errs = B.shutanim_check(open(hp, 'rb').read())
        if not B.DRY:
            s = os.stat(hp)
            if (s.st_uid, s.st_gid, s.st_mode & 0o7777) != (0, 0, 0o644): errs.append('owner or mode is not 0:0 0644')
            if B.getlabel(hp) != B.LABEL: errs.append('SELinux label is %s' % B.getlabel(hp))
    for part in ('system', 'product', 'vendor'):
        for d, _, fs in os.walk(B.R[part]):
            for f in fs:
                p = os.path.join(d, f)
                if f == 'shutdownanimation.zip' and p != hp: errs.append('another one: ' + (B.android(p) or p))
    add('FAIL' if errs else 'PASS', 'power-off animation', '; '.join(errs) or '%s, %s, %.2f s' % (B.SHUTANIM_PATH, desc, secs))

    # force_resizable_activities during the first start
    errs = []
    for p in sorted(B.EARLY):
        hp = B.host(p)
        if not os.path.isfile(hp) or os.path.islink(hp): errs.append('missing ' + p); continue
        if open(hp, 'rb').read() != B.early_data(p): errs.append(p + ' is not the file in init/')
        if not B.DRY:
            s = os.stat(hp)
            if (s.st_uid, s.st_gid, s.st_mode & 0o7777) != (0, 0, 0o644): errs.append(p + ': owner or mode is not 0:0 0644')
            if B.getlabel(hp) != B.LABEL: errs.append('%s: SELinux label is %s' % (p, B.getlabel(hp)))
    for p in ['/system/bin/' + x for x in ('sh', 'cmd', 'service', 'log', 'sleep')] + ['/system/priv-app/Shell/Shell.apk']:
        if not os.path.lexists(B.host(p)) and not (B.DRY and p.endswith(('/log', '/sleep'))): errs.append('missing ' + p)  # DRY trees have no symlinks
    zygote = False
    for part, d in (('system', 'system/etc/init'), ('system', 'system/system_ext/etc/init'), ('product', 'etc/init'), ('vendor', 'etc/init')):
        for dd, _, fs in os.walk(os.path.join(B.R[part], d)):
            for f in fs:
                p = os.path.join(dd, f)
                if os.path.islink(p) or p == B.host('/system/etc/init/shomer-early-settings.rc'): continue
                t = open(p, 'rb').read()
                if b'shomer_early_settings' in t: errs.append('service name also in ' + (B.android(p) or p))
                if f == 'init.rc' and re.search(rb'(?m)^\s*trigger zygote-start\s*$', t): zygote = True
    if not zygote: errs.append('init.rc never triggers zygote-start')
    add('FAIL' if errs else 'PASS', 'early settings', '; '.join(errs) or 'force_resizable_activities=1 is written during the first start (%s)' % ', '.join(sorted(B.EARLY)))

    # keymap
    errs = []
    for o in B.KEYLAYOUT_OVERRIDES:
        if os.path.lexists(B.host(o)): errs.append(o + ' exists and overrides it')
    kl_hp = B.host(B.KEYLAYOUT)
    saved = os.path.join(B.W, 'stock-' + os.path.basename(B.KEYLAYOUT))
    stock = open(saved, 'rb').read() if os.path.isfile(saved) else (open(kl_hp, 'rb').read() if os.path.isfile(kl_hp) else None)
    if stock is None or not os.path.isfile(kl_hp): errs.append('missing ' + B.KEYLAYOUT)
    else:
        if hashlib.sha256(stock).hexdigest() != B.KEYLAYOUT_STOCK_SHA: errs.append('saved stock copy is not the stock file')
        want, e2 = B.keymap_apply(stock.decode())
        errs += e2
        got = open(kl_hp, 'rb').read().decode(errors='replace')
        if got != want:
            gl, wl, sl = got.split('\n'), want.split('\n'), stock.decode().split('\n')
            diff = ['line %d: "%s" (want "%s")' % (i + 1, g, w) for i, (g, w) in enumerate(zip(gl, wl)) if g != w]
            if len(gl) != len(wl): diff.append('%d lines (want %d)' % (len(gl), len(wl)))
            errs.append('differs: ' + '; '.join(diff[:8]))
    changed = ', '.join('key %d %s' % (k, v[1]) for k, v in sorted(B.KEYMAP.items()))
    add('FAIL' if errs else 'PASS', 'keymap', '; '.join(errs) or '%s; every other line as in stock' % changed)

    # telecom: the phone's in-call service is the class Telecom binds for the system dialer
    errs = []
    pt = trees.get(by_pkg_path.get(PHONE_PKG))
    if pt is None: errs.append('phone app missing')
    else:
        svc = [s for app in pt.all('application') for s in app.all('service') if full_name(PHONE_PKG, s.get('name')) == INCALL_CLASS]
        if len(svc) != 1: errs.append('%d <service> named %s in %s' % (len(svc), INCALL_CLASS, PHONE_PKG))
        else:
            s = svc[0]
            if s.get('permission') != 'android.permission.BIND_INCALL_SERVICE': errs.append('service permission is %s' % s.get('permission'))
            if not any(m.get('name') == 'android.telecom.IN_CALL_SERVICE_UI' and m.get('value') is True for m in s.all('meta-data')):
                errs.append('no meta-data android.telecom.IN_CALL_SERVICE_UI=true')
            if not any(x.get('name') == 'android.telecom.InCallService' for f in s.all('intent-filter') for x in f.all('action')):
                errs.append('no intent-filter action android.telecom.InCallService')
            if s.get('enabled', True) is False: errs.append('service is disabled')
    tel = [p for p, t in trees.items() if t is not None and t.get('package') == TELECOM_PKG]
    if tel:
        vals = string_values(B.host(tel[0]), 'incall_default_class')
        if not vals or any(v != INCALL_CLASS for v in vals): errs.append('%s incall_default_class = %s (want %s)' % (tel[0], vals, INCALL_CLASS))
        tel_note = '%s incall_default_class = %s' % (tel[0], INCALL_CLASS)
    else: tel_note = 'stock Telecom not in the image'
    over = [p for p, t in trees.items() if t is not None for o in t.all('overlay') if o.get('targetPackage') == TELECOM_PKG]
    if over: add('WARN', 'telecom', 'overlays target Telecom: ' + ', '.join(over))
    add('FAIL' if errs else 'PASS', 'telecom', '; '.join(errs) or '%s declares %s (BIND_INCALL_SERVICE, IN_CALL_SERVICE_UI); %s' % (PHONE_PKG, INCALL_CLASS, tel_note))

    # grants
    levels = B.perm_levels()
    cfg = B.privapp_config()
    granted = {}
    for d in DEFPERM_DIRS:
        hd = B.host(d)
        if not os.path.isdir(hd): continue
        for n in sorted(os.listdir(hd)):
            if not n.endswith('.xml'): continue
            txt = re.sub(r'<!--.*?-->', '', open(os.path.join(hd, n), encoding='utf-8', errors='replace').read(), flags=re.S)
            for m in re.finditer(r'<exception\s+package="([^"]+)"[^>]*>(.*?)</exception>', txt, re.S):
                granted.setdefault(m.group(1), set()).update(re.findall(r'<permission\s+name="([^"]+)"', m.group(2)))
    checked = [(a['pkg'], a['path']) for a in apps if a['pkg'] in present] + [('com.shomer.romsetup', B.SETUP_PATH)]
    for pkg, p in checked:
        hp = B.host(p)
        if not os.path.isfile(hp): add('FAIL', 'grants %s' % pkg, 'missing ' + p); continue
        _, perms = B.manifest(hp)
        dang = [x for x in perms if x in levels and B.is_dangerous(levels[x])]
        priv = [x for x in perms if x in levels and B.is_priv(levels[x])]
        ops = [x for x in perms if x in levels and B.is_appop(levels[x])]
        errs = []
        miss = [x for x in dang if x not in granted.get(pkg, set())]
        if miss: errs.append('dangerous not in default-permissions: ' + ', '.join(miss))
        if '/priv-app/' in p:
            allowed, denied = cfg.get(B.partition_of(p), {}).get(pkg, (set(), set()))
            miss = [x for x in priv if x not in allowed and x not in denied]
            if miss: errs.append('privileged not in privapp-permissions (%s): %s' % (B.partition_of(p), ', '.join(miss)))
            dn = [x for x in priv if x in denied]
            if dn: errs.append('privileged but denied: ' + ', '.join(dn))
        if ops and pkg != 'com.shomer.romsetup' and pkg not in setup_apps:
            errs.append('asks for app-op permissions (%s) but is not in ShomerSetup APPS' % ', '.join(x.split('.')[-1] for x in ops))
        add('FAIL' if errs else 'PASS', 'grants %s' % pkg, '; '.join(errs) or '%d dangerous granted, %d privileged %s, %d app-op' % (
            len(dang), len(priv), 'allowed' if '/priv-app/' in p else '(not priv-app: signature only)', len(ops)))

    # table
    w = max(len(r[1]) for r in rows)
    print('%-4s  %-*s  %s' % ('', w, 'check', 'detail'))
    for s, c, d in rows: print('%-4s  %-*s  %s' % (s, w, c, d))
    nf = sum(1 for r in rows if r[0] == 'FAIL')
    print('\n%d checks: %d PASS, %d WARN, %d FAIL' % (len(rows), sum(1 for r in rows if r[0] == 'PASS'), sum(1 for r in rows if r[0] == 'WARN'), nf))
    summ = os.environ.get('GITHUB_STEP_SUMMARY')
    if summ:
        with open(summ, 'a') as f:
            f.write('### Image check: %s\n\n| | check | detail |\n|---|---|---|\n' % ('FAIL' if nf else 'PASS'))
            for s, c, d in rows: f.write('| %s | %s | %s |\n' % (s, c, d.replace('|', '\\|')))
    if nf:
        print('::error::image check: %d FAIL' % nf)
        sys.exit(1)

if __name__ == '__main__':
    main()
