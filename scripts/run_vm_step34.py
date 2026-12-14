"""VM3/4 SSH orchestrator. Interactive credentials, pinned VM1 host keys."""
import argparse
import concurrent.futures
import datetime as dt
import getpass
import json
from pathlib import Path
import shlex
import sys

from prepare_vm_step2 import connect, remote_command, ROOT, REMOTE

def session(password):
    """Task-scoped interactive JSON commands; no secret written to disk."""
    clients={}
    stamp=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime('%Y%m%d_%H%M%S')
    dest=ROOT/'data/manifests'/('vm_step'+SESSION_STAGE+'_session_'+stamp+'.json')
    events=[]
    print('SESSION_READY',flush=True)
    try:
        for line in sys.stdin:
            try:
                spec=json.loads(line)
                if spec.get('op')=='exit':break
                name=spec.get('node','master')
                if name not in clients:clients[name]=connect(name,password)
                client=clients[name]
                if spec.get('op')=='copy_journal_to_missing_slave2':
                    # Copy an existing stopped-quorum journal into the absent third directory.
                    source=clients.get('slave1')
                    if source is None:source=clients.setdefault('slave1',connect('slave1',password))
                    target=clients.get('slave2')
                    if target is None:target=clients.setdefault('slave2',connect('slave2',password))
                    src='/usr/local/hadoop/tmp/dfs/jn/mycluster'
                    dst=src
                    left=source.open_sftp();right=target.open_sftp()
                    import stat,hashlib
                    copied=[]
                    try:
                        try:right.stat(dst);raise RuntimeError('Target journal already exists')
                        except FileNotFoundError:pass
                        for parent in ['/usr/local/hadoop/tmp/dfs/jn']:
                            try:right.stat(parent)
                            except FileNotFoundError:right.mkdir(parent)
                        def walk(a,b):
                            right.mkdir(b)
                            for entry in left.listdir_attr(a):
                                x=a+'/'+entry.filename;y=b+'/'+entry.filename
                                if stat.S_ISDIR(entry.st_mode):walk(x,y)
                                elif stat.S_ISREG(entry.st_mode):
                                    with left.open(x,'rb') as f:content=f.read()
                                    with right.open(y,'wb') as f:f.write(content)
                                    with right.open(y,'rb') as f:actual=f.read()
                                    if content!=actual:raise RuntimeError('Journal transfer mismatch '+y)
                                    copied.append({'name':y,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()})
                                else:raise RuntimeError('Unexpected journal entry type')
                        walk(src,dst)
                        result={'exit_code':0,'stdout':'COPIED_AND_VERIFIED '+str(len(copied))+' journal files to previously absent slave2 directory','stderr':'','files':copied}
                    finally:left.close();right.close()
                elif spec.get('op')=='download':
                    target=(ROOT/spec['local']).resolve();source=spec['remote']
                    if not target.is_relative_to(ROOT.resolve()) or not source.startswith(REMOTE+'/'):raise ValueError('Invalid download')
                    target.parent.mkdir(parents=True,exist_ok=True)
                    sftp=client.open_sftp()
                    try:sftp.get(source,str(target))
                    finally:sftp.close()
                    result={'exit_code':0,'stdout':'DOWNLOADED '+str(target),'stderr':''}
                elif spec.get('op')=='upload':
                    src=(ROOT/spec['local']).resolve();target=spec['remote']
                    if not src.is_relative_to(ROOT.resolve()) or not target.startswith(REMOTE+'/') or '/..' in target:raise ValueError('Invalid scoped upload')
                    sftp=client.open_sftp()
                    try:
                        p=''
                        for part in target.split('/')[1:-1]:
                            p+='/'+part
                            try:sftp.stat(p)
                            except FileNotFoundError:sftp.mkdir(p)
                        try:
                            with sftp.open(target,'rb') as f:previous=f.read()
                            if previous!=src.read_bytes():raise ValueError('Existing target differs; version filename: '+target)
                        except FileNotFoundError:sftp.put(str(src),target)
                    finally:sftp.close()
                    result={'exit_code':0,'stdout':'UPLOADED '+target,'stderr':''}
                else:
                    result=remote_command(client,spec['command'],spec.get('timeout',45))
                event={'recorded_at':dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds'),'request':spec,**result}
                events.append(event)
                dest.write_text(json.dumps({'events':events},ensure_ascii=False,indent=2).replace(password,'[REDACTED]')+'\n',encoding='utf-8')
                shown={k:v for k,v in event.items() if k!='request'}
                if 'files' in shown:shown['files']='%s verified files (details saved in record)'%len(shown['files'])
                shown['stdout']=shown.get('stdout','')[-spec.get('display_limit',9000):]
                print(json.dumps(shown,ensure_ascii=False).replace(password,'[REDACTED]'),flush=True)
            except Exception as exc:
                print('SESSION_ERROR '+str(exc).replace(password,'[REDACTED]'),flush=True)
    finally:
        for client in clients.values():client.close()
        print('SAVED '+str(dest),flush=True)

PROBE = r'''python - <<'PY'
import os,json,glob,hashlib,xml.etree.ElementTree as E
r={}
for name in ['hdfs-site.xml','core-site.xml','yarn-site.xml','mapred-site.xml']:
 p='/usr/local/hadoop/etc/hadoop/'+name
 props={x.findtext('name'):x.findtext('value') for x in E.parse(p).findall('property')}
 r[name]={k:v for k,v in props.items() if not any(t in k.lower() for t in ['password','secret','token'])}
for path in ['/usr/local/hadoop/tmp/dfs/name/current','/usr/local/hadoop/tmp/dfs/jn/mycluster/current','/usr/local/hadoop/tmp/dfs/data/current','/usr/local/zookeeper-3.8.0/conf/zoo.cfg']:
 if os.path.isdir(path):
  r[path]=[{'name':n,'bytes':os.stat(path+'/'+n).st_size,'sha256':hashlib.sha256(open(path+'/'+n,'rb').read()).hexdigest() if os.path.isfile(path+'/'+n) else None,'text':open(path+'/'+n).read().decode('utf-8','replace').strip() if n in ['VERSION','seen_txid'] else None} for n in sorted(os.listdir(path))]
 elif os.path.isfile(path):
  r[path]=[l.strip() for l in open(path) if l.strip() and not l.lstrip().startswith('#')]
 else:r[path]={'exists':False}
print(json.dumps(r,sort_keys=True))
PY
free -m
/usr/local/jdk1.8.0_361/bin/jps -l
ss -lnt
for f in /usr/local/hadoop/etc/hadoop/hadoop-env.sh /usr/local/hadoop/etc/hadoop/yarn-env.sh /usr/local/zookeeper-3.8.0/bin/zkEnv.sh; do
  echo "MEMORY_SETTINGS $f"
  grep -E '^[^#]*(HEAP|HADOOP_.*OPTS|YARN_.*OPTS|ZK_SERVER_HEAP)' "$f" | head -n 20
done'''

def main():
    global SESSION_STAGE
    parser=argparse.ArgumentParser()
    parser.add_argument('--action',choices=['probe','command','deploy','plan','session'],required=True)
    parser.add_argument('--node',choices=['master','slave1','slave2'],default='master')
    parser.add_argument('--command')
    parser.add_argument('--local')
    parser.add_argument('--remote')
    parser.add_argument('--timeout',type=int,default=45)
    parser.add_argument('--plan')
    parser.add_argument('--stage',choices=['34','56','7'],default='34',help='Evidence filename stage; SSH behavior unchanged')
    args=parser.parse_args()
    SESSION_STAGE=args.stage
    password=getpass.getpass('VM SSH password (not saved): ')
    if args.action=='session':
        session(password)
        return 0
    events=[]
    def run(name,cmd):
        client=connect(name,password)
        try:
            r=remote_command(client,cmd,args.timeout)
            return {'node':name,'command':cmd,**r}
        finally:client.close()
    if args.action=='plan':
        plan=json.loads((ROOT/args.plan).read_text(encoding='utf-8'))
        for step in plan:
            if step.get('parallel'):
                with concurrent.futures.ThreadPoolExecutor(3) as pool:
                    results=list(pool.map(lambda s:run(s['node'],s['command']),step['parallel']))
            else:results=[run(step.get('node','master'),step['command'])]
            events.extend(results)
            for event in results:
                print(event['node']+' rc='+str(event['exit_code'])+' '+event.get('stdout','')[-3000:],flush=True)
            if any(x['exit_code']!=0 for x in results):break
    elif args.action=='probe':
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            events=list(pool.map(lambda n:run(n,PROBE),['master','slave1','slave2']))
    elif args.action=='command':
        events=[run(args.node,args.command)]
    else:
        src=Path(args.local).resolve();dst=args.remote
        if not src.is_relative_to(ROOT.resolve()) or not dst.startswith(REMOTE+'/') or '/..' in dst:
            raise SystemExit('Deployment path outside project')
        client=connect(args.node,password)
        try:
            sftp=client.open_sftp()
            try:
                parts=dst.split('/'); p=''
                for part in parts[1:-1]:
                    p+='/'+part
                    try:sftp.stat(p)
                    except FileNotFoundError:sftp.mkdir(p)
                try:
                    with sftp.open(dst,'rb') as f:old=f.read()
                    if old!=src.read_bytes():raise RuntimeError('Different existing file; use a versioned name: '+dst)
                except FileNotFoundError:
                    sftp.put(str(src),dst)
                events=[{'node':args.node,'uploaded':dst,'bytes':src.stat().st_size,'exit_code':0}]
            finally:sftp.close()
        finally:client.close()
    stamp=dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    report={'recorded_at':stamp.isoformat(timespec='seconds'),'action':args.action,'events':events}
    serialized=json.dumps(report,ensure_ascii=False,indent=2).replace(password,'[REDACTED]')
    out=ROOT/'data/manifests'/('vm_step34_%s_%s.json'%(args.action,stamp.strftime('%Y%m%d_%H%M%S')))
    out.write_text(serialized+'\n',encoding='utf-8')
    print('SAVED '+str(out),flush=True)
    for e in events:
        display={k:v for k,v in e.items() if k!='command'}
        for k in ['stdout','stderr']:
            if k in display and len(display[k])>10000:display[k]=display[k][-10000:]
        print(json.dumps(display,ensure_ascii=False).replace(password,'[REDACTED]'),flush=True)
    return int(any(e['exit_code']!=0 for e in events))

if __name__=='__main__':sys.exit(main())
