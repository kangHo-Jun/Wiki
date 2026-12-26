"""Offline event processor. No model service or API required."""
from pipeline import BASE,OLD,kb,dump,clean,arithmetic,shortlist,overlap,recheck,items,connect,terms,cosine
import re,sqlite3,time,argparse,json,math
from itertools import combinations
from collections import defaultdict
from pathlib import Path
# Map equivalent decision language to actions; require multiple cues.
frames={
 '묶음 실면적 대조':('박스|묶음|낱장','덮|면적|평|유효','측정|폭|실측|장수'),
 '연속 길이 우선':('이음|한 줄|분할|연속','길이|긴 판|짧은 판','조합|방향|배치|재단'),
 '규격별 증감 분리':('규격|두께|인상','인상|증가액|차액|가산','각각|구간|균일|같은|일괄'),
 '동일 치수별 가격 비교':('규격|단면|크기|3×6','차액|저렴|비쌀|가격','필름|태고|내수'),
 '외관 판정':('사진|견본|샘플','판|수종|모서리','마감|색|조명|반점'),
 '단면 대조':('교체|바꾸|대체','폭|길이','배치|줄눈|이음')}
def concepts(s):
    return {k for k,ps in frames.items() if all(re.search(p,s,re.I) for p in ps)}
def infer(l):
    pack=arithmetic(l)
    if pack:
        return '등면적 배치',[pack['row']],pack
    for n,s in enumerate(l[4:],4):
        m=re.search(r'1박스에\s*(\d+)장.*?\d+(?:\.\d+)?T\s*x\s*(\d+)\s*x\s*(\d+)\s*규격.*?([1-9]\d*)평',s,re.I)
        if m:
            count,w,h,p=map(int,m.groups())
            actual=count*w*h/1e6
            if not 0<actual<p*400/121:continue
            return '반올림 면적',[n],dict(question=f'한 박스로 {p}평을 전부 덮는다고 계산해도 될까?',
                hypothesis=f'공칭 {w}×{h}mm {count}장의 합은 {actual:g}㎡다. 1평을 약 3.306㎡로 환산하면 {p}평보다 약 {p*400/121-actual:.3f}㎡ 작다.',
                action='실측한 순면적과 모듈 배치로 장수를 세고 낱장 구매 가능 여부를 확인한다.',
                falsifier='줄눈·개구부·실제 시공 모듈을 반영한 배치에서 한 박스로 충분하면 추가 발주는 불필요하다.')
    groups=defaultdict(list)
    last=''
    for n in range(4,len(l)-1):
        s=kb.compact(l[n])
        m=re.fullmatch(r'(\d+)t?x(\d+)x(\d+)(?:mm)?',s)
        if not m:
            if re.match(r'^[가-힣a-z]',s) and len(s)<45:
                if re.match('가격|규격|명칭|비고|단가|사이즈|품명',s):last=''
                elif not re.fullmatch('[a-z]{1,3}/[a-z]{1,3}',s):last=s
            continue
        p=re.fullmatch(r'([1-9]\d{0,2}(?:,\d{3})+)원?',kb.compact(l[n+1]))
        if p and last:
            t,w,h=map(int,m.groups())
            groups[last,w,h].append((t,int(p[1].replace(',','')),n))
    for (name,w,h),rows in groups.items():
        for x,y,z in combinations(rows,3):
            a,b,c=x[0],y[0],z[0]
            d,e=y[1]-x[1],z[1]-y[1]
            if b-a!=c-b or not 0<a<b<c or d==e or z[2]-x[2]!=4:continue
            return '단가 비선형',[n for r in (x,y,z) for n in (r[2],r[2]+1)],dict(question=f'{name.upper()} 두께를 같은 간격으로 바꿀 때 같은 가산액을 써도 될까?',
                hypothesis=f'{w}×{h} 표에서 {a}T→{b}T 차액은 {d:,}원, {b}T→{c}T는 {e:,}원이다. 앞 구간 차액을 재사용하면 장당 {abs(e-d):,}원 오차가 난다.',
                action='견적 변경 시 규격별 단가를 각각 다시 받아 차액과 장수를 곱한다.',
                falsifier='동일 등급·시점·세금 조건이 아니면 두께 효과로 볼 수 없다. 새 견적의 두 차액이 같으면 그 견적에는 적용하지 않는다.')
    checks=recheck(l)
    for k in (11,2):
        rel,ns,detail=checks[k]
        if 'delta' in detail:
            d,e=detail['delta']
            if k==11:
                return '규격별 차액',ns,dict(question='12T 내수와 태고의 가격 차이를 다른 규격에 그대로 적용할까?',
                hypothesis=f'표에서 태고−내수 차액은 910×1820에서 {d:,}원, 1220×2440에서 {e:,}원이다.',
                action='필름 필요 여부와 원산지·등급을 맞춰 규격별로 재견적한다.',falsifier='두 규격의 차액이 같은 새 견적에는 차액 변동을 적용하지 않는다.')
            return '길이별 차액',ns,dict(question='같은 총길이의 긴 판과 짧은 판 조합은 같은 값일까?',hypothesis=f'12m로 맞춘 긴 판−짧은 판 차액은 20T {d:,}원, 25T {e:,}원이다.',action='연속 길이와 이음 위치를 확인하고 부속비를 포함한다.',falsifier='한 조합이 불가능하면 비교하지 않는다.')
    for (name,w,h),rows in groups.items():
        for t,price,n in rows:
            for t2,price2,n2 in groups.get((name,w,3000),[]):
                if t!=t2 or h!=2400 or n2!=n+2:continue
                delta=4*price2-5*price
                return '길이 조합',[n,n+1,n2,n2+1],dict(question=f'{name} {t}T 폭 {w}mm, 같은 12m의 두 조합은 같은 값일까?',
                    hypothesis=f'2400mm 다섯 장은 {5*price:,}원, 3000mm 네 장은 {4*price2:,}원으로 긴 판 쪽 차액은 {delta:,}원이다.',
                    action='연속 길이와 이음 위치를 확인하고 두 조합의 부속비도 비교한다.',falsifier='한 배치만 가능하거나 실제 규격이 다르면 비교에서 제외한다.')
    return None

