from common import *
from math import comb
e=get('a')+get('b')
d=get('dup')
cards,arms,models,rv,docs,titles,cost=map(get,['blind','arms','map','votes','sample','titles','costs'])
assert len(e)==len(d)==len(cards)==len(rv)==60
assert len(set(x['sha256'] for x in docs))==30
for i,c in enumerate(cards):
 assert all(x in (0,1) for x in e[i][:4]) and len(e[i])==5
 assert d[i][0] in (0,1) and len(d[i])==3
 if not c.get('skip'):
  assert d[i][1] in titles
  assert all(str(n) in docs[c['id']-1]['rows'] for n in c['rows'])
def ok(i):
 g,x,f,v,_=e[i]
 return not cards[i].get('skip') and g and not x and f and v and not d[i][0]
def ids(ix):return {cards[i]['id'] for i in ix if ok(i)}
def topic(i):return '곡면합판 방향' if i+1 in (18,33,50) else cards[i]['id']
def stats(ix):
 n=len(ix)
 good=[i for i in ix if ok(i)]
 duplicate={i for i in ix if d[i][0]}
 seen=set()
 for i in ix:
  if topic(i) in seen:duplicate.add(i)
  seen.add(topic(i))
 return dict(n=n,edge=len(good),unique=len(set(map(topic,good))),over=sum(e[i][1] for i in ix),dup=sum(d[i][0] for i in ix),repeat=n-len(seen),combinedDup=len(duplicate),precision=round(len(good)*100/n,1),rows=sorted(ids(ix)))
summary={m:stats(ix) for m,ix in arms.items()}
union=ids(range(60))
for m,s in summary.items():print(m,s)
print('union',len(union),'both missed',sorted(union-ids(arms['both'])))
for m in ['codex','claude','fixed']:
 a,b=ids(arms[m]),ids(arms['both'] if m!='fixed' else arms['filtered'])
 n=len(a^b)
 print(m,'vs cross win/loss',len(b-a),len(a-b),'p',min(1,2*sum(comb(n,k) for k in range(min(len(a-b),len(b-a))+1))/2**n))
save('metrics',dict(groups=summary,union=sorted(union)))
out=['# 30편별 판정과 반박','', 'G 원문 근거, E 과장, F 반증 가능, V 행동 변화, D 발행·원문 중복. 1은 해당함을 뜻한다. 원안과 심사 의견은 미검증 연구 기록이다.']
for n,doc in enumerate(docs,1):
 out+=['',f"## {n}. [{doc['rows']['1']}](https://blog.naver.com/daesan3833/{doc['id']})"]
 for i,c in enumerate(cards):
  if c['id']!=n:continue
  g,x,f,v,why=e[i]
  dup,near,reason=d[i]
  out+=['',f"### {models[i]} · 익명 번호 {i+1} · "+('발굴' if ok(i) else '미달')+(' · 교차 선택' if i in arms['both'] else ''),'']
  if c.get('skip'):out+=['발굴 기권'];continue
  out += [f"원문 {c['rows']}행 · {c['fact']}",'',f"**가설** {c['hyp']}",'',f"**반증** {c['test']}",'',f"**행동** {c['act']}",'',f"- 상대 심사 {rv[i]['score']}점 · {rv[i]['why']}",f"- 사후 심사 G{g} E{x} F{f} V{v} · {why}",f"- 중복 D{dup} · {reason} · 《{titles[near]}》"]
(base/'cards.md').write_text('\n'.join(out)+'\n')
