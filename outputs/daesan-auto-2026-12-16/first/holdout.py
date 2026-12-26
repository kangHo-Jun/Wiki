from pipeline import KB,DISC
from automatic import *
import tempfile,contextlib,io
def run():
    rows=json.loads((KB/'batch.json').read_text())
    seen={r['id'] for r in json.loads((DISC/'sample.json').read_text())}
    seen.update(f.stem.split('_')[1] for f in (BASE/'inbox').glob('*.txt'))
    pool=[r for r in rows if r['id'] not in seen]
    pool.sort(key=lambda r:kb.sha(('auto-test-1/'+r['sha256']).encode()))
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        db=setup(':memory:')
        for r in pool[:12]:
            (work/('daesan3833_'+r['id']+'.txt')).write_bytes(kb.read(r))
        cycle(db,work)
        results=[(i,t,json.loads(x)) for i,t,x in db.execute('select id,title,result from documents order by id')]
        assert len(results)==12 and not db.execute('select * from failures').fetchall()
        (BASE/'holdout.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
        for i,t,r in results:
            print(i,t[:21],r.get('mode'),r.get('idea',{}).get('hypothesis',''))
if __name__=='__main__':run()
