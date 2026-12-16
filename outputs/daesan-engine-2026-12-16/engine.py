from compare import *
import argparse,time,fcntl,subprocess
from concurrent.futures import ThreadPoolExecutor
def connect(root):
    root.mkdir(exist_ok=True)
    con=sqlite3.connect(root/'engine.sqlite')
    con.executescript("""
    pragma foreign_keys=ON;
    create table if not exists source(id text primary key,digest text unique,body text unique,issued text,title text);
    create table if not exists card(id text primary key references source,candidate text,decision text,hits text,state text);
    create table if not exists recheck(id text references source,k integer,result text,details text,primary key(id,k));
    create table if not exists retry(id text,step text,problem text,primary key(id,step));
    create table if not exists trace(digest text primary key,step text,model text,seconds real);
    create table if not exists scan(id text primary key,context text,answer text);
    CREATE VIEW IF NOT EXISTS shortlist AS SELECT c.id,c.candidate FROM card c join scan s using(id) WHERE c.state='현장 검증 후보' and not exists (select 1 from scan z where json_extract(z.answer,'$.dup')='중복' and (z.id=c.id or json_extract(z.answer,'$.pair')=c.id));
    CREATE VIEW IF NOT EXISTS queue AS SELECT id,state,json_extract(decision,'$.link') related,json_extract(decision,'$.novel') novelty,json_extract(candidate,'$.hyp') hypothesis FROM card;
    """)
    con.close()
    con=sqlite3.connect(root/'opinions.sqlite')
    con.execute('create table if not exists notes(id text primary key,objection text not null,inspection text not null)')
    con.close()
    return sqlite3.connect(root/'engine.sqlite')
def checklist(doc):
    l=['']*(max(doc['rows'])+1)
    for n,s in doc['rows'].items():l[n]=s
    for k in [2,4,7,10,11]:
        refs=[next((n for n,s in doc['rows'].items() if n>=4 and re.search(p,kb.compact(s))),None) for p in kb.rules[k]]
        if None in refs: yield k,'단서 부족',{}
        else:
            rel,ns,found=kb.inspect(k,l,sorted(set(refs)))
            yield k,rel,dict(rows=ns,detail=found)
def register(db,doc):
    key=doc['id']
    prev=db.execute('select digest from source where id=?',(key,)).fetchone()
    if prev:
        if prev[0]!=doc['digest']:raise ValueError('changed')
        return
    with db:
        db.execute('insert into source values(?,?,?,?,?)',(key,doc['digest'],doc['body'],doc['date'],doc['rows'][1]))
        for k,rel,z in checklist(doc):
            db.execute('insert into recheck values(?,?,?,?)',(key,k,rel,blob(z)))
def validate(step,r,doc,prior=None,hits=None,ids=None):
    if type(r)!=dict or r.get('id')!=doc['id']:raise ValueError('id')
    if step=='mine' and r==dict(id=doc['id'],skip=True):return
    fields={'mine':['fact','hyp','act','test'],'audit':['relation','reason','novel'],'notes':['objection','check']}[step]
    extra={'mine':['rows'],'audit':['G','E','F','V','link','near'],'notes':[]}[step]
    if set(r)!=set(fields+extra+['id']):raise ValueError('shape')
    for field in fields:
        if type(r[field])!=str or not 0<len(r[field].strip())<=700:raise ValueError('text')
    if step=='mine':
        if not isinstance(r['rows'],list) or not r['rows'] or not all(type(n)==int and n in doc['rows'] and n>=5 for n in r['rows']):raise ValueError('citation')
    if step=='audit':
        if any(type(r[k])!=bool for k in 'GEF') or type(r['V'])!=int or r['V'] not in range(3):raise ValueError('rating')
        if r['novel'] not in ('신규','중복','보강','미정') or r['link'] not in [*prior,*[k for k in hits if not k.startswith('w')],'']:raise ValueError('relation')
        if r['near'] not in [*prior,*hits,*ids,'self','']:raise ValueError('reference')
def verdict(a,h):
    if not a['G'] or a['E'] or not a['F'] or a['V']!=2:return '근거 재검토'
    if a['novel']!='신규':return a['novel']+' 검토'
    if not a['near']:return '비교 누락'
    if any(k.startswith('w') and s['score']>=.18 for k,s in h.items()):return '계획 대조'
    return '현장 검증 후보'
