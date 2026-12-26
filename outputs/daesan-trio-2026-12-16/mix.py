from common import *
import random,sys
sys.path.append(str(base.parent/'daesan-auto-2026-12-16'))
from indexing import items,grams,unit,bags
vectors={k:unit(v) for k,v in bags.items()}
records=[]
for m in ['apple','codex','claude']:
 for n in range(1,5):
  name=m+str(n)
  if not (base/(name+'.json')).exists():continue
  c=read(name)['response']
  entry={k:c.get(k) for k in 'row question hypothesis falsifier action key reason'.split()}
  q=unit(grams(' '.join(str(entry[x]) for x in ['question','hypothesis','action'])))
  sid=list(read('cases'))[n-1]
  order=sorted(((sum(v.get(g,0)*x for g,x in q.items()),k) for k,v in vectors.items() if k!='b'+sid),reverse=True)
  hits={p:[k for _,k in order if k.startswith(p)][:limit] for p,limit in [('p',5),('b',5),('w',3)]}
  records.append((name,dict(source=sid,case=n,answer=entry),hits))
random.Random(73621).shuffle(records)
for label,part in zip(['key','blind','hits'],zip(*records)):save(label,part)
print(len(records))
