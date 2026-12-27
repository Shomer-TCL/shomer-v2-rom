#!/usr/bin/env python3
"""Screenshots of apps on the API 30 emulator, run by .github/workflows/screenshots.yml inside the emulator runner.

screenshots.py <dir with the APKs> <out dir>

Sets the screen to 240x320 at density 120, installs every APK in the dir and gives the apps what the ROM gives
them (every requested runtime permission, the special-access app ops, the Phone/SMS/call-screening/gallery roles,
DND access, and com.shomer.launcher as Home), then for each app with a launcher activity: launch, screenshot;
SOFT_LEFT, screenshot; launch again; SOFT_RIGHT, screenshot; DPAD_DOWN twice, screenshot.
PNGs are <app>-<n>-<step>.png. When a permission dialog has the focus after a step, `dumpsys window`
goes to <app>-<n>-<step>-window.txt. A summary is written to <out dir>/summary.txt.
"""
import os, subprocess, sys, time

PERM_UI = ('com.google.android.permissioncontroller', 'com.android.permissioncontroller')
KEY = {'SOFT_LEFT': 1, 'SOFT_RIGHT': 2, 'BACK': 4, 'DPAD_DOWN': 20, 'HOME': 3}
AAPT = os.path.join(os.environ.get('BT', ''), 'aapt')

def adb(*a, timeout=60, binary=False):
    try: r = subprocess.run(['adb'] + list(a), capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print('adb %s: timed out after %d s' % (' '.join(a)[:80], timeout), flush=True)
        return b'' if binary else ''
    return r.stdout if binary else r.stdout.decode(errors='replace') + r.stderr.decode(errors='replace')

def sh(cmd, **kw):
    return adb('shell', cmd, **kw)

def key(name):
    sh('input keyevent %d' % KEY[name]); time.sleep(1.5)

def package_of(apk):
    t = subprocess.run([AAPT, 'dump', 'badging', apk], capture_output=True, text=True).stdout
    for line in t.splitlines():
        if line.startswith('package: name='): return line.split("'")[1]
    return None

def launcher_of(pkg):
    out = sh('cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.LAUNCHER %s' % pkg).strip().splitlines()
    return out[-1].strip() if out and '/' in out[-1] else None

APPOPS = {'android.permission.SYSTEM_ALERT_WINDOW': 'SYSTEM_ALERT_WINDOW',
          'android.permission.MANAGE_EXTERNAL_STORAGE': 'MANAGE_EXTERNAL_STORAGE',
          'android.permission.WRITE_SETTINGS': 'WRITE_SETTINGS',
          'android.permission.REQUEST_INSTALL_PACKAGES': 'REQUEST_INSTALL_PACKAGES',
          'android.permission.PACKAGE_USAGE_STATS': 'GET_USAGE_STATS'}
ROLES = {'com.shomer.phone': ['android.app.role.DIALER', 'android.app.role.CALL_SCREENING'],
         'com.shomer.messages': ['android.app.role.SMS'],
         'com.shomer.gallery': ['android.app.role.SYSTEM_GALLERY']}

def requested(pkg):
    out, on = [], False
    for line in sh('dumpsys package %s' % pkg).splitlines():
        t = line.strip()
        if t.startswith('requested permissions:'): on = True; continue
        if on:
            if not t.startswith('android.permission.') and not t.startswith('com.') and '.permission.' not in t: break
            out.append(t.split(':')[0].strip())
    return out

def as_rom(pkg):
    # What the ROM does at build time / first boot (default-permissions-shomer.xml fixed grants, ShomerSetup app ops,
    # roles and the config_default* overlay), so the shots show the app as it opens on the phone.
    perms = requested(pkg)
    for p in perms:
        if p in APPOPS: sh('appops set %s %s allow' % (pkg, APPOPS[p]))
        else: sh('pm grant %s %s 2>/dev/null' % (pkg, p))
    if pkg == 'com.shomer.gallery':
        sh('appops set %s WRITE_MEDIA_IMAGES allow; appops set %s WRITE_MEDIA_VIDEO allow' % (pkg, pkg))
    if 'android.permission.ACCESS_NOTIFICATION_POLICY' in perms: sh('cmd notification allow_dnd %s' % pkg)
    for r in ROLES.get(pkg, []): sh('cmd role add-role-holder %s %s' % (r, pkg))
    if pkg == 'com.shomer.launcher':
        c = launcher_home()
        if c: sh('cmd package set-home-activity %s' % c)

def launcher_home():
    out = sh('cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME').split()
    return next((x for x in out if x.startswith('com.shomer.launcher/')), None)

def focus():
    for line in sh('dumpsys window').splitlines():
        if 'mCurrentFocus' in line: return line.strip()
    return ''

def main():
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    log = []
    def note(s):
        print(s, flush=True); log.append(s)
    adb('wait-for-device', timeout=300)
    sh('wm size 240x320'); sh('wm density 120')
    sh('settings put global window_animation_scale 0; settings put global transition_animation_scale 0')
    note('screen: ' + sh('wm size').strip().replace('\n', ' ') + '; ' + sh('wm density').strip().replace('\n', ' '))
    apps = []
    for f in sorted(os.listdir(src)):
        if not f.endswith('.apk'): continue
        p = os.path.join(src, f)
        pkg = package_of(p)
        r = adb('install', '-r', '-t', p, timeout=180)
        if 'Success' not in r:
            note('%s (%s): install failed: %s' % (f, pkg, r.strip().splitlines()[-1] if r.strip() else '?')); continue
        apps.append((f, pkg))
        note('%s (%s): installed' % (f, pkg))
    for f, pkg in apps: as_rom(pkg)
    note('home: ' + (sh('cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME').strip().splitlines() or ['?'])[-1])
    for f, pkg in apps:
        comp = launcher_of(pkg)
        if not comp:
            note('%s: no launcher activity, no screenshots' % pkg); continue
        key('HOME')
        sh('am force-stop %s' % pkg)
        n = [0]
        def shot(step):
            n[0] += 1
            name = '%s-%d-%s' % (pkg, n[0], step)
            png = adb('exec-out', 'screencap', '-p', binary=True)
            with open(os.path.join(out, name + '.png'), 'wb') as o: o.write(png)
            fc = focus()
            if any(x in fc for x in PERM_UI):
                with open(os.path.join(out, name + '-window.txt'), 'w') as o: o.write(sh('dumpsys window', timeout=120))
                note('%s: permission dialog in focus (%s); dumpsys window saved' % (name, fc))
            else:
                note('%s: %s' % (name, fc))
        def launch():
            sh('am force-stop %s' % pkg)
            r = sh('am start -W -n %s' % comp, timeout=90)
            if 'Error' in r: note('%s: am start %s failed: %s' % (pkg, comp, r.strip()[-200:]))
            time.sleep(3)
        launch()
        shot('launch')
        key('SOFT_LEFT'); shot('softleft')
        launch()
        key('SOFT_RIGHT'); shot('softright')
        key('DPAD_DOWN'); key('DPAD_DOWN'); shot('down2')
        sh('am force-stop %s' % pkg)
    with open(os.path.join(out, 'summary.txt'), 'w') as o: o.write('\n'.join(log) + '\n')

if __name__ == '__main__':
    main()
