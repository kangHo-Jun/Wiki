import sys,subprocess,select,time,os,sqlite3,hashlib,json,re,math,argparse
from pathlib import Path
from itertools import combinations
BASE=Path(__file__).resolve().parent
KB=BASE.parent/'daesan-kb-2026-12-16'
DISC=BASE.parent/'daesan-discovery-2026-12-16'
sys.path.extend([str(KB),str(DISC)])
import kb
from indexing import items,unit,grams
def dump(x):return json.dumps(x,ensure_ascii=False)
def clean(x):
    return re.sub(r'(https?://\S+|\b\d{2,4}[- ]\d{3,4}[- ]\d{4}\b|[\w.+-]+@[\w.-]+|[A-Za-z0-9_=-]{30,})',' ',x)
def terms(s):return unit(grams(s))
def cosine(a,b):return sum(v*b.get(k,0) for k,v in a.items())
def shortlist(text,sid):
    q=terms(text)
    scores=sorted(((cosine(q,terms_cache[k]),k) for k in items if k!='b'+sid),reverse=True)
    hits=[]
    for group,n in [('p',3),('b',3),('w',2)]:
        for score,k in [(s,k) for s,k in scores if k.startswith(group)][:n]:
            title,body,_,state=items[k]
            chunks=[body[j:j+150] for j in range(0,len(body),125)]
            snippet=max(chunks,key=lambda s:cosine(q,terms(s)))
            hits.append([k,round(score,4),title,state,clean(snippet)])
    return hits
terms_cache={k:terms(v[0]*2+v[1]) for k,v in items.items()}

