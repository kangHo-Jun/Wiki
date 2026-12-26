from common import *
import tempfile,time,subprocess
def invoke(model,prompt):
    cache=base/'cache'
    cache.mkdir(exist_ok=True)
    key=sha((model+prompt).encode())
    path=cache/(key+'.json')
    if path.exists():return json.loads(path.read_text())
    with tempfile.TemporaryDirectory() as d:
        if model=='codex':
            cmd=['codex','exec','--ephemeral','--ignore-user-config','--skip-git-repo-check','--sandbox','read-only','-o',d+'/out','-']
        else:
            cmd=['claude','-p','--tools','','--strict-mcp-config','--disable-slash-commands','--no-session-persistence','--setting-sources','','--output-format','json']
        start=time.time()
        r=subprocess.run(cmd,cwd=d,input=prompt+'\n',text=True,capture_output=True,timeout=90 if model=="claude" else 300)
        if r.returncode:
            print('CLI failure',model,re.findall(r'(?i)rate limit|usage limit|hit your limit|resets [^"\n]{1,40}|not logged in|invalid api key|unauthorized|quota|authentication|overloaded|unknown option|connection error|out of credits|credit balance|limit reached|limit exceeded',r.stdout+r.stderr)[:4],flush=True)
            raise RuntimeError(model+' CLI exit '+str(r.returncode))
        if model=='codex':
            text=Path(d+'/out').read_text()
            m=re.findall('(?m)^model: (.+)$',r.stderr)[:1]
        else:
            obj=json.loads(r.stdout)
            text=obj['result']
            m=list(obj.get('modelUsage',{}))
        data=json.loads(text.strip().removeprefix('```json').removesuffix('```').strip())
        rec=dict(data=data,model=m,seconds=round(time.time()-start,2),digest=key)
        temp=path.with_suffix('.part')
        temp.write_text(blob(rec))
        temp.replace(path)
        return rec
