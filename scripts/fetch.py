#!/usr/bin/env python3
"""Download a release asset: fetch.py <owner/repo> <tag> <asset name> <out file>   (token from env TOKEN)
Fails if the release or the asset is missing."""
import json, os, sys, urllib.request, urllib.error

def req(url, accept='application/vnd.github+json'):
    r = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + os.environ['TOKEN'], 'Accept': accept,
                                             'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'shomer-rom-build'})
    return urllib.request.urlopen(r, timeout=120)

def main():
    repo, tag, name, out = sys.argv[1:5]
    try:
        rel = json.load(req('https://api.github.com/repos/%s/releases/tags/%s' % (repo, tag)))
    except urllib.error.HTTPError as e:
        sys.exit('::error::release %s of %s not found (HTTP %d)' % (tag, repo, e.code))
    a = [x for x in rel.get('assets', []) if x['name'] == name]
    if not a:
        sys.exit('::error::asset %s is missing from release %s of %s' % (name, tag, repo))
    with req(a[0]['url'], 'application/octet-stream') as r, open(out + '.part', 'wb') as f:
        while True:
            b = r.read(1 << 20)
            if not b: break
            f.write(b)
    if os.path.getsize(out + '.part') != a[0]['size']:
        sys.exit('::error::short download of %s' % name)
    os.rename(out + '.part', out)
    print('%s %s/%s: %d bytes' % (repo, tag, name, a[0]['size']))

if __name__ == '__main__':
    main()
