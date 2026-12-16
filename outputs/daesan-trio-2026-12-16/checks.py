from common import *
import sys
sys.path.append(str(base.parent/'daesan-auto-2026-12-16'))
from indexing import items
print({p:sum(i.startswith(p) for i in items) for p in 'pbw'})
for n,(k,ns) in enumerate(read('cases').items()):
 prompt=read('prompts')[n]
 assert json.loads(prompt.split('발췌 ')[-1])=={str(i):lines(k)[i] for i in ns}
 print(n+1,k,hashlib.sha256(prompt.encode()).hexdigest())
for phrase in ['상부','경첩','하도','투명코팅','커튼박스','스피커','대리석보드','콘보드']:
 print(phrase,[(p,sum(i.startswith(p) and phrase in v[1].replace(' ','') for i,v in items.items())) for p in 'pbw'])
