"""Read-only local comparison. Run from repository root with Python 3.9+."""
import csv
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

root = Path.home() / "LLMWiki/daesan-wiki-sync"
ledger = Path("outputs/field-edge-materials/full-pass/source-ledger.jsonl")
allowed = {"review_card_sections_read_and_routed", "review_card_full_text_read_and_routed",
           "summary_body_reviewed_selected_with_limits"}
questions = {
    "0182ca89": "합판 한 장 내일 아침에 바로 찾으러 가도 될까요",
    "373824b9": "간살 주문 제작할 때 무늬랑 몇 개 필요한지 알려주면 가격과 입고일을 알 수 있나요",
    "6f1ea9b1": "약속한 시간에 자재가 안 오고 연락도 없으면 어디까지 확인해야 하나요",
    "8b70257f": "판재 치수는 문자로 보냈는데 재단해서 언제 찾을 수 있나요",
    "ab9ab178": "엣지 필름 이 번호로 한 롤 지금 있나요",
    "c5ff1ed2": "물건은 받았는데 명세서가 안 왔어요 다시 받을 수 있나요",
    "d50e00a4": "코너 기둥 사이즈랑 견적에 적힌 가격이 맞나요",
}

def norm(text):
    return unicodedata.normalize("NFC", text).casefold()

def tokens(text):
    text = re.sub("[^가-힣a-z0-9]", "", norm(text))
    return Counter(text[i:i+2] for i in range(len(text)-1))

records = {r["sha256"]: r for r in map(json.loads, ledger.read_text().splitlines()) if "calls/" in r["path"]}
cache = json.loads((root/".llm-wiki/ingest-cache.json").read_text())["entries"]
docs = {}
relations = defaultdict(set)
for source, entry in cache.items():
    if not source.startswith("calls/"):
        continue
    raw = (root/"raw/sources"/source).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    record = records[digest]
    if record["status"] not in allowed:
        continue
    key = Path(source).stem[:8] if source.endswith("-review.md") else digest
    pages = {(root/f).read_text() for f in entry["filesWritten"] if f.startswith("wiki/sources/")}
    page, = [s for s in pages if norm(source) in norm(s)]
    body = page.split("---", 2)[-1]
    docs[key] = [tokens(raw.decode()), tokens(body)]
    for link in re.findall(r"\[\[([^\]|#]+)", body):
        relations["link", norm(link)].add(key)
    for topic in record["candidate_edges"]:
        relations["topic", topic].add(key)
assert len(docs)==276 and questions.keys() <= docs.keys()
df = Counter()
for raw, page in docs.values():
    df.update(raw.keys() | page.keys())
idf = {k:1+math.log((len(docs)+1)/(v+1)) for k,v in df.items()}

def score(query, text):
    dot = sum(query[k]*text[k]*idf[k]**2 for k in query.keys() & text.keys())
    return dot / (math.sqrt(sum((idf[k]*v)**2 for k,v in text.items())) or 1)

def order(values):
    return sorted(values, key=lambda k:(-values[k],k))

def expand(base, kind):
    result = base.copy()
    seeds = set(order(base)[:5])
    for (relation, _), members in relations.items():
        if relation != kind or len(members)<2:
            continue
        for seed in members & seeds:
            for other in members - {seed}:
                result[other] += 0.3*base[seed]/(len(members)-1)
    return result

def rank(scores, target):
    return order(scores).index(target)+1 if scores[target]>0 else None

import random
import sys

pool = []
rows = []
for target, question in questions.items():
    q = tokens(question)
    raw, wiki = [{k:score(q,d[i]) for k,d in docs.items()} for i in range(2)]
    both = {k:max(raw[k],wiki[k]) for k in docs}
    modes = [wiki,both,expand(both,"link")]
    candidates = order(modes[-1])[:5]
    random.Random(16+len(rows)).shuffle(candidates)
    pool.append(dict(question=question, candidates=candidates))
    rows.append([target,question,*[rank(s,target) for s in modes]])
with Path(__file__).with_name("ranks.csv").open("w") as stream:
    writer = csv.writer(stream)
    writer.writerow(["id","question","wiki","raw_wiki","shared_links"])
    writer.writerows(rows)
for row in rows:
    print(row[0],row[2:])
print("top 5", [sum(bool(v and v<=5) for v in col) for col in list(zip(*rows))[2:]])
if len(sys.argv)>1:
    Path(sys.argv[1]).write_text(json.dumps(pool,ensure_ascii=False,indent=2))
