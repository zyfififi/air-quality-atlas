"""Read-only SSH inventory for the three authorized course VMs.

Password is requested interactively and is never stored. Commands are fixed,
bounded, and do not start/stop services or write project data on the VMs.
"""
import argparse
import base64
import concurrent.futures
import datetime as dt
import getpass
import hashlib
import json
from pathlib import Path
import shlex

import paramiko
import psutil

ROOT = Path(__file__).resolve().parents[1]
NODES = {"master": "master", "slave1": "slave1", "slave2": "slave2"}
HDFS = "/usr/local/hadoop/bin/hdfs"
YARN = "/usr/local/hadoop/bin/yarn"

XML_CHECK = r'''import os,json,xml.etree.ElementTree as E
sets={
 '/usr/local/hadoop/etc/hadoop/core-site.xml':['fs.defaultFS','hadoop.tmp.dir','ha.zookeeper.quorum'],
 '/usr/local/hadoop/etc/hadoop/hdfs-site.xml':['dfs.nameservices','dfs.ha.namenodes.mycluster','dfs.namenode.rpc-address.mycluster.nn1','dfs.namenode.rpc-address.mycluster.nn2','dfs.namenode.shared.edits.dir','dfs.replication','dfs.datanode.data.dir','dfs.namenode.name.dir','dfs.ha.automatic-failover.enabled'],
 '/usr/local/hadoop/etc/hadoop/yarn-site.xml':['yarn.resourcemanager.ha.enabled','yarn.resourcemanager.ha.rm-ids','yarn.resourcemanager.hostname.rm1','yarn.resourcemanager.hostname.rm2','yarn.nodemanager.resource.memory-mb','yarn.nodemanager.resource.cpu-vcores','yarn.scheduler.minimum-allocation-mb','yarn.scheduler.maximum-allocation-mb','yarn.nodemanager.local-dirs','yarn.nodemanager.log-dirs','yarn.nodemanager.vmem-check-enabled','yarn.nodemanager.pmem-check-enabled'],
 '/usr/local/hadoop/etc/hadoop/mapred-site.xml':['mapreduce.framework.name','mapreduce.map.memory.mb','mapreduce.reduce.memory.mb','yarn.app.mapreduce.am.resource.mb','mapreduce.jobhistory.address'],
 '/opt/module/hive/conf/hive-site.xml':['hive.metastore.uris','hive.execution.engine','hive.metastore.warehouse.dir','hive.server2.thrift.port','hive.server2.authentication','hive.exec.scratchdir','hive.tez.container.size']}
for path,keys in sorted(sets.items()):
 if not os.path.isfile(path):
  print(json.dumps({'path':path,'exists':False})); continue
 try:
  props={p.findtext('name'):p.findtext('value') for p in E.parse(path).findall('property')}
  print(json.dumps({'path':path,'properties':{k:props[k] for k in keys if k in props}},sort_keys=True))
 except Exception as e: print(json.dumps({'path':path,'error':str(e)}))
'''

AZ_CONFIG = r'''import os,json
roots=['/opt/software/azkaban/azkaban-exec','/opt/software/azkaban/azkaban-web']
keys=set(['mysql.host','mysql.port','mysql.database','executor.port','executor.host','executor.metric.reports','azkaban.webserver.url','jetty.port','jetty.ssl.port','jetty.use.ssl','azkaban.use.multiple.executors','azkaban.executorselector.filters','azkaban.executorselector.comparator.NumberOfAssignedFlowComparator','memCheck.enabled','azkaban.jobtype.plugin.dir'])
for root in roots:
 print(json.dumps({'directory':root,'exists':os.path.isdir(root)}))
 for rel in ['conf/azkaban.properties','plugins/jobtypes/commonprivate.properties','executor.port','executor.id']:
  path=os.path.join(root,rel)
  if not os.path.isfile(path): continue
  vals={}
  for line in open(path):
   s=line.strip()
   if not s or s.startswith('#'): continue
   if '=' in s:
    k,v=s.split('=',1)
    if k.strip() in keys: vals[k.strip()]=v.strip()
   elif rel in ['executor.port','executor.id'] and s.isdigit(): vals['value']=s
  print(json.dumps({'path':path,'properties':vals},sort_keys=True))
'''

def py(code):
    return "python -c " + shlex.quote(code)

