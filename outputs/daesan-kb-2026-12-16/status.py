from kb import BASE,sqlite3,json
db=sqlite3.connect((BASE/'knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
out=['# 대산 지식별 재검사 현황','','편집 판정은 이전 심사 결과다. 재검사는 원문이 추가될 때 별도로 누적한다.','','|번호|질문|편집|재검사|횟수|','|---|---|---|---|---|']
for k,q,label,st,n in db.execute('select id,question,editorial,check_state,(select count(*) from events where k=id) from knowledge order by id'):
    out.append(f'|{k}|{q}|{label}|{st}|{n}|')
out+=['','## 근거와 자동 판정 내역','','행 번호는 원문의 제목을 1행으로 센다. 관련후보는 검색 결과이고, 조건부족의 미검출 목록은 검사에 사용한 패턴이다.']
for k,q,f,a,l,g in db.execute('select id,question,fact,action,limits,gap from knowledge order by id'):
    out+=['',f'### {k}. {q}','','**이전 원안** '+f,'','**행동 제안** '+a,'','**기존 한계** '+l,'','**확인 과제** '+g,'']
    for s,date,r,loc,data in db.execute("select id,issued,relation,loc,findings from evidence join sources on source=id where k=? order by phase,issued,id",(k,)):
        note=''
        if r!='기준':
            d=json.loads(data)
            if 'delta' in d: note=' · 차액 '+str(d['delta'])+'원'
            if 'absent' in d: note=' · 미검출 '+', '.join(d['absent'])
        out.append(f'- {r} · [{date} 글 {s}](https://blog.naver.com/daesan3833/{s}) · {loc}행{note}')
(BASE/'status.md').write_text('\n'.join(out)+'\n')
