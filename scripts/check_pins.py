#!/usr/bin/env python3
"""Is every app in apps.json its newest release? build-rom.yml runs this first; any FAIL stops the build.

usage: check_pins.py [apps.json]   (token from env TOKEN: it must read the private app repos)

For every com.shomer.* app:
  - FAIL if Shomer-TCL/releases (what the phone's Store reads) has a newer version than the pin, no entry at all,
    or the same version with other bytes (SHA-256)
  - FAIL if the app's own repo has a newer published version than the pin
  - WARN if the pin is newer than the Store's entry
Other packages (the system UI) are not in the Store: only their own repo is looked at.
"""
import json, os, re, sys, urllib.error, urllib.request

STORE = 'Shomer-TCL/releases'

def get(repo):
    out, page = [], 1
    while True:
        h = {'Accept': 'application/vnd.github+json', 'User-Agent': 'shomer-rom-build'}
        if os.environ.get('TOKEN'): h['Authorization'] = 'Bearer ' + os.environ['TOKEN']
        r = urllib.request.Request('https://api.github.com/repos/%s/releases?per_page=100&page=%d' % (repo, page), headers=h)
        d = json.load(urllib.request.urlopen(r, timeout=60))
        out += [x for x in d if not x['draft']]
        if len(d) < 100: return out
        page += 1

def version(tag):
    """'v0.1.2', 'android-v0.1.1' or '0.1.2' -> (0, 1, 2); None for any other tag."""
    m = re.fullmatch(r'(?:.*-)?v?(\d+(?:\.\d+)+)', tag)
    return tuple(int(x) for x in m.group(1).split('.')) if m else None

def dots(v): return '.'.join(map(str, v))

def check(a, store, own):
    """(status, text) for one app; store = its Store entries as {version: sha256 or None}, own = versions in its repo."""
    pin = version(a['tag'])
    if not pin: return 'FAIL', 'no version in tag ' + a['tag']
    errs = []
    if own and max(own) > pin: errs.append('%s has %s' % (a['repo'], dots(max(own))))
    if a['pkg'].startswith('com.shomer.'):
        if not store: errs.append('no entry in ' + STORE)
        elif max(store) > pin: errs.append('the Store has %s' % dots(max(store)))
        elif pin in store and store[pin] and store[pin] != a['sha256']: errs.append('the Store has other bytes for ' + dots(pin))
    if errs: return 'FAIL', 'pinned %s, but %s' % (dots(pin), '; '.join(errs))
    if store and pin not in store: return 'WARN', 'pinned %s is not in the Store yet (it has %s)' % (dots(pin), dots(max(store)))
    return 'PASS', dots(pin)

def main():
    p = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'apps.json')
    apps = json.load(open(p))['apps']
    store = {}
    for r in get(STORE):
        pkg, _, ver = r['tag_name'].partition('-')
        apk = [x for x in r['assets'] if x['name'].lower().endswith('.apk')]
        if version(ver) and apk:
            store.setdefault(pkg, {})[version(ver)] = (apk[0].get('digest') or '').replace('sha256:', '') or None
    bad = 0
    for a in apps:
        try:
            own = [version(r['tag_name']) for r in get(a['repo']) if version(r['tag_name'])]
        except urllib.error.HTTPError as e:
            sys.exit('::error::cannot read the releases of %s (HTTP %d)' % (a['repo'], e.code))
        st, text = check(a, store.get(a['pkg'], {}), own)
        bad += st == 'FAIL'
        print('%s%-5s %-24s %s' % ('::error::' if st == 'FAIL' else '', st, a['pkg'], text))
    if bad: sys.exit('::error::%d app(s) in scripts/apps.json are not the newest release' % bad)
    print('all %d apps are their newest release' % len(apps))

if __name__ == '__main__':
    main()