BASE = [
 ("identity", "whoami; hostname; hostname -I; date -Is; timedatectl status; getconf _NPROCESSORS_ONLN; uname -r; cat /etc/centos-release", 15),
 ("resources", "free -m; swapon --show; uptime; ps -eo pid,user,comm,rss --sort=-rss | head -n 16", 15),
 ("disks", "df -hT; df -ih; lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT", 15),
 ("resolution", "getent hosts master slave1 slave2 Master Slave1 Slave2; sudo -n true && echo SUDO_NOPASSWD_OK", 15),
 ("java_processes", "/usr/local/jdk1.8.0_361/bin/java -version; /usr/local/jdk1.8.0_361/bin/jps -l; ps -eo user,comm | sort | uniq -c", 20),
 ("hadoop_version", "/usr/local/hadoop/bin/hadoop version", 25),
 ("python_paths", "command -v python; python --version; command -v python3; if command -v python3 >/dev/null; then python3 --version; fi; command -v hive; command -v beeline; command -v spark-submit; for p in /opt/module/hive /opt/module/datax /opt/module/flume /usr/local/spark /usr/local/hbase /usr/local/kafka /usr/local/sqoop /usr/local/zookeeper-3.8.0 /usr/local/phoenix; do if test -d \"$p\"; then ls -ld \"$p\"; else echo \"ABSENT $p\"; fi; done", 15),
 ("selected_xml", py(XML_CHECK), 15),
 ("azkaban_config", py(AZ_CONFIG), 15),
 ("listeners", "ss -lnt; systemctl is-active mysqld; systemctl is-active docker; systemctl is-active chronyd", 15),
 ("zookeeper_status", "/usr/local/zookeeper-3.8.0/bin/zkServer.sh status", 20),
]
EFFECTIVE_DEFAULTS = r'''import os,json,zipfile,xml.etree.ElementTree as E
groups=[('/usr/local/hadoop/share/hadoop/yarn','hadoop-yarn-common','yarn-default.xml',['yarn.nodemanager.resource.memory-mb','yarn.nodemanager.resource.cpu-vcores','yarn.scheduler.minimum-allocation-mb','yarn.scheduler.maximum-allocation-mb','yarn.nodemanager.local-dirs','yarn.nodemanager.log-dirs','yarn.nodemanager.pmem-check-enabled','yarn.nodemanager.vmem-check-enabled']),('/usr/local/hadoop/share/hadoop/mapreduce','hadoop-mapreduce-client-core','mapred-default.xml',['mapreduce.map.memory.mb','mapreduce.reduce.memory.mb','yarn.app.mapreduce.am.resource.mb'])]
for folder,prefix,member,keys in groups:
 for name in sorted(os.listdir(folder)):
  if not (name.startswith(prefix) and name.endswith('.jar')): continue
  path=os.path.join(folder,name)
  try:
   z=zipfile.ZipFile(path)
   props={p.findtext('name'):p.findtext('value') for p in E.fromstring(z.read(member)).findall('property')}
   print(json.dumps({'source':path+'!/'+member,'defaults':{k:props[k] for k in keys if k in props}},sort_keys=True))
   z.close(); break
  except KeyError: pass
'''

AZ_REGISTRY = r'''import os,subprocess,json
p='/opt/software/azkaban/azkaban-web/conf/azkaban.properties'
props={}
for line in open(p):
 s=line.strip()
 if s and not s.startswith('#') and '=' in s:
  k,v=s.split('=',1); props[k.strip()]=v.strip()
env=os.environ.copy()
env['MYSQL_PWD']=props.get('mysql.password','')
args=['mysql','--connect-timeout=5','--batch','--raw','-h',props.get('mysql.host','localhost'),'-P',props.get('mysql.port','3306'),'-u',props.get('mysql.user','azkaban'),props.get('mysql.database','azkaban'),'-e',"SELECT DATABASE() AS current_db, COUNT(*) AS registered_executors FROM executors; SELECT id,host,port,active FROM executors ORDER BY id;"]
try:
 p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
 out,err=p.communicate()
 print(json.dumps({'query':'SELECT executor count and id/host/port/active only','exit_code':p.returncode,'stdout':out,'stderr':err}))
except Exception as e: print(json.dumps({'error':str(e)}))
'''

