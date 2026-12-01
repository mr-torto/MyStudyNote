from pathlib import Path
import sys,subprocess,json,hashlib,datetime,os
root=Path(__file__).resolve().parent
skill=Path('/Users/yiyanggui/.codex/skills/perfetto-performance-analysis')
py='/opt/homebrew/bin/python3';tp='/tmp/cyberui-perfetto-runtime/trace_processor/99234d73fe356bf7edf6b2cb7afcf2a9eefc5368/mac-arm64/trace_processor_shell'
name=sys.argv[1];q=root/(name+'.sql');o=root/(name+'.json');env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
g=subprocess.run([py,str(skill/'scripts/perfetto_sql_guardrails.py'),str(q),'--format','json'],capture_output=True,text=True,env=env)
(root/(name+'.guardrails.json')).write_text(g.stdout)
if g.returncode:print(g.stdout,g.stderr);sys.exit(g.returncode)
start=datetime.datetime.now(datetime.timezone.utc).isoformat()
r=subprocess.run([py,str(skill/'scripts/perfetto_query.py'),str(root/'trace.sanitized.pftrace'),'--sql-file',str(q),'--trace-processor',tp,'--output',str(o),'--timeout','120'],capture_output=True,text=True,env=env)
(root/(name+'.log')).write_text(r.stderr)
if r.returncode:print(r.stderr);sys.exit(r.returncode)
rows=json.loads(o.read_text());receipt={'evidence_id':name,'trace':json.loads((root/'sanitization.json').read_text()),'sql_path':str(q),'sql_sha256':hashlib.sha256(q.read_bytes()).hexdigest(),'processor':json.loads((root/'processor.json').read_text()),'execution_utc':start,'row_count':len(rows),'parameters':{},'result_path':str(o),'truncated':False}
(root/(name+'.provenance.json')).write_text(json.dumps(receipt,indent=2))
print(name,'rows',len(rows));print(json.dumps(rows,ensure_ascii=False)[:int(sys.argv[2]) if len(sys.argv)>2 else 9000])
