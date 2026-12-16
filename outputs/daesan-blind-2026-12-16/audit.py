"""Post-review regression checks, scoped to this frozen trial."""
from pathlib import Path
import hashlib,json,re,copy
base=Path(__file__).resolve().parent
def read(name):
    return json.loads((base/(name+'.json')).read_text())
raw={}
for item in read('sample'):
    b=(Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'/('daesan3833_'+item['id']+'.txt')).read_bytes()
    assert hashlib.sha256(b).hexdigest()==item['sha256']
    raw[item['id']]=b.decode().splitlines()
for sid,rows,_ in read('controls'):
    assert all(raw[sid][n-1].strip() for n in rows)
def audit(data):
    ref={e['id']:e for e in data['evidence']}
    assert len(ref)==len(data['evidence'])
    for e in ref.values():
        lines=raw[e['source'].split(':')[1]]
        assert e['excerpt']=='\n'.join(lines[n-1] for n in e['lines'])
    result={}
    for idea in data['insights']:
        assert all(link['evidence'] in ref for link in idea['links'])
        if idea['status']!='후보': continue
        linkids={link['evidence'] for link in idea['links']}
        result[idea['id']]={ref[i]['source'] for i in linkids}
    assert result=={'ceiling-spacing':{'blog:222471921023','blog:222477393301'},
                    'bundle-count':{'blog:222833768925'},'stucco-thickness':{'blog:222231770368'}}
data=read('validated')
audit(data)
for attack in ('remove','swap','edit','promote'):
    d=copy.deepcopy(data)
    links=d['insights'][0]['links']
    if attack=='remove': links.pop(0)
    if attack=='swap': links[0]['evidence']='bundle-count-1'
    if attack=='edit': d['evidence'][0]['excerpt']+='mm'
    if attack=='promote': d['insights'][1]['status']='후보'
    try: audit(d)
    except AssertionError: print('rejected',attack)
    else: raise RuntimeError(attack)
def number(sid,n,pattern):
    return int(re.fullmatch(pattern,raw[sid][n-1])[1].replace(',',''))
a,b,c,d=[number('222831132476',n,r'([0-9,]+)원') for n in (38,40,43,45)]
assert (c-a,d-b)==(-4900,1600)
units=[number('222833768925',n,r'.*1단/(\d+)개.*') for n in (27,33)]
assert units==[12,6]
print('verified: price deltas',c-a,d-b,'units',units,'links',len(data['evidence']))