def if_port(port, command):
    return "if ss -lnt | awk '{print $4}' | grep -Eq ':%s$'; then %s; else echo 'NOT_RUNNING: dependency port %s is not listening; functional query skipped'; fi" % (port, command, port)

CLUSTER = [
 ("name_resolution_ipv4", "for n in master slave1 slave2 Master Slave1 Slave2; do echo \"HOST $n\"; getent ahostsv4 \"$n\"; done; sed -n '/^[[:space:]]*[^#].*[Mm]aster/p; /^[[:space:]]*[^#].*[Ss]lave/p' /etc/hosts", 15),
 ("hdfs_getconf", "; ".join(HDFS + " getconf -confKey " + k for k in ['dfs.nameservices','dfs.replication','dfs.datanode.data.dir','dfs.namenode.shared.edits.dir','dfs.namenode.rpc-address.mycluster.master','dfs.namenode.rpc-address.mycluster.slave1']), 40),
 ("hdfs_ha", if_port(9000, HDFS + " haadmin -getAllServiceState"), 25),
 ("hdfs_safemode", if_port(9000, HDFS + " dfsadmin -safemode get"), 25),
 ("hdfs_report", if_port(9000, HDFS + " dfsadmin -report"), 30),
 ("hdfs_space", if_port(9000, HDFS + " dfs -df -h /; " + HDFS + " dfs -du -s -h /user/hadoop"), 35),
 ("yarn_ha", if_port(8033, YARN + " rmadmin -getAllServiceState"), 25),
 ("yarn_nodes", if_port(8088, YARN + " node -list -all"), 30),
 ("yarn_apps", if_port(8088, YARN + " application -list -appStates RUNNING,ACCEPTED"), 25),
 ("hadoop_defaults", py(EFFECTIVE_DEFAULTS), 15),
 ("azkaban_registered_executors", py(AZ_REGISTRY), 15),
 ("mysql_docker_versions", "mysql --version; docker --version; curl --max-time 4 -s -o /dev/null -w 'azkaban_http_status=%{http_code}\\n' http://127.0.0.1:8081/", 15),
]
TOOLS = [
 ("hive_version", "/opt/module/hive/bin/hive --version", 40),
 ("hive_readonly", if_port(9000, "/opt/module/hive/bin/hive -e 'SHOW DATABASES; SELECT 1; SET hive.execution.engine;'"), 60),
 ("spark_version", "/usr/local/spark/bin/spark-submit --version", 35),
]

PERSISTED = r'''import os,json,glob,xml.etree.ElementTree as E,zipfile
hp='/usr/local/hadoop/etc/hadoop/hdfs-site.xml'
props={p.findtext('name'):p.findtext('value') for p in E.parse(hp).findall('property')}
print(json.dumps({'hdfs_endpoint_properties':{k:v for k,v in props.items() if k.startswith(('dfs.namenode.rpc-address.','dfs.namenode.http-address.','dfs.journalnode.','dfs.client.failover.proxy.provider.'))}},sort_keys=True))
for base in ['/usr/local/hadoop/tmp/dfs/name','/usr/local/hadoop/tmp/dfs/data',props.get('dfs.journalnode.edits.dir','/tmp/hadoop/dfs/journal')]:
 print(json.dumps({'data_directory':base,'exists':os.path.isdir(base)}))
 for path in glob.glob(base+'/current/VERSION')+glob.glob(base+'/mycluster/current/VERSION'):
  vals={}
  for line in open(path):
   if '=' in line and not line.startswith('#'):
    k,v=line.strip().split('=',1)
    if k in ['namespaceID','clusterID','cTime','storageType','layoutVersion','blockpoolID']: vals[k]=v
  print(json.dumps({'version_file':path,'properties':vals},sort_keys=True))
for path in ['/usr/local/hadoop/etc/hadoop/hadoop-env.sh','/usr/local/hadoop/etc/hadoop/yarn-env.sh','/usr/local/spark/conf/spark-env.sh','/usr/local/spark/conf/spark-defaults.conf']:
 if not os.path.isfile(path): continue
 lines=[]
 for line in open(path):
  s=line.strip()
  if not s or s.startswith('#'): continue
  if any(t in s for t in ['HADOOP_HEAPSIZE','HADOOP_HEAPSIZE_MAX','YARN_HEAPSIZE','SPARK_WORKER_MEMORY','SPARK_EXECUTOR_MEMORY','SPARK_DRIVER_MEMORY','spark.executor.memory','spark.driver.memory','spark.master']):
   if not any(t in s.lower() for t in ['password','secret','token']): lines.append(s)
 print(json.dumps({'path':path,'selected_memory_settings':lines}))
for p in glob.glob('/opt/module/hive/lib/hive-exec-*.jar'):
 z=zipfile.ZipFile(p)
 try:
  root=E.fromstring(z.read('hive-default.xml'))
  v={x.findtext('name'):x.findtext('value') for x in root.findall('property')}
  print(json.dumps({'hive_bundled_defaults':{k:v[k] for k in ['hive.execution.engine','hive.tez.container.size','hive.exec.mode.local.auto'] if k in v}}))
 except KeyError: print('hive-default.xml not present in '+os.path.basename(p))
 z.close()
print(json.dumps({'component_jars':{d:[os.path.basename(p) for p in glob.glob(d+'/'+pattern)][:4] for d,pattern in [('/usr/local/zookeeper-3.8.0/lib','zookeeper-3*.jar'),('/usr/local/hbase/lib','hbase-server-*.jar'),('/usr/local/kafka/libs','kafka_*.jar'),('/opt/module/flume/lib','flume-ng-core-*.jar'),('/opt/software/azkaban/azkaban-exec/lib','azkaban-exec-server-*.jar')]}}))
'''

