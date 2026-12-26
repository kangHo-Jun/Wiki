from corpus import *
from collections import Counter
from math import log,sqrt
def grams(text):
 s=re.sub('[^가-힣a-z0-9]','',text.lower())
 return Counter(s[i:i+2] for i in range(len(s)-1))
bags={k:grams((v[0]+' ')*3+v[1]) for k,v in items.items()}
df=Counter(g for d in bags.values() for g in d)
def unit(d):
 w={g:(1+log(n))*log((len(items)+1)/(df[g]+1)) for g,n in d.items() if g in df}
 norm=sqrt(sum(x*x for x in w.values())) or 1
 return {g:x/norm for g,x in w.items()}
vec={k:unit(d) for k,d in bags.items()}
def rank(query):
 q=unit(grams(query))
 return sorted(((round(sum(v.get(g,0)*x for g,x in q.items()),5),k) for k,v in vec.items()),reverse=True)
def get(n):return json.loads((base/(n+'.json')).read_text())
if __name__=='__main__':
 import random
 sample=get('sample')
 for old in ['ab','blind']:
  prev=json.loads((base.parent/('daesan-'+old+'-2026-12-16')/'sample.json').read_text())
  for field in ['sha256','id']:assert not {r[field] for r in prev}&{r[field] for r in sample}
 cards=get('single')+get('multi')
 random.Random(1216).shuffle(cards)
 matched=[]
 for c in cards:
  direct=['b'+sample[ord(k)-65]['id'] for k in c['refs']]
  for k,ns in c['refs'].items():assert ns and all(0<i<len(docs[k]) for i in ns)
  hits=rank(c['q']+' '+c['fact']+' '+c['action'])
  matched.append({'direct':direct,**{p:[[k,s,items[k][0]] for s,k in hits if k.startswith(p) and k not in direct][:n] for p,n in [('p',5),('b',5),('w',2)]}})
 for name,data in [('cards',cards),('hits',matched)]:
  (base/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
