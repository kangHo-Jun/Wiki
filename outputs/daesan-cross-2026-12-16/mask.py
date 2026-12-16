from common import *
import random
sys.path.append(str(base.parent/'daesan-auto-2026-12-16'))
from indexing import items,unit,grams,bags
vec={k:unit(v) for k,v in bags.items()}
docs=get('sample')
answers=[]
for m in ('codex','claude'):
 for b in range(3):
  for c in get(m+str(b))['data']:
   answers.append((m,c))
random.Random(301216).shuffle(answers)
save('map',[m for m,c in answers]);save('blind',[c for m,c in answers])
hits=[]
for m,c in answers:
 sid=docs[c['id']-1]['id']
 q=unit(grams(' '.join(c.get(k,'') for k in ('fact','hyp','test','act'))))
 order=sorted(((sum(x*v.get(g,0) for g,x in q.items()),k) for k,v in vec.items() if k!='b'+sid),reverse=True)
 hits.append({p:[k for _,k in order if k.startswith(p)][:n] for p,n in [('b',4),('p',4),('w',2)]})
save('hits',hits)
save('titles',{k:v[0] for k,v in items.items()})
print('masked',len(answers))