HIVE_MYSQL = r'''import os,re,json,subprocess,xml.etree.ElementTree as E
props={p.findtext('name'):p.findtext('value') for p in E.parse('/opt/module/hive/conf/hive-site.xml').findall('property')}
url=props.get('javax.jdo.option.ConnectionURL','')
m=re.match(r'jdbc:mysql://([^/:?]+)(?::([0-9]+))?/([^?;]+)',url)
if not m: print('JDBC URL not parsed; no credentials printed')
else:
 host,port,db=m.groups(); env=os.environ.copy(); env['MYSQL_PWD']=props.get('javax.jdo.option.ConnectionPassword','')
 args=['mysql','--connect-timeout=5','--batch','--raw','-h',host,'-P',port or '3306','-u',props.get('javax.jdo.option.ConnectionUserName','hive'),db,'-e','SELECT DATABASE() AS metastore_database; SELECT NAME AS hive_database FROM DBS ORDER BY NAME; SELECT COUNT(*) AS metastore_table_count FROM TBLS;']
 p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env); out,err=p.communicate()
 print(json.dumps({'metastore_host':host,'metastore_database':db,'exit_code':p.returncode,'stdout':out,'stderr':err}))
'''

DETAIL = [
 ("ipv4_all_nodes", "for n in master slave1 slave2; do echo \"HOST $n\"; getent ahostsv4 \"$n\"; done", 10),
 ("hdfs_persisted_memory_components", py(PERSISTED), 15),
 ("windows_guest_port_check", "ss -lnt | awk 'NR==1 || /:(9000|8485|2181|8033|8088|10000|8081|12321)[[:space:]]/'", 10),
]

