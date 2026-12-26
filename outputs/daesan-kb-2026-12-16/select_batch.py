from pathlib import Path
import hashlib,json,re
here=Path(__file__).resolve().parent
root=Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'
prev=here.parent/'daesan-hybrid-2026-12-16'
excluded=set()
for r in json.loads((prev/'sample.json').read_text()):excluded.add(r['id'])
for base in ['outputs/daesan-ab-2026-12-16','outputs/daesan-blind-2026-12-16','outputs/daesan-schema-eval-2026-11-24','outputs/daesan-phase6-2026-12-16','outputs/daesan-retrieval-2026-12-15','docs/knowledge-expansion','docs/audits']:
    for f in (here.parent.parent/base).rglob('*'):
        if f.suffix in {'.md','.json','.py','.jsonl'}:
            excluded.update(re.findall(r'(?<!\d)22\d{10}(?!\d)',f.read_text(errors='ignore')))
pool=[]
for f in sorted(root.glob('daesan3833_*.txt')):
    key=f.stem.split('_')[-1]
    if key in excluded: continue
    raw=f.read_bytes()
    pool.append(dict(id=key,sha256=hashlib.sha256(raw).hexdigest()))
pool.sort(key=lambda r:r['sha256'])
print(len(pool))
assert len(pool)>=16
with (here/'batch.json').open('x') as stream:
    json.dump(pool,stream,indent=2)
