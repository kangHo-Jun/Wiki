from retrieve import *
def save(db):
 cards=get('cards')
 old=get('old')
 sem=get('semantic')
 hits=get('hits')
 audits=get('audit')
 reviews=get('novelty')
 assert sem['probes']==[4,0,5,0,10,0]
 assert len(cards)==len(sem['links'])==len(audits)==len(reviews)==len(hits)==8
 assert cards==get('left')+get('right')
 data=get('sample')
 assert len(set(r['sha256'] for r in data))==24
 assert len(old)==11
 db.execute('pragma foreign_keys=on')
 db.executescript("""
 create table prior(id integer primary key,question text,record text);
 create table hypotheses(id integer primary key,q text,fact text,hyp text,test text,action text,decision text,field_verified integer default 0 check(field_verified=0));
 create table citations(h integer references hypotheses,blog text,hash text,lines text,primary key(h,blog));
 create table checks(h integer primary key references hypotheses,grounding text,editorial text,closest_title text,lexical_top integer references prior);
 create table edges(h integer primary key references hypotheses,prior_id integer references prior,kind text,reason text,active integer);
 create view usable_edges as select * from edges where active=1;
 """)
 out=['# 원문에서 발굴한 가설과 반박 기록','','모든 가설은 현장 검증 전이다. 점수 순서는 실무성·의외성·대산 자료의 구체성이다. 유추는 적용 조건을 비교하기 위한 링크다.']
 with db:
  for i,v in old.items():db.execute('insert into prior values(?,?,?)',(int(i),v['question'],json.dumps(v,ensure_ascii=False)))
  for i,(c,l,a,r,t) in enumerate(zip(cards,sem['links'],audits,reviews,hits),1):
   score=r['scores']
   assert len(score)==3 and all(type(x)==int and 0<=x<=2 for x in score)
   assert r['near'] in items and r['label'] in ['신규','보강','중복','보류']
   assert all(type(b)==bool for b in [a['ok'],a['duplicate'],r['collision']])
   j=l['id']
   assert (j==0)==(l['type']=='없음')
   accepted=bool(j and j in a['allowed'] and a['ok'])
   status=('근거 재검토' if not a['ok'] else '중복' if a['duplicate'] or l['type']=='중복'
     else '계획 충돌' if r['collision'] else r['label'] if r['label']!='신규'
     else '실험 후보' if sum(score)>=5 and min(score)>=1 else '가치 보류')
   db.execute('insert into hypotheses values(?,?,?,?,?,?,?,0)',(i,c['q'],c['fact'],c['hyp'],c['test'],c['action'],status))
   db.execute('insert into edges values(?,?,?,?,?)',(i,j or None,l['type'],l['reason'],accepted))
   title=items[r['near']][0]
   db.execute('insert into checks values(?,?,?,?,?)',(i,json.dumps(a,ensure_ascii=False),json.dumps(r,ensure_ascii=False),title,t['lexical']))
   refs=[]
   for k,ns in c['refs'].items():
    rec=data[ord(k)-65]
    assert ns and all(0<n<len(docs[k]) for n in ns)
    db.execute('insert into citations values(?,?,?,?)',(i,rec['id'],rec['sha256'],json.dumps(ns)))
    refs.append(f"[{docs[k][1][4:]}]({docs[k][3].split()[-1]}) {','.join(map(str,ns))}행")
   edge=f"기존 {j}번 {l['type']}" if accepted else '미연결'
   print(i,status,score,edge,'lex',t['lexical'],'allowed',a['allowed'])
   out += ['',f"## {i}. {c['q']}",'',f"**{status}** · {score} · {edge}",'','**원문 관찰** '+c['fact'],'','**미검증 가설** '+c['hyp'],'','**반증 방법** '+c['test'],'','**행동 제안** '+c['action'],'','**원문 심사** '+a['reason'],'','**의미 연결** '+l['reason'],'',f"**차별성 {r['label']}** {r['reason']} 대조 글 《{title}》 ({r['near']})",'',' / '.join(refs)]
 assert not db.execute('pragma foreign_key_check').fetchall()
 assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
 return '\n'.join(out)+'\n'
if __name__=='__main__':
 db=sqlite3.connect(':memory:')
 report=save(db)
 dst=base/'discovery.sqlite'
 if not dst.exists():
  with sqlite3.connect(dst) as conn:db.backup(conn)
 else:
  check=sqlite3.connect(dst.as_uri()+'?mode=ro',uri=True)
  for table in ['prior','hypotheses','citations','checks','edges']:
   sql='select * from '+table+' order by 1,2'
   assert db.execute(sql).fetchall()==check.execute(sql).fetchall()
 (base/'cards.md').write_text(report)
