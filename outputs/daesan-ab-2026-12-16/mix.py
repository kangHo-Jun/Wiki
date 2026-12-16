from sources import *
import random
data=[]
for arm in 'xy':
 cards=json.loads((base/(arm+'.json')).read_text())
 assert 0<len(cards)<=8
 for n,c in enumerate(cards,1):
  c={k:c[k] for k in ('q','fact','action','limit','refs')}
  assert c['refs']
  for k,lines in c['refs'].items():
   assert lines and all(0<i<len(docs[k]) for i in lines)
  data.append((arm+str(n),c))
random.Random(1327).shuffle(data)
for name,v in [('blind',[c for _,c in data]),('key',[a for a,_ in data])]:
 (base/(name+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2))
