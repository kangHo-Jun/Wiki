from retrieve import *
db=sqlite3.connect((base/'discovery.sqlite').as_uri()+'?mode=ro',uri=True)
old=sqlite3.connect((base.parent/'daesan-kb-2026-12-16/knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
for s in get('sample'):
 assert old.execute('select digest from sources where id=?',(s['id'],)).fetchone()==(s['sha256'],)
 assert not old.execute('select 1 from evidence where source=?',(s['id'],)).fetchone()
print('previously unlinked 24/24')
assert db.execute('select h,prior_id,kind from usable_edges').fetchall()==[(4,6,'유추')]
assert db.execute('select count(*),sum(field_verified) from hypotheses').fetchone()==(8,0)
assert db.execute('select decision from hypotheses where id=7').fetchone()[0]=='근거 재검토'
assert get('novelty')[6]['label']=='중복'
print('rejected same product/different decision',get('hits')[7]['lexical'],get('semantic')['links'][7]['id'])
assert get('semantic')['links'][7]['id']==0
assert get('semantic')['probes']==[4,0,5,0,10,0]
print('probes 3 positives 3 negatives matched')
for i,hit in enumerate(get('hits')):
 assert set(hit['direct']).isdisjoint(x[0] for x in hit['b'])
 assert get('novelty')[i]['near'] in items
print('no direct source in alternate results')
l=docs['L']
d=[list(map(int,re.findall(r'\d+',l[i]))) for i in (42,47)]
assert d==[[6,590,800],[6,580,800]]
assert all('6장' in l[i] for i in (41,46))
assert (d[0][1]-d[1][1])*6==60
assert 'CRC보드(6mm)' in l[27] and '합판(9mm)' in l[32]
print('L: offset 60 mm, conditional substrate difference 3 mm')
print('eligible',db.execute("select id from hypotheses where decision='실험 후보'").fetchall())
