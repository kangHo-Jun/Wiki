from search import *
def value(k,n):
 return int(re.sub('[^0-9]','',docs[k][n]))
a=[value('A',n)*m for n,m in [(33,5),(35,4),(37,5),(39,4)]]
assert a==[67500,71200,104000,104000]
delta=[value('P',p)-value('C',c) for p,c in [(24,49),(22,51),(20,53)]]
assert delta==[300,600,300]
assert value('D',54)*2-value('D',59)==38000
_,w,h=map(int,re.findall(r'\d+',docs['F'][37]))
n=value('F',39)
assert (2400*1200-w*h*n,2400-w*n)==(13000,50)
print('rechecked 1,2,8,9',delta,a)
for q,id in [('방염 합판 스티커 번호만 있으면 필증을 조회할 수 있을까','p0de35'),('석고보드 대량 발주 파렛트와 번들 구분','p17d91'),('OSB 합판 11.1T 규격별 장당 단가','p16514')]:
 assert next(k for s,k in rank(q) if k[0]=='p').startswith(id)
print('retrieval sanity 3/3')
for s in ['절단면','재단비','장수','스크랩아트','합성목','멀바우','방부목']:
 print(s,[(p,sum(k.startswith(p) and s in v[1].replace(' ','') for k,v in items.items())) for p in 'pbw'])
