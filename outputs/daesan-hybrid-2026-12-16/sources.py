from pathlib import Path
import json,hashlib,re
base=Path(__file__).resolve().parent
docs={}
for i,r in enumerate(json.loads((base/'sample.json').read_text())):
 b=(Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'/('daesan3833_'+r['id']+'.txt')).read_bytes()
 assert hashlib.sha256(b).hexdigest()==r['sha256']
 docs[chr(65+i)]=['']+b.decode().splitlines()
if __name__=='__main__':
 for k,l in docs.items():print(k,len(l),l[1][:75])
