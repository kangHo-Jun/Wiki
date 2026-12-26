import sqlite3,json
def render(db,base):
    model={}
    if (base/'auto.sqlite').is_file():
        con=sqlite3.connect((base/'auto.sqlite').as_uri()+'?mode=ro',uri=True)
        model={i:(h,json.loads(v)) for i,h,v in con.execute('select id,digest,result from documents')}
        con.close()
    out=['# 격리 입력 심사 결과','','점수 순서는 행동·반증 절차, 기존 판단과의 차이, 숫자 근거다. 각 0~2점의 편집용 신호다. 과거 단가이며 자동 발행 승인은 없다.']
    for sid,h,title,date,data in db.execute('select id,digest,title,issued,result from documents order by id'):
        r=json.loads(data)
        out+=['',f'## [{title}]('+'https://blog.naver.com/daesan3833/'+sid+')',date+' · '+r['status']]
        if 'idea' in r:
            c=r['idea']
            out+=['', '**'+c['question']+'**','',c['hypothesis'],'',c['action'],'','적용 한계 — '+c['falsifier'],
             '',f"행 {r['lines']} · 비교 후보 {r['link'] or '없음'} · {', '.join(r['shared'])} · {r['scores']}"]
            seen=set()
            for _,k,t,state in r['near']:
                if k in seen:continue
                seen.add(k)
                out+=['- 유사 행동 검색 결과 《'+t+'》 '+state]
        out+=['','등록 가설 재검사']
        for k,(result,loc,details) in r['checks'].items():
            if result=='관련 단서 부족':continue
            out+=['- '+k+'번 '+result+' '+str(loc)+'행 '+json.dumps(details,ensure_ascii=False)]
        out+=['- 나머지 항목은 관련 단서 부족']
        if sid in model and model[sid][0]==h:
            m=model[sid][1]
            out+=['','모델 별도 검토 — '+m['status']+' · '+', '.join(m['reasons'])+' (모델이 고른 링크는 미승인)']
        else:out+=['','모델 추가 심사 결과 없음']
    path=base/'report.md'
    value='\n'.join(out)+'\n'
    if not path.exists() or path.read_text()!=value:path.write_text(value)