class Apple:
    def __init__(self):self.p=None
    def __call__(self,task,prompt):
        if self.p is None or self.p.poll() is not None:
            self.p=subprocess.Popen([str(BASE/'model')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.p.stdin.write(dump(dict(task=task,prompt=prompt))+'\n')
        self.p.stdin.flush()
        if not select.select([self.p.stdout],[],[],100)[0]:
            self.p.kill()
            raise RuntimeError('timeout')
        out=json.loads(self.p.stdout.readline())
        if 'error' in out: raise RuntimeError('on-device generation failed')
        return out

def evidence(l):
    choices=[]
    for i,line in enumerate(l[4:],4):
        s=clean(line).strip(' \t\u200b')
        if not s or re.search('문의|톡톡|위치:|주소:|전화|연락처',s):continue
        score=len(re.findall('반면|경우|단점|하지만|때문|주의|다만|필수|금지|대신|따라|규격|간격|박스|차이|유의|불가',s))
        choices.append((score,i,s[:125]))
    return dict(sorted((i,s) for _,i,s in sorted(choices,key=lambda v:-v[0])[:6]))

def arithmetic(lines):
    # Compare alternate pack configurations on the same specification line.
    for n,line in enumerate(lines[4:],4):
        packs=re.findall(r'(?<![\d.,])(\d{3,4})\s*[x×]\s*(\d{3,4})\s*[x×]\s*(\d{1,3})장\(box\)',line.lower())
        for u,v in combinations(packs,2):
            w,a,b=map(int,u)
            z,c,d=map(int,v)
            if not (w==z and a*b==c*d and a!=c and min(b,d)>0):continue
            long,short=max(a,c),min(a,c)
            return dict(row=n,question='같은 면적의 두 포장으로 같은 벽을 이음 없이 덮을 수 있을까?',
              hypothesis=f'두 포장 모두 {w*a*b/1e6:g}㎡지만 길이 방향을 고정하면 {long}mm 구간에 {short}mm 판 한 장은 {long-short}mm 모자란다.',
              falsifier='실물의 유효 길이가 다르거나 방향·이음 제약이 없으면 선택 기준을 재계산한다.',
              action='박스 면적과 별개로 이음을 허용하지 않는 구간을 도면에 표시하고 판 길이별로 배치한다.',
              proof=[w,a,b,z,c,d])
    return None

def recheck(lines):
    tok={n:kb.compact(s) for n,s in enumerate(lines) if n>=4}
    out={}
    for k,pats in kb.rules.items():
        if k not in kb.gaps and k!=2:continue
        ns=[next((n for n,s in tok.items() if re.search(p,s)),None) for p in pats]
        if None in ns:
            out[k]=['관련 단서 부족',[],{}]
        else:out[k]=kb.inspect(k,lines,sorted(set(ns)))
    return out

def catalog():
    db=sqlite3.connect((KB/'knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
    old={i:q+' '+a for i,q,a in db.execute('select id,question,action from knowledge')}
    db=sqlite3.connect((DISC/'discovery.sqlite').as_uri()+'?mode=ro',uri=True)
    old.update({11+i:q+' '+a for i,q,a in db.execute('select id,q,action from hypotheses')})
    return old
OLD=catalog()
def overlap(a,b):
    x,y=set(grams(a)),set(grams(b))
    return len(x&y)/max(1,min(len(x),len(y)))
def assess(lines,sid,ask):
    excerpt=evidence(lines)
    checks=recheck(lines)
    idea=arithmetic(lines)
    mode='pack' if idea else 'model'
    if not idea:
        idea=ask('mine','원문에서 요약을 넘어 발주에서 놓칠 조건 한 가지를 찾는다. 어떤 선택을 바꿀지 제안하고 실제 비교 시험을 설계한다. 출처 행 번호는 다음 목록에서 고른다. '+clean(lines[1])+dump(excerpt))
    n=idea.get('row')
    if not all(isinstance(idea.get(k),str) and idea[k].strip() for k in ('question','hypothesis','action','falsifier')):raise ValueError('schema')
    valid=type(n)==int and (n in excerpt or mode=='pack') and 4<=n<len(lines)
    quote=clean(lines[n])[:500] if valid else '인용 실패'
    text=' '.join(idea[k] for k in ['question','hypothesis','action'])
    link=ask('link','신규 가설과 같은 실무 판단을 하는 항목을 하나 선택한다. 자재 이름만 겹치면 0. 공통 행동과 다른 조건을 적는다. 신규 '+text+' 기존 '+dump({k:v[:42] for k,v in OLD.items()}))
    hits=shortlist(text+' '+lines[1],sid)
    compare='\n'.join(h[2][:35]+' '+h[4][:70] for h in hits)
    judge=ask('review','엄격한 편집 심사. 원문의 단순 반복이면 차별성 없음. 가설을 사실로 간주하지 말 것. 인용 '+quote+' 제안 '+dump(idea)+' 기존 발행·보관·계획 글 '+compare)
    if not all(type(judge.get(k)) is bool for k in ['grounded','practical','repeats']):raise ValueError('review schema')
    reasons=[]
    if not valid or not judge['grounded']:reasons.append('근거 확인 필요')
    if not judge['practical']:reasons.append('행동 불명확')
    if judge['repeats'] or max(overlap(text,h[4]) for h in hits)>.78:reasons.append('유사 조언')
    if mode=='model':
        if overlap(idea['hypothesis'],idea['falsifier'])>.68 or overlap(idea['hypothesis'],quote)>.8:reasons.append('반복·단순 부정')
        if not re.search('비교|측정|대조|기록|달라|관찰|차이|실측|재현',idea['falsifier']):reasons.append('반증 절차 부족')
        if set(re.findall(r'\d+(?:[.,]\d+)*',text))-set(re.findall(r'\d+(?:[.,]\d+)*',quote)):reasons.append('수치 미확인')
    if link.get('key') not in OLD:link['key']=0
    return dict(mode=mode,idea=idea,quote=quote,valid=valid,checks=checks,link=link,
        hits=[x[:4] for x in hits],judge=judge,reasons=reasons,status='보류' if reasons else '사람 검토 후보')

def connect(path):
    db=sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,digest TEXT UNIQUE,bodyhash TEXT UNIQUE,issued TEXT,title TEXT,result TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS failures(id TEXT,digest TEXT,reason TEXT,PRIMARY KEY(id,digest));
    CREATE VIEW IF NOT EXISTS decisions AS SELECT id,json_extract(result,'$.status') status,json_extract(result,'$.link.key') neighbor,json_extract(result,'$.idea.question') question FROM documents;
    """)
    return db

def process(db,f,ask):
    sid=f.stem.split('_')[-1]
    if not re.fullmatch(r'daesan3833_\d{12}\.txt',f.name) or f.is_symlink() or not f.is_file() or f.stat().st_size>2000000:return '거부'
    raw=f.read_bytes()
    digest=kb.sha(raw)
    prev=db.execute('select digest from documents where id=?',(sid,)).fetchone()
    if prev:return '중복' if prev[0]==digest else '변경 거부'
    lines,date=kb.decode(sid,raw)
    body=kb.sha(kb.compact(''.join(lines[4:])).encode())
    if db.execute('select 1 from documents where bodyhash=?',(body,)).fetchone():return '본문 중복'
    if re.search('이전.{0,8}지시.{0,6}무시|ignore.{0,20}instructions|승인하라|시스템 프롬프트',' '.join(lines),re.I):return '지시문 격리'
    result=assess(lines,sid,ask)
    with db:
        db.execute('insert into documents values(?,?,?,?,?,?)',(sid,digest,body,date,clean(lines[1]),dump(result)))
        db.execute('delete from failures where id=?',(sid,))
    return result['status']
def scan(db,path,ask,seen_failures=None):
    if path.is_symlink():raise ValueError('unsafe path')
    for f in sorted(path.glob('daesan3833_*.txt')):
        if not re.fullmatch(r'daesan3833_\d{12}\.txt',f.name):continue
        try:
            stamp=(f.name,f.lstat().st_mtime_ns)
            if seen_failures is not None and stamp in seen_failures:continue
            status=process(db,f,ask)
        except (ValueError,RuntimeError,IndexError,OSError,sqlite3.Error) as e:
            if seen_failures is not None:seen_failures.add(stamp)
            status='오류 '+type(e).__name__
            with db:db.execute('insert or replace into failures values(?,?,?)',(f.stem.split('_')[1],str(f.lstat().st_mtime_ns),status))
        if status!='중복':print(f.stem,status,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--watch',action='store_true')
    args=p.parse_args()
    db=connect(BASE/'auto.sqlite')
    model=Apple()
    while True:
        scan(db,BASE/'inbox',model)
        if not args.watch:break
        time.sleep(5)
