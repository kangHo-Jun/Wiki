from common import *
c,d,arms,votes=map(get,['blind','dup','arms','votes'])
one=get('a')+get('b')
two=get('a2')+get('b2')
third=[[0,0,0,0,'skip'] for i in c]
time=price=0
for i in range(3):
 s=get('challenge'+str(i))
 time+=s['seconds'];price+=s['usd']
 for j,r in s['data'].items():third[int(j)]=r
assert sum(r[-1]!='skip' for r in third)==57
def ok(i,rs):return rs[i][:4]==[1,0,1,1] and not d[i][0]
def stats(ix):
 hits=[[ok(i,r) for r in [one,two,third]] for i in ix]
 overs=[[r[i][1] for r in (one,two,third)] for i in ix]
 return dict(claude=sum(r[2] for r in hits),majority=sum(sum(r)>=2 for r in hits),strict=sum(all(r) for r in hits),overClaude=sum(r[2] for r in overs),overMaj=sum(sum(r)>=2 for r in overs),overAny=sum(any(r) for r in overs))
results={k:stats(ix) for k,ix in arms.items()}
print(results,price,time)
save('challenge-results',dict(stats=results,usd=price,seconds=time))
out=['# 모형별 채점 민감도','','각 네 자리는 근거 지지, 과장, 반증, 실무 가치 순이다. 과장만 1이 감점이다. 중복은 별도 공통 판정이다.','','|글|생성|번호|Codex ①|Codex ②|Claude|중복|Claude 사유|','|---|---|---|---|---|---|---|---|']
for i in sorted(range(60),key=lambda i:c[i]['id']):
 def val(x):return ''.join(str(t) for t in x[i][:4])
 out.append(f"|{c[i]['id']}|{get('map')[i]}|{i+1}|{val(one)}|{val(two)}|{val(third)}|{d[i][0]}|{third[i][-1]}|")
(base/'audit.md').write_text('\n'.join(out)+'\n')
