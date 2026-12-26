from sources import *
old=json.loads((base.parent/'daesan-blind-2026-12-16/sample.json').read_text())
new=json.loads((base/'sample.json').read_text())
for field in ('id','sha256'):
 s={r[field] for r in new}
 assert len(s)==16 and not s.intersection(r[field] for r in old)
# Independent arithmetic, no inference of product compatibility.
c=docs['C']
assert c[34]==c[37]
t,w,h=map(int,re.findall(r'\d+',c[34]))
diff=int(c[38].replace(',',''))-int(c[35].replace(',',''))
assert (t,w*h,diff,diff*10)==(4,2880000,16000,160000)
m=docs['M']
assert '대형 두께 15T' in m[22] and m[80].endswith('x 12')
assert '24T는 400mm' in docs['N'][14] and all(docs['N'][i].startswith('25T') for i in [37,39])
print('16 unique, prior overlap 0, C delta',diff,'M and N discrepancies present')
index=['|코드|발행일|원문|','|---|---|---|']
for (k,l),r in zip(docs.items(),new):
 index.append(f"|{k}|{l[2][5:]}|[{l[1][4:]}](https://blog.naver.com/daesan3833/{r['id']})|")
(base/'index.md').write_text('\n'.join(index)+'\n')
