#!/usr/bin/env python3
"""Fast source-only guards for ROM 10's pinned app and firmware preparation."""
import copy,json,unittest
from pathlib import Path
import cover_firmware as F, reconcile_pins as R
class Pins(unittest.TestCase):
 def setUp(self):
  self.a={'pkg':'com.shomer.settings','repo':'owner/settings','tag':'v0.1.12','asset':'old.apk','sha256':'a'*64,'size':15,'install':'/system/priv-app/Settings/Settings.apk'}
  asset={'name':'settings-0.1.13.apk','digest':'sha256:'+'b'*64,'size':16}
  self.own=[{'tag_name':'v0.1.13','assets':[asset]},{'tag_name':'v0.1.14','prerelease':True,'assets':[asset]}]
  self.store=[{'tag_name':'com.shomer.settings-0.1.13','assets':[copy.deepcopy(asset)]}]
 def test_match_and_preserve_path(self):
  out=R.select(self.a,self.own,self.store)
  self.assertEqual(out['tag'],'v0.1.13');self.assertEqual(out['sha256'],'b'*64)
  self.assertEqual(out['install'],self.a['install'])
 def test_reject_source_store_mismatch(self):
  s=copy.deepcopy(self.store);s[0]['assets'][0]['digest']='sha256:'+'c'*64
  with self.assertRaises(ValueError):R.select(self.a,self.own,s)
  s=copy.deepcopy(self.store);s[0]['tag_name']='com.shomer.settings-0.1.15'
  with self.assertRaises(ValueError):R.select(self.a,self.own,s)
 def test_reject_ambiguous_apk(self):
  src=copy.deepcopy(self.own);src[0]['assets']+=src[0]['assets']
  with self.assertRaises(ValueError):R.select(self.a,src,self.store)
 def test_no_downgrade(self):
  a={**self.a,'tag':'v0.1.16'}
  with self.assertRaises(ValueError):R.select(a,self.own,self.store)
 def test_pin_scope(self):
  p=F.load()
  self.assertEqual(p['path'],'/system/framework/services.jar')
  self.assertEqual({x['path'] for x in p['stale_preopt']},{'/system/framework/oat/arm/services.odex','/system/framework/oat/arm/services.vdex'})
  self.assertEqual(p['sha256'],'f806d20bcd1f1d1782549037f6313573e5908bbae124b942dbc023eaa6046f58')
 def test_workflow_does_not_publish_by_default(self):
  t=(Path(__file__).parent.parent/'.github/workflows/build-rom.yml').read_text()
  self.assertIn('type: boolean\n        default: false',t)
  self.assertIn('- name: Commit to main (one fresh commit)\n        if: ',t)
  self.assertIn('- name: Release\n        if: ',t)
  self.assertIn('force-with-lease=',t)
  self.assertLess(t.index('Release files (super.raw.gz'),t.index('Commit to main (one fresh commit)'))
  self.assertIn('scripts/reconcile_pins.py --check',t)
if __name__=='__main__':unittest.main(verbosity=2)