def merge_reports():
    """Keep original outputs, replacing early checks with corrected later checks."""
    paths = sorted((ROOT / "data" / "manifests").glob("vm_check_20261210_*.json"))
    if not paths:
        raise SystemExit("No inspection outputs to merge")
    nodes = {}
    sources = []
    windows = []
    for path in paths:
        report = json.loads(path.read_text(encoding="utf-8"))
        sources.append({"path": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "checked_at": report["checked_at"], "phase": report["phase"]})
        windows.append({"checked_at": report["checked_at"], **report["windows"]})
        for entry in report["nodes"]:
            node = nodes.setdefault(entry["node"], {"node": entry["node"], "ip": entry["ip"], "checks_by_id": {}})
            node["ssh_host_key"] = entry.get("ssh_host_key")
            for check in entry["checks"]:
                node["checks_by_id"][check["id"]] = check
            if entry.get("error"):
                node.setdefault("connection_errors", []).append(entry["error"])
    for node in nodes.values():
        node["checks"] = list(node.pop("checks_by_id").values())
    combined = {"generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
                "read_only_inspection_completed": True, "runtime_cluster_acceptance": "pending_services_stopped_and_configuration_review",
                "source_outputs": sources, "script_sha256_at_merge": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "notes": ["Later checks replace earlier checks with the same id. HDFS/Hive dependency gate corrected from assumed 8020 to observed configured 9000 in details phase.",
                          "A zero command exit code can mean a functional check was deliberately skipped because its dependency was stopped. Read stdout and service state; it does not indicate runtime acceptance.",
                          "Installed directories/jars and persisted VERSION files do not establish service health or data integrity.",
                          "Passwords and database connection secrets are excluded from outputs."],
                "windows_observations": windows, "nodes": list(nodes.values())}
    dest = ROOT / "data" / "manifests" / "vm_environment_check_20261210.json"
    dest.write_text(json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED " + str(dest))


class RecordKey(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        if hostname not in NODES.values():
            raise paramiko.SSHException("Host is outside the authorized allowlist")
        client.get_host_keys().add(hostname, key.get_name(), key)

def run_node(name, password, checks):
    ip = NODES[name]
    result = {"node": name, "ip": ip, "checks": []}
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    known = Path.home() / ".ssh" / "known_hosts"
    if known.is_file():
        client.load_host_keys(str(known))
    client.set_missing_host_key_policy(RecordKey())
    try:
        client.connect(ip, username="hadoop", password=password, timeout=8,
                       auth_timeout=10, banner_timeout=10, allow_agent=False, look_for_keys=False)
        key = client.get_transport().get_remote_server_key()
        result["ssh_host_key"] = {"type": key.get_name(), "sha256": "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")}
        print("CONNECTED " + name, flush=True)
        for label, command, limit in checks:
            started = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
            bounded = "source /etc/profile >/dev/null 2>&1; export LC_ALL=C; timeout -k 3s %ss bash -c %s" % (limit, shlex.quote(command))
            _, stdout, stderr = client.exec_command("bash -lc " + shlex.quote(bounded), timeout=limit + 12)
            out = stdout.read().decode("utf-8", "replace")
            err = stderr.read().decode("utf-8", "replace")
            rc = stdout.channel.recv_exit_status()
            result["checks"].append({"id": label, "started_at": started, "exit_code": rc, "stdout": out.replace(password,"[REDACTED]"), "stderr": err.replace(password,"[REDACTED]")})
            print("%s %s rc=%s" % (name, label, rc), flush=True)
    except Exception as exc:
        result["error"] = str(exc).replace(password, "[REDACTED]")
        print(name + " ERROR " + result["error"], flush=True)
    finally:
        client.close()
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["base", "cluster", "tools", "details", "merge"], required=True)
    args = parser.parse_args()
    if args.phase == "merge":
        merge_reports()
        return 0
    password = getpass.getpass("VM SSH password (not saved): ")
    if not password:
        raise SystemExit("Empty password")
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    mem = psutil.virtual_memory()
    result = {"checked_at": now.isoformat(timespec="seconds"), "phase": args.phase,
              "scope": "read-only inventory; no service start/stop, configuration changes, uploads or table writes",
              "windows": {"ram_total_mib": round(mem.total / 2**20), "ram_available_mib": round(mem.available / 2**20), "logical_cpus": psutil.cpu_count()},
              "nodes": []}
    if args.phase in ["base", "details"]:
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            def node_checks(n):
                if args.phase == "base":
                    return BASE
                extra = [("hive_mysql_readonly", py(HIVE_MYSQL), 15), TOOLS[1]] + [c for c in CLUSTER if c[0] in ['hdfs_ha','hdfs_safemode','hdfs_report','hdfs_space','hadoop_defaults','azkaban_registered_executors']]
                return DETAIL + (extra if n == "master" else [])
            result["nodes"] = list(pool.map(lambda n: run_node(n, password, node_checks(n)), NODES))
    else:
        result["nodes"] = [run_node("master", password, CLUSTER if args.phase == "cluster" else TOOLS)]
    dest = ROOT / "data" / "manifests" / ("vm_check_%s_%s.json" % (now.strftime("%Y%m%d_%H%M%S"), args.phase))
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED " + str(dest), flush=True)
    return int(any(n.get("error") for n in result["nodes"]))

if __name__ == "__main__":
    raise SystemExit(main())