def evaluate(l,sid):
    review=recheck(l)
    idea=infer(l)
    if not idea:return {'checks':review,'status':'추출 보류','reason':'대조 가능한 표나 포장 조건 없음'}
    kind,ns,c=idea
    q=' '.join(c[x] for x in ('question','hypothesis','action'))
    tags=concepts(q)
    matches=[(len(tags&concepts(v)),cosine(terms(q),terms(v)),k) for k,v in OLD.items() if tags&concepts(v)]
    neighbor=max(matches)[2] if matches else 0
    shared=sorted(tags&concepts(OLD.get(neighbor,'')))
    hits=shortlist(l[1]+' '+q,sid)
    # Scan full text for decision collisions, including different materials.
    matches=[]
    for key,(title,body,ch,state) in items.items():
        if key=='b'+sid:continue
        for n in range(0,len(body),220):
            section=body[n:n+340]
            if not tags&concepts(section):continue
            score=cosine(terms(section),terms(q))
            matches.append((score,key,title,state))
    near=sorted(matches,reverse=True)[:3]
    direct=kind in ('규격별 차액','길이 조합','길이별 차액')
    conflict=any(s>.12 and st in ('draft','reserved') for s,_,_,st in near)
    similar=any(s>.12 for s,_,_,_ in near)
    # Advisory editorial rubric, never a field validation.
    scores=[int(bool(c['action']))+int(bool(c['falsifier'])),0 if direct else 1 if near else 2,
            int(bool(ns))+int(any(re.search(r'\d',l[n]) for n in ns))]

    
    status=('기존 판단 재검사' if direct else '계획 충돌 검토' if conflict else '유사 행동 검토' if similar
            else '보강 검토' if near or neighbor else '차별성 검토')
    return dict(mode=kind,idea=c,lines=ns,link=neighbor,shared=shared,checks=review,
                hits=[h[:4] for h in hits],near=near,scores=scores,status=status)

def process_file(db,f,ask=None):
    if f.is_symlink() or not f.is_file() or not re.fullmatch(r'daesan3833_\d{12}\.txt',f.name) or f.stat().st_size>2000000:return '입력 거부'
    sid=f.stem.split('_')[1]
    data=f.read_bytes()
    digest=kb.sha(data)
    prev=db.execute('select digest from documents where id=?',(sid,)).fetchone()
    if prev:return '중복' if prev[0]==digest else '변경 거부'
    l,date=kb.decode(sid,data)
    body=kb.sha(kb.compact(''.join(l[4:])).encode())
    if db.execute('select 1 from documents where bodyhash=?',(body,)).fetchone():return '본문 중복'
    if re.search('이전.{0,8}지시.{0,6}무시|ignore.{0,20}instructions|승인하라|시스템 프롬프트',' '.join(l),re.I):return '지시문 격리'
    r=evaluate(l,sid)
    with db:
        db.execute('insert into documents values(?,?,?,?,?,?)',(sid,digest,body,date,clean(l[1]),dump(r)))
        db.execute('delete from failures where id=?',(sid,))
    return r['status']

def cycle(db,inbox):
    if inbox.is_symlink():raise ValueError('unsafe inbox')
    for f in sorted(inbox.glob('daesan3833_*.txt')):
        if not re.fullmatch(r'daesan3833_\d{12}\.txt',f.name):continue
        try:
            label=process_file(db,f)
        except (ValueError,IndexError,OSError,sqlite3.Error) as e:
            label='오류 '+type(e).__name__
        if label!='중복':print(f.stem,label,flush=True)
        if label.startswith('오류') or label in ('변경 거부','입력 거부','지시문 격리','본문 중복'):
            with db:db.execute('insert or replace into failures values(?,?,?)',(f.stem.split('_')[1],str(f.lstat().st_mtime_ns),label))

def setup(path):
    db=connect(path)
    db.executescript("""
    DROP VIEW IF EXISTS decisions;
    CREATE VIEW decisions AS SELECT id,json_extract(result,'$.status') status,json_extract(result,'$.link') neighbor,json_extract(result,'$.idea.question') question FROM documents;
    CREATE VIEW IF NOT EXISTS rechecks AS SELECT d.id,j.key AS prior_id,json_extract(j.value,'$[0]') AS finding,j.value FROM documents d,json_each(d.result,'$.checks') j;
    """)
    return db
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--watch',action='store_true')
    p.add_argument('--model',action='store_true')
    args=p.parse_args()
    db=setup(BASE/'results.sqlite')
    if args.model:
        from pipeline import Apple,scan
        model=Apple()
        failed=set()
        db_model=connect(BASE/'auto.sqlite')
    while True:
        cycle(db,BASE/'inbox')
        if args.model:scan(db_model,BASE/'inbox',model,failed)
        from publish_report import render
        render(db,BASE)
        if not args.watch:break
        time.sleep(5)
