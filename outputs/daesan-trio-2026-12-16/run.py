from common import *
import subprocess,tempfile,sys,time
model=sys.argv[1]
for n,p in enumerate(read('prompts'),1):
 name=f'{model}{n}'
 if (base/(name+'.json')).exists():continue
 with tempfile.TemporaryDirectory() as d:
  if model=='apple': cmd=[str(base/'local')];p=json.dumps(p,ensure_ascii=False)
  if model=='claude':cmd=['claude','-p','--tools','','--strict-mcp-config','--disable-slash-commands','--no-session-persistence','--setting-sources','','--output-format','json']
  if model=='codex':cmd=['codex','exec','--ephemeral','--ignore-user-config','--skip-git-repo-check','--sandbox','read-only','-o',d+'/out','-']
  try:
   start=time.time()
   v=subprocess.run(cmd,input=p+'\n',capture_output=True,text=True,cwd=d,timeout=130)
   if v.returncode:
    print(name,'failed',v.returncode, re.findall('(?i)unauthorized|permission denied|not permitted|network|connection|sign.in|not logged|invalid|limit|error|sandbox|failed',v.stdout+v.stderr)[:12],flush=True)
    break
   text=v.stdout
   meta={}
   if model=='codex':
    text=Path(d+'/out').read_text()
    meta['model']=re.findall('(?m)^model: (.+)$',v.stderr)[:1]
   if model=='claude':
    v=json.loads(text)
    text=v['result']
    meta['model']=list(v.get('modelUsage',{}))
   out=json.loads(text.strip().removeprefix('```json').removesuffix('```').strip())
   if 'error' in out:print(name,'generation failed',flush=True);break
   save(name,{'response':out,'seconds':round(time.time()-start,2),**meta})
   print(name,'saved',meta,flush=True)
  except Exception as e:
   print(name,type(e).__name__,flush=True)
   break
