"""Read-only blog input, private SQLite output. Python 3.9+."""
from pathlib import Path
import sqlite3, hashlib, json, re, time, argparse, datetime
BASE=Path(__file__).resolve().parent
RAW=Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'
OLD=BASE.parent/'daesan-hybrid-2026-12-16'
BLIND=BASE.parent/'daesan-blind-2026-12-16'
def load(p): return json.loads(p.read_text())
def dump(x): return json.dumps(x,ensure_ascii=False)
def sha(b): return hashlib.sha256(b).hexdigest()
def read(row):
    if not re.fullmatch(r'\d{12}',row['id']): raise ValueError('invalid id')
    path=RAW/('daesan3833_'+row['id']+'.txt')
    if path.is_symlink(): raise ValueError('symlink')
    b=path.read_bytes()
    if sha(b)!=row['sha256']: raise ValueError('hash mismatch '+row['id'])
    return b

# Each tuple contains required lexical groups, not independent votes.
rules={
1:('방부목','데크','3600'),2:('합성목|합성데크','데크','132|150'),
3:('방염','uv|무늬목','시트|도장|코팅'),4:('osb','재단|절단'),
5:('osb','exposure|노출|외장'),6:('방부목','합성목|합성데크','데크'),
7:('석고','상차|출고|배차','천장|부자재|m-?바|m-bar'),
8:('멀바우','910','1220'),9:('스크랩아트','규격|박스|1220|사이즈'),
10:('고무나무','uv','착색|색상|샘플|견본'),11:('내수합판','태고합판','12t')}
gaps={4:'동일 OSB 도면 두 배치·절단면 길이·마감비와 총액',7:'동일 현장의 M바 설계 목록과 실제 부속 출고·보유 대조',10:'동일 고무나무 상판의 착색 순서·견본 승인과 결과',11:'다른 표에서 12T 두 규격의 가격 역전 재현 여부. 등급 및 원산지는 별도 검토'}
def connect(path=':memory:'):
    db=sqlite3.connect(path)
    db.execute('pragma foreign_keys=on')
    db.executescript("""
    create table if not exists sources(id text primary key, digest text unique, issued text,title text,phase text);
    create table if not exists knowledge(id integer primary key, question text, fact text, action text, limits text,
      editorial text, reason text, gap text, check_state text default '미검사');
    create table if not exists evidence(k integer references knowledge, source text references sources, relation text,
      loc text, findings text, primary key(k,source));
    create table if not exists events(seq integer primary key,k integer references knowledge,source text references sources,
      before_state text,after_state text, result text, at_utc text default current_timestamp,unique(k,source));
    create view if not exists review_queue as select k.*,count(e.seq) as checks from knowledge k left join events e on e.k=k.id
      where k.editorial='보류' or k.check_state='시점차이' group by k.id;
    """)
    return db
def decode(sid,b):
    lines=['']+b.decode('utf-8-sig').splitlines()
    if len(lines)<5 or not any(x.strip() for x in lines[4:]):raise ValueError('empty')
    if not lines[1].startswith('제목:') or lines[3].strip()!='출처: https://blog.naver.com/daesan3833/'+sid: raise ValueError('header '+sid)
    date=datetime.date(*map(int,re.findall(r'\d+',lines[2]))).isoformat()
    return lines,date
def seed(db):
    if db.execute('select count(*) from knowledge').fetchone()[0]:
        if db.execute('select count(*) from knowledge').fetchone()[0]!=11:raise ValueError('partial seed')
        return
    sample=load(OLD/'sample.json')
    audit=load(OLD/'audit.json')
    a,b=[load(OLD/(k+'.json')) for k in ['novelty','second']]
    rows={r['id']:r for r in sample+load(BLIND/'sample.json')}
    articles={}
    with db:
        for i,c in enumerate(load(OLD/'cards.json')+[None],1):
            if c:
                refs={sample[ord(k)-65]['id']:v for k,v in c['refs'].items()}
                fields=[c[x] for x in ['q','fact','action','limit']]
                labels=[a[i-1]['label'],b[i-1]['label']]
                state='보류' if not audit[i-1]['ok'] else '신규후보' if labels==['신규']*2 else '중복' if labels==['중복']*2 else '보강'
                reason=dump([audit[i-1],a[i-1],b[i-1]])
            else:
                c=next(x for x in load(BLIND/'mined.json') if x['id']=='panel-price-reversal')
                fields=[c[x] for x in ['question','decision','action','boundary']]
                refs={x['source']:x['lines'] for x in c['links'] if x['role']=='직접근거'}
                state='보류'
                reason=next(x['reason'] for x in load(BLIND/'verdict.json')['reviews'] if x['id']==c['id'])
            db.execute('insert into knowledge(id,question,fact,action,limits,editorial,reason,gap) values(?,?,?,?,?,?,?,?)',
                       (i,*fields,state,reason,gaps.get(i,'추가 조건·반례 검토')))
            for sid,ns in refs.items():
                if sid not in articles:
                    l,date=decode(sid,read(rows[sid]))
                    articles[sid]=l
                    db.execute('insert into sources values(?,?,?,?,?)',(sid,rows[sid]['sha256'],date,l[1][4:],'기준'))
                l=articles[sid]
                if not all(0<n<len(l) for n in ns):raise ValueError('line')
                db.execute('insert into evidence values(?,?,?,?,?)',(i,sid,'기준',dump(ns),'기존 심사 근거'))

