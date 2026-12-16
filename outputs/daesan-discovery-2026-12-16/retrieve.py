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
 con=sqlite3.connect((base.parent/'daesan-kb-2026-12-16/knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
 old={i:dict(question=q,fact=f,action=a,limits=l,editorial=e) for i,q,f,a,l,e in con.execute('select id,question,fact,action,limits,editorial from knowledge')}
 assert len(old)==11
 cards=get('left')+get('right')
 sample=get('sample')
 hits=[]
 for c in cards:
  direct=['b'+sample[ord(k)-65]['id'] for k in c['refs']]
  assert direct
  for k,ns in c['refs'].items():assert ns and all(0<i<len(docs[k]) for i in ns)
  query=c['q']+' '+c['hyp']+' '+c['action']
  scores=rank(query)
  vecq=unit(grams(query))
  def score(v):
   bag=unit(grams(v['question']+' '+v['fact']+' '+v['action']))
   return sum(x*bag.get(g,0) for g,x in vecq.items())
  hits.append({'direct':direct,'lexical':max(old,key=lambda i:score(old[i])),**{p:[[k,s,items[k][0]] for s,k in scores if k.startswith(p) and k not in direct][:n] for p,n in [('p',5),('b',5),('w',3)]}})
 for name,data in [('old',old),('cards',cards),('hits',hits)]:
  (base/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
