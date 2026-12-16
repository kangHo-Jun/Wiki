from pathlib import Path
import json,hashlib,sqlite3,re
base=Path(__file__).resolve().parent
root=Path.home()/'LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog'
def read(name):return json.loads((base/(name+'.json')).read_text())
def save(name,data): (base/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
def lines(sid):return ['']+(root/('daesan3833_'+sid+'.txt')).read_text().splitlines()