def annotate(root,docs,cards,ask):
    # Dedicated sidecar connection, no main database writes.
    rec=ask('claude',critique_prompt(docs,cards))
    notes=rec['data']
    if len(notes)!=len(docs):raise ValueError('count')
    for d,r in zip(docs,notes):validate('notes',r,d)
    with sqlite3.connect(root/'opinions.sqlite') as side:
        side.executemany('insert into notes values(?,?,?)',[(r['id'],r['objection'],r['check']) for r in notes])
    return rec
def trace(db,s,r):
    with db:db.execute('insert or ignore into trace values(?,?,?,?)',(r['digest'],s,blob(r['model']),r['seconds']))
def mine(db,ds,ask):
    rec=ask('codex',mine_prompt(ds))
    trace(db,'mine',rec)
    if len(rec['data'])!=len(ds):raise ValueError('count')
    with db:
        for d,c in zip(ds,rec['data']):
            validate('mine',c,d)
            db.execute('insert into card values(?,?,?,?,?)',(d['id'],blob(c),None,None,'기권' if c.get('skip') else '심사 대기'))
def audit(db,ds,cards,prior,ask):
    hits={c['id']:rank(c) for c in cards}
    ids=list(hits)
    rec=ask('codex',assess_prompt(ds,cards,prior,hits))
    trace(db,'audit',rec)
    if len(rec['data'])!=len(ds):raise ValueError('count')
    with db:
        for d,a in zip(ds,rec['data']):
            k=d['id']
            validate('audit',a,d,prior,hits[k],ids)
            compact={i:{x:y for x,y in h.items() if x!='span'} for i,h in hits[k].items()}
            db.execute('update card set decision=?,hits=?,state=? where id=?',(blob(a),blob(compact),verdict(a,hits[k]),k))
def cycle(folder,root,ask=invoke):
    db=connect(root)
    db.execute('pragma foreign_keys=on')
    ds=[]
    if folder.is_symlink():raise ValueError('inbox')
    for f in sorted(folder.glob('daesan3833_*.txt')):
        try:
            d=accept(f);register(db,d);ds.append(d)
        except (ValueError,OSError,sqlite3.IntegrityError) as ex:print('input rejected',type(ex).__name__,flush=True)
    prior=catalog()
    for k,c in db.execute('select id,candidate from shortlist order by id'):
        v=json.loads(c);prior['P'+k]=v['hyp']+' '+v['act']
    def step(name,group,fn):
        try:
            fn()
            with db:db.executemany('delete from retry where id=? and step=?',[(x['id'],name) for x in group])
            print(name,len(group),'OK',flush=True)
        except (ValueError,TypeError,KeyError,RuntimeError,OSError,subprocess.TimeoutExpired,sqlite3.Error) as ex:
            issue=type(ex).__name__+(' '+str(ex)[:30] if type(ex)==ValueError else '')
            with db:db.executemany('insert or replace into retry values(?,?,?)',[(x['id'],name,issue) for x in group])
            print(name,issue,flush=True)
    saved={x for x, in db.execute('select id from card')}
    for g in batches([d for d in ds if d['id'] not in saved]):step('mine',g,lambda:mine(db,g,ask))
    pending={k:json.loads(c) for k,c in db.execute("select id,candidate from card where state='심사 대기'")}
    for g in batches([d for d in ds if d['id'] in pending]):
        step('audit',g,lambda:audit(db,g,[pending[d['id']] for d in g],prior,ask))
    from sweep import sweep
    checked=[d for d in ds if db.execute('select 1 from card where id=? and decision is not null',(d['id'],)).fetchone()]
    scanned={i for i, in db.execute('select id from scan')}
    for g in batches([d for d in checked if d['id'] not in scanned]):
        step('scan',g,lambda:sweep(db,g,ask,trace))
    with sqlite3.connect(root/'opinions.sqlite') as side:done={x for x, in side.execute('select id from notes')}
    with db:db.executemany("delete from retry where step='notes' and id=?",[(k,) for k in done])
    ready={k:json.loads(c) for k,c in db.execute('select id,candidate from card where decision is not null') if k not in done}
    for g in batches([d for d in ds if d['id'] in ready]):
        step('notes',g,lambda:trace(db,'notes',annotate(root,g,[ready[d['id']] for d in g],ask)))
    db.close()
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--watch',action='store_true')
    a=p.parse_args()
    root=base/'incremental'
    with (root/'run.lock').open('w') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        last=None
        while True:
            now=sorted((f.name,f.lstat().st_mtime_ns) for f in (root/'inbox').glob('*.txt'))
            if now!=last:
                cycle(root/'inbox',root)
                last=now
            if not a.watch:break
            time.sleep(15)