def compact(s):
    return re.sub(r'[\s\u200b]','',s.lower()).replace('×','x')

def table(k,lines):
    # Accept only complete, unambiguous adjacent rows under a typed heading.
    headers={2:['합성목재','합성목데크재','합성목데크'],11:['내수합판','태고합판']}
    target={2:[('deck',20,132,2400),('deck',20,132,3000),('deck',25,150,2400),('deck',25,150,3000)],
            11:[(t,12,w,h) for t in headers[11] for w,h in [(910,1820),(1220,2440)]]}[k]
    values={}
    section=None
    for n in range(4,len(lines)-1):
        s=compact(lines[n])
        head=s.removesuffix('(방수합판)')
        if head in headers[k]:
            section='deck' if k==2 else head
            continue
        if section is None:continue
        match=re.fullmatch(r'(\d+)t?x(\d+)x(\d+)(?:mm)?',s)
        if not match:
            if s and not re.fullmatch(r'[\d,]+원?|국산1급|베트남산\(?(?:mlh)\)?|동남아산\(?bb/cc\)?',s):section=None
            continue
        key=(section,*map(int,match.groups()))
        price=re.fullmatch(r'([1-9]\d{0,2}(?:,\d{3})+)원?',compact(lines[n+1]))
        if key not in target or not price or key in values:return None
        values[key]=(int(price[1].replace(',','')),n)
    if set(values)!=set(target):return None
    prices=[values[t][0] for t in target]
    a,b,c,d=prices
    delta=[4*b-5*a,4*d-5*c] if k==2 else [c-a,d-b]
    return {'prices':prices,'rows':[values[t][1] for t in target],'delta':delta}

def inspect(k,lines,matches):
    if k in (2,11):
        t=table(k,lines)
        if not t:return '표확인불가',matches,{'missing':'규격·품명·가격 행 수동 확인'}
        d=t['delta']
        relation=('동일차액' if d==[3700,0] else '시점차이') if k==2 else ('역전재현' if d[0]<0<d[1] else '반례')
        return relation,sorted({x for n in t['rows'] for x in [n,n+1]}|set(matches)),t
    if k in (4,7,10):
        checks={4:['osb','배치|재단도','절단면|재단면','마감비|도장비','총액|총비용'],
                7:['m-?바|m-bar','출고|상차','행거|캐링|조인트','현장보유|별도출고|동차'],
                10:['고무나무','상판','착색','uv','견본승인|샘플승인']}[k]
        body=''.join(compact(x) for x in lines[4:])
        absent=[p for p in checks if not re.search(p,body)]
        return ('조건부족' if absent else '동일사례검토'),matches,{'absent':absent,'required':gaps[k]}
    return '관련후보',matches,{'note':'주제 유사성만 확인'}

def ingest(db,sid,b):
    lines,date=decode(sid,b)
    digest=sha(b)
    tokens=[(n,compact(s)) for n,s in enumerate(lines) if n>=4]
    with db:
        old=db.execute('select digest from sources where id=?',(sid,)).fetchone()
        if old:
            if old[0]!=digest:raise ValueError('changed source '+sid)
            return False
        for (other,) in db.execute('select id from sources where title=? and issued=?',(lines[1][4:],date)):
            raise ValueError('possible duplicate '+other)
        db.execute('insert into sources values(?,?,?,?,?)',(sid,digest,date,lines[1][4:],'추가'))
        for k,pats in rules.items():
            ns=[next((n for n,s in tokens if re.search(p,s)),None) for p in pats]
            if None in ns:continue
            rel,loc,payload=inspect(k,lines,sorted(set(ns)))
            db.execute('insert into evidence values(?,?,?,?,?)',(k,sid,rel,dump(loc),dump(payload)))
            prior=db.execute('select check_state from knowledge where id=?',(k,)).fetchone()[0]
            types={r[0] for r in db.execute('select relation from evidence where k=?',(k,))}
            state=next((t for t in ['반례','시점차이','동일사례검토','역전재현','동일차액','조건부족','표확인불가','관련후보'] if t in types),'미검사')
            db.execute('update knowledge set check_state=? where id=?',(state,k))
            db.execute('insert into events(k,source,before_state,after_state,result) values(?,?,?,?,?)',(k,sid,prior,state,rel))
    return True

def run(db,batch):
    seed(db)
    return sum(ingest(db,r['id'],read(r)) for r in batch)

def scan(db,inbox):
    if inbox.is_symlink():raise ValueError('unsafe inbox')
    added,rejected=[],[]
    for f in sorted(inbox.glob('daesan3833_*.txt')):
        if not re.fullmatch(r'daesan3833_\d{12}\.txt',f.name) or f.is_symlink() or not f.is_file():
            rejected.append('unsafe filename')
            continue
        try:
            if ingest(db,f.stem.split('_')[1],f.read_bytes()):added.append(f.stem)
        except (ValueError,IndexError,sqlite3.IntegrityError,OSError) as e:
            rejected.append((f.stem,type(e).__name__))
    return added,rejected

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--watch',action='store_true',help='poll isolated inbox only')
    args=parser.parse_args()
    db=connect(BASE/'knowledge.sqlite')
    print('added',run(db,load(BASE/'batch.json')))
    inbox=BASE/'inbox'
    inbox.mkdir(exist_ok=True)
    while True:
        added,rejected=scan(db,inbox)
        if added or rejected:print('added',added,'rejected',rejected,flush=True)
        if not args.watch:break
        time.sleep(5)
