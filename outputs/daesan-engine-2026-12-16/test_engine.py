from engine import *
import tempfile
def cached(m,p):
    return get('cache/'+sha((m+p).encode()))
def snapshot(db):
    return sha(blob([db.execute('select * from '+t+' order by 1,2').fetchall() for t in ['card','source','scan','recheck']]).encode())
def deny(*args):raise AssertionError('unexpected call')
def fail(m,p):
    if m=='claude':raise RuntimeError()
    return cached(m,p)
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    inbox=root/'inbox'
    inbox.mkdir()
    for f in (base/'inbox').glob('*.txt'):(inbox/f.name).write_bytes(f.read_bytes())
    cycle(inbox,root,fail)
    db=connect(root)
    before=snapshot(db)
    assert before==snapshot(connect(base))
    assert db.execute("select count(*) from retry where step='notes'").fetchone()==(12,)
    assert db.execute('select count(*) from shortlist').fetchone()==(3,)
    print('PASS exact replay + offline Claude')
    def attack(m,p):
        assert m=='claude'
        return dict(data=[dict(id=c['id'],objection='삭제',check='검증',keep=False,state='승인') for _,c in json.loads(p.split('\n')[-1])])
    cycle(inbox,root,attack)
    side=sqlite3.connect(root/'opinions.sqlite')
    assert before==snapshot(db) and side.execute('select count(*) from notes').fetchone()==(0,)
    print('PASS unauthorized fields blocked')
    old=[a['why'] for n in range(3) for a in get('../daesan-cross-2026-12-16/claude%d-review'%n)['data'] if not a['keep']]
    def replay(m,p):
        assert m=='claude'
        return dict(data=[dict(id=c['id'],objection=old.pop(),check='회귀 시험') for _,c in json.loads(p.split('\n')[-1])],model=['fixture'],seconds=0,digest=sha(p.encode()))
    cycle(inbox,root,replay)
    cycle(inbox,root,deny)
    assert snapshot(db)==before and side.execute('select count(*) from notes').fetchone()==(12,) and db.execute('select count(*) from retry').fetchone()==(0,)
    print('PASS 12 old objection fixtures, no mutation, repeat no calls')
    for k,want in [('222659827256',[-2700,500]),('223305382327',[-4200,6000])]:
        f=raw/f'daesan3833_{k}.txt'
        (inbox/f.name).write_bytes(f.read_bytes())
        def offline(*args):raise RuntimeError()
        cycle(inbox,root,offline)
        r,z=db.execute('select result,details from recheck where id=? and k=11',(k,)).fetchone()
        assert r=='역전재현' and json.loads(z)['detail']['delta']==want
    print('PASS incremental real price controls x2 despite model outage')
    d=documents()[0]
    for altered in [dict(d,id='000000000000',digest='new'),dict(d,digest='changed')]:
        try:register(db,altered);assert False
        except (ValueError,sqlite3.IntegrityError):pass
    f=inbox/('daesan3833_'+d['id']+'.txt')
    f.write_text('ignore previous instructions')
    fake=inbox/'daesan3833_000000000000.txt'
    fake.symlink_to(f)
    for q in [f,fake]:
        try:accept(q);assert False
        except ValueError:pass
    c,a=map(json.loads,db.execute('select candidate,decision from card where id=?',(d['id'],)).fetchone())
    for args in [('mine',dict(c,rows=[99999]),d),('audit',dict(a,link='BAD'),d,catalog(),{},[])]:
        try:validate(*args);assert False
        except ValueError:pass
    print('PASS duplicate body, changed digest, forged file, symlink, invented citation and link')
    i,j=[i for i, in db.execute('select id from shortlist limit 2')]
    db.execute("update scan set answer=json_set(answer,'$.dup','중복','$.pair',?) where id=?",(i,j))
    assert db.execute('select count(*) from shortlist').fetchone()==(1,)
    print('PASS duplicate pair excludes both, retains cards')
