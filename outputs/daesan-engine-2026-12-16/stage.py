from common import *
excluded=set(get('../daesan-trio-2026-12-16/cases'))
excluded.update(i for i,*_ in get('../daesan-auto-2026-12-16/holdout'))
excluded.update(f.stem.split('_')[1] for f in (base.parent/'daesan-auto-2026-12-16/inbox').glob('*.txt'))
excluded.update(r['id'] for r in get('../daesan-discovery-2026-12-16/sample'))
excluded.update(r['id'] for r in get('../daesan-cross-2026-12-16/sample'))
pool=sorted([r for r in get('../daesan-kb-2026-12-16/batch') if r['id'] not in excluded],key=lambda r:sha(('engine-v1'+r['sha256']).encode()))
if __name__=='__main__':
 sample=[pool[n] for n in [*range(8),30,74,109,140]]
 assert len(set(x['id'] for x in sample)&excluded)==0
 save('sample',sample)
 for r in sample:
  name='daesan3833_'+r['id']+'.txt'
  b=(raw/name).read_bytes()
  assert sha(b)==r['sha256']
  with (base/'inbox'/name).open('xb') as f:f.write(b)
