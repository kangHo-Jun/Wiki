from sources import *
def get(k): return json.loads((base/(k+'.json')).read_text())
cards,key=get('blind'),get('key')
assert len(cards)==len(key)==len(set(key))
judges=[get(k) for k in ['r1','r2']]
for j in judges:
 assert len(j['scores'])==len(cards)
 assert len(j['controls'])==8
 print('control matches',sum(int(v)==int(w) for v,w in zip(j['controls'],'10010101')))
out=['|방식·번호|질문|근거 행|근거·발견·행동 ①/②|불필요 ①/②|원안|','|---|---|---|---|---|---|']
for arm in 'xy':
 counts=[0]*7
 for tag,i in sorted((t,i) for i,t in enumerate(key) if t.startswith(arm)):
  c=cards[i]
  assert c==get(arm)[int(tag[1:])-1]
  refs=c['refs']
  adds=set(list(refs)[1:])
  a,b=[j['scores'][i] for j in judges]
  for r in [a,b]:
   assert re.fullmatch('[01]{3}',r[0]) and set(r[1])<=adds,(tag,r,adds)
  weak=set(a[1]+b[1])
  content=a[0]==b[0]=='111'
  passed=content and not weak
  counts=[x+y for x,y in zip(counts,[1,len(adds),len(weak),len(adds-weak),content,passed,passed and bool(adds)])]
  ref=' '.join(k+',' .join(map(str,v)) for k,v in refs.items())
  out.append(f"|{tag} ({i+1})|{c['q']}|{ref}|{a[0]} / {b[0]}|{a[1] or '–'} / {b[1] or '–'}|{'유지' if passed else '보류'}|")
 print(arm,'cards additional weak needed content passed linked_pass',counts)
(base/'results.md').write_text('\n'.join(out)+'\n')
details=['# 원문을 대조한 편집 후보와 보류 사유','숫자는 차례로 근거, 새로운 발견, 구체적 행동이다. 1은 인정, 0은 미달이다. [출처 코드](index.md)와 행 번호를 함께 읽는다.']
for tag,i in sorted((tag,i) for i,tag in enumerate(key)):
 c=cards[i]
 scores=[j['scores'][i] for j in judges]
 keep=all(s[0]=='111' and not s[1] for s in scores)
 details+=['',f"## {tag} · {'유지' if keep else '보류'} · {c['q']}",'',c['fact'],'','**실무 제안** '+c['action'],'','**한계** '+c['limit'],'','근거 '+' / '.join(k+' '+','.join(map(str,v))+'행' for k,v in c['refs'].items()),'']
 details += [f'- 심사 {n} ({s[0]}) {s[2]}' for n,s in enumerate(scores,1)]
(base/'cards.md').write_text('\n'.join(details)+'\n')
