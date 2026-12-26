from common import *
import math
c,d,arms,votes=map(get,['blind','dup','arms','votes'])
first=get('a')+get('b')
second=get('a2')+get('b2')
assert len(first)==len(second)==len(d)==60
def pass1(r):return r[:4]==[1,0,1,1]
def good(i,r):return pass1(r[i]) and not d[i][0] and not c[i].get('skip')
def strict(i):return good(i,first) and good(i,second)
def rows(ix):return {c[i]['id'] for i in ix if strict(i)}
def compare(ix):
 return dict(n=len(ix),first=sum(good(i,first) for i in ix),second=sum(good(i,second) for i in ix),both=sum(strict(i) for i in ix),E1=sum(first[i][1] for i in ix),E2=sum(second[i][1] for i in ix),Eboth=sum(first[i][1] and second[i][1] for i in ix),Eeither=sum(first[i][1] or second[i][1] for i in ix),dup=sum(d[i][0] for i in ix))
stats={k:compare(ix) for k,ix in arms.items()}
for k,s in stats.items():print(k,s)
print('agreement',[(j,sum(first[i][j]==second[i][j] for i in range(60) if not c[i].get('skip'))) for j in range(4)])
union=rows(range(60))
print('strict union',len(union))
for m in ['codex','claude','both']:
 print(m,sorted(rows(arms[m])))
for model in ['codex','claude']:
 ix=arms[model];approved=arms[model+'Review']
 print(model,'rejected',compare(set(ix)-set(approved)))
for i in range(60):
 if first[i][:4]!=second[i][:4]:print(i+1,first[i][:4],second[i][:4])
save('sensitivity',stats)
