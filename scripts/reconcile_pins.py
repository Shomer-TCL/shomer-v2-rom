#!/usr/bin/env python3
"""Refresh only existing ROM app pins from matching newest stable source and Store APKs."""
import argparse,json,re
from pathlib import Path
import check_pins as C
def stable(rows):
 return [r for r in rows if not r.get('draft') and not r.get('prerelease')]
def digest(a):
 d=a.get('digest') or ''
 if not re.fullmatch(r'sha256:[a-f0-9]{64}',d) or type(a.get('size')) is not int or a['size']<=0:raise ValueError('missing hash/size: '+str(a.get('name')))
 return d
def apk(r):
 return [a for a in r.get('assets',[]) if a['name'].lower().endswith('.apk')]
def select(a,own,store):
 own=[r for r in stable(own) if C.version(r['tag_name']) and apk(r)]
 pkg=a['pkg']
 sm=[r for r in stable(store) if r['tag_name'].startswith(pkg+'-') and C.version(r['tag_name'][len(pkg)+1:]) and apk(r)]
 if not own or not sm:raise ValueError('missing source or Store stable APK for '+pkg)
 v1=max(C.version(r['tag_name']) for r in own)
 v2=max(C.version(r['tag_name'][len(pkg)+1:]) for r in sm)
 if v1!=v2:raise ValueError(f'{pkg}: source latest {v1} differs from Store latest {v2}')
 if v1 < C.version(a['tag']):raise ValueError(pkg+': would downgrade')
 src=[r for r in own if C.version(r['tag_name'])==v1]
 central=[r for r in sm if C.version(r['tag_name'][len(pkg)+1:])==v2]
 if len(central)!=1 or len(apk(central[0]))!=1:raise ValueError(pkg+': ambiguous Store APK')
 ca=apk(central[0])[0];cd=digest(ca)
 matched=[(r,x) for r in src for x in apk(r) if digest(x)==cd and x['size']==ca['size']]
 if len(matched)!=1:raise ValueError(pkg+': no unique byte-identical source asset')
 r,x=matched[0]
 return {**a,'tag':r['tag_name'],'asset':x['name'],'size':x['size'],'sha256':cd.removeprefix('sha256:')}
def main():
 p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--write',action='store_true');g.add_argument('--check',action='store_true');q=p.parse_args()
 path=Path(__file__).with_name('apps.json');old=json.loads(path.read_text());store=C.get(C.STORE);new=[]
 for a in old['apps']:
  b=select(a,C.get(a['repo']),store);new.append(b)
  print(f"{a['pkg']}: {a['tag']} -> {b['tag']} {'(unchanged)' if a==b else '(update)'} {b['sha256']}")
 if q.check and new!=old['apps']:raise ValueError('apps.json is stale; refresh exact latest pins before building')
 if q.write:
  t=path.with_suffix('.json.stage');t.write_text(json.dumps({**old,'apps':new},indent=1)+'\n');t.replace(path)
 print('Verified',len(new),'source/Store matching latest stable release pins.')
if __name__=='__main__':main()
