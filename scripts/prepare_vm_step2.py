"""Generate the VM2 design locally and confirm/deploy its control files over SSH.

This does not upload observations, start services, change cluster settings, or
execute DDL. Passwords are interactive; SSH keys must match the VM1 evidence.
"""
import argparse
import base64
import csv
import datetime as dt
import getpass
import hashlib
import json
from pathlib import Path
import posixpath
import shlex
import stat
import concurrent.futures

import paramiko

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs' / 'warehouse'
REMOTE = '/home/hadoop/air_quality_course'
NODES = {'master': 'master', 'slave1': 'slave1', 'slave2': 'slave2'}
DIRS = ['design', 'scripts', 'sql', 'input', 'metadata', 'stage', 'quality', 'export', 'logs', 'runs']

def digest(data):
    return hashlib.sha256(data).hexdigest()

def now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')

def generation():
    manifest_path = ROOT / 'data_finally' / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    dictionary = list(csv.DictReader((ROOT / 'data_finally' / 'field_dictionary.csv').open(encoding='utf-8-sig', newline='')))
    lookup = {(x['table_name'], x['field_name']): x for x in dictionary}
    tables = []
    for item in manifest['tables']:
        path = ROOT / 'data_finally' / item['file']
        assert digest(path.read_bytes()) == item['sha256'], 'Input hash changed: ' + item['file']
        with path.open(encoding='utf-8-sig', newline='') as f:
            headers = next(csv.reader(f))
        table = {k: item[k] for k in ['file', 'rows', 'bytes', 'sha256', 'primary_key', 'role', 'empty_cells']}
        table['ods_table'] = 'ods_' + path.stem
        table['raw_hdfs_path'] = '/user/hadoop/air_quality_course/raw/{batch_id}/' + path.stem
        table['ods_hdfs_path'] = '/user/hadoop/air_quality_course/warehouse/ods/' + table['ods_table'] + '/batch_id={batch_id}'
        table['columns'] = [{'name': h, 'ods_type': 'STRING', 'suggested_type': lookup.get((item['file'], h), {}).get('suggested_type', 'string'), 'unit': lookup.get((item['file'], h), {}).get('unit', '')} for h in headers]
        table['ods_appended_columns'] = [{'name': 'source_record_number', 'ods_type': 'STRING', 'meaning': '1-based data-record number in immutable input CSV; header excluded'}]
        tables.append(table)
    fingerprint = digest(''.join(x['file'] + ':' + x['sha256'] + '\n' for x in sorted(tables, key=lambda x: x['file'])).encode())
    contract = {
        'design_version': 'aq_design_v1', 'dataset_id': manifest['dataset_id'],
        'batch_id': 'aq_core_v2_20261210_' + fingerprint[:12], 'batch_fingerprint_sha256': fingerprint,
        'input_manifest_sha256': digest(manifest_path.read_bytes()), 'rule_version': 'aq_rules_v1',
        'timezone': 'Asia/Shanghai', 'hive_database': 'air_quality_course', 'mysql_application_database': 'air_quality_app',
        'azkaban_project': 'air_quality_course', 'linux_root': REMOTE,
        'hdfs_root': '/user/hadoop/air_quality_course', 'project_replication': 2,
        'local_directories': DIRS, 'ddl_executed': False, 'observations_uploaded': False,
        'execution': {'etl_host': 'master', 'hive_binary': '/opt/module/hive/bin/hive',
                      'hive_beeline_binary': '/opt/module/hive/bin/beeline', 'hadoop_binary': '/usr/local/hadoop/bin/hadoop',
                      'spark_binary': '/usr/local/spark/bin/spark-submit', 'datax_root': '/opt/module/datax',
                      'primary_sql_engine_candidate': 'mr', 'engine_status': 'needs_runtime_validation',
                      'job_parallelism': 1, 'linux_python_runtime': '2.7.5_existing_for_csv_adapter',
                      'azkaban_targeting': 'master-only execution must be verified before scheduling; no ids assumed'},
        'input': {'encoding': 'utf-8-sig', 'format': 'RFC4180 CSV', 'header_rows_per_file': 1,
                  'ods_normalized_encoding': 'UTF-8 without BOM', 'ods_header_rows': 0,
                  'ods_serde': 'org.apache.hadoop.hive.serde2.OpenCSVSerde', 'ods_all_string': True,
                  'ods_csv_dialect': {'delimiter': ',', 'quotechar': '"', 'escapechar': '\\', 'doublequote': False, 'quoting': 'QUOTE_ALL'},
                  'source_record_number': 'CSV logical data-record number, starts at 1 after header; append only in normalized ODS input',
                  'null_policy': 'empty STRING preserved in ODS; nullable typed fields and explicit status in DWD',
                  'csv_adapter': 'Python standard csv; Python2 opens byte streams and strips only initial UTF-8 BOM; decode/encode explicitly; no split comma'},
        'source_tables': tables,
        'dwd_tables': [{'name': 'dwd_' + Path(t['file']).stem, 'input_ods': t['ods_table'],
                        'business_key': t['primary_key'], 'expected_rows_before_quarantine': t['rows'],
                        'partition': ['batch_id'], 'format': 'ORC',
                        'audit_columns': ['batch_id', 'rule_version', 'input_file_sha256', 'source_record_number',
                                          'source_file_id', 'quality_flags', 'statistical_scope', 'standard_period'],
                        'typed_values': 'decimal(20,8) for measurements; timestamp for observation_time; numeric bounds checked before casting',
                        'raw_policy': 'retain ODS raw cells; DWD lineage identifies ODS row and input; never overwrite raw values'}
                       for t in tables if t['role'] == 'core'],
        'dimension_tables': ['dim_city', 'dim_station', 'dim_sample_calendar', 'dim_source_file', 'dim_standard_period'],
        'technical_tables': ['meta_ingest_file', 'meta_batch_run', 'meta_field_dictionary', 'meta_source_issue', 'dq_rule_result', 'dq_record_issue'],
        'dws_tables': ['dws_city_day_sample', 'dws_station_day_sample', 'dws_city_month_23h_sample', 'dws_pollution_episode'],
        'ads_tables': ['ads_city_latest', 'ads_city_hour', 'ads_station_hour', 'ads_history_month', 'ads_aqi_hour_distribution', 'ads_pollution_episode', 'ads_quality_summary'],
        'metric_rules': {
            'hour_aqi': 'published source AQI; no reconstruction',
            'hour_aqi_distribution': 'count by source AQI intervals; denominator = nonmissing valid published AQI hours; label hourly sample share',
            'day_concentration': 'descriptive observed-hour mean, valid count and expected count per pollutant; >=20/24 is project display threshold only; not official daily validity',
            'day_aqi': 'excluded from v1; do not average hourly AQI',
            'history_month': 'city/year-month fixed-23h sample summaries; include expected/observed/valid counts and standard period; never annual attainment',
            'episode': 'recent hours only, published valid AQI>100; break at missing hour, missing/invalid AQI or AQI<=100; mark censored edges',
            'wind': 'circular/vector statistics with calm exclusion and resultant length; no arithmetic degree mean',
            'join': 'LEFT JOIN weather on city_code+observation_time within corresponding recent/history scope; exact-one match required; preserve air row count',
            'overlap': 'recent and history stay separate; cross-scope queries prohibited without explicit dedup priority recent>history plus lineage',
            'geography': '31 sampled cities and 62 selected stations; province display is selected-city sample, not province average',
            'standard_period': 'pre_20260301 vs from_20260301 from local observation timestamp; this is period metadata, not proof of source recomputation method',
            'provenance': 'ADS filter/grain -> DWD key/batch -> ODS record number+final CSV sha -> source_file_id -> source URL+historical hash; deleted national originals not recoverable offline'},
        'runtime_gates_before_vm3': ['resolve inconsistent JournalNode membership without format or metadata deletion',
                                    'budget physical RAM, daemon heaps and real YARN resources before job submission',
                                    'verify ZK/HDFS HA, two live DN, safemode and block health',
                                    'validate Hive MR lightweight query and typed ORC support',
                                    'confirm per-job Asia/Shanghai TZ and JVM/Hive time interpretation'],
        'publication': {'batch_partitioned': True, 'build_in_new_run_id': True, 'publish_after_checks': True,
                        'mysql_strategy': 'load batch-specific staging and reconcile, then transactionally switch release pointer; no append rerun',
                        'jupyter': 'versioned export+sha+schema+filters after VM8; analysis-only transformations separately versioned',
                        'web': 'read published release; show scope, standard period, valid count and missing status'},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'warehouse_design.json').write_text(json.dumps(contract, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    sql = ['-- VM2 preview only. NOT executed. Run only after VM3/VM4 environment and input acceptance.',
           '-- Input path must contain normalized CSV without BOM/header. All ODS columns are STRING.',
           'CREATE DATABASE IF NOT EXISTS air_quality_course',
           "LOCATION '/user/hadoop/air_quality_course/warehouse';", '', 'USE air_quality_course;', '']
    for t in tables:
        cols = ',\n'.join('  `%s` STRING' % c['name'] for c in t['columns'] + t['ods_appended_columns'])
        sql += ['CREATE EXTERNAL TABLE IF NOT EXISTS `%s` (\n%s\n)' % (t['ods_table'], cols),
                'PARTITIONED BY (`batch_id` STRING)',
                "ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'",
                'WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\\\"", "escapeChar" = "\\\\")',
                'STORED AS TEXTFILE', "LOCATION '/user/hadoop/air_quality_course/warehouse/ods/%s';" % t['ods_table'], '']
    (OUT / 'ods_ddl_preview.sql').write_text('\n'.join(sql), encoding='utf-8')
    return contract

PROBE = r'''import os,json,glob,xml.etree.ElementTree as E,subprocess
result={}
root='/home/hadoop/air_quality_course'
result['project_root_exists']=os.path.exists(root)
result['project_parent_writable']=os.access('/home/hadoop',os.W_OK)
result['project_root_is_symlink']=os.path.islink(root)
result['project_root_entries']=sorted(os.listdir(root)) if os.path.isdir(root) else []
result['tools']={p:os.path.isfile(p) and os.access(p,os.X_OK) for p in ['/usr/local/hadoop/bin/hdfs','/opt/module/hive/bin/hive','/opt/module/hive/bin/beeline','/usr/local/spark/bin/spark-submit','/usr/bin/python']}
result['datax_plugins']={p:os.path.isdir('/opt/module/datax/plugin/'+p) for p in ['reader/hdfsreader','writer/mysqlwriter','reader/txtfilereader']}
for path in ['/usr/local/hadoop/etc/hadoop/hdfs-site.xml','/usr/local/hadoop/etc/hadoop/core-site.xml']:
 props={p.findtext('name'):p.findtext('value') for p in E.parse(path).findall('property')}
 keys=['dfs.nameservices','dfs.replication','dfs.namenode.shared.edits.dir','dfs.namenode.name.dir','dfs.datanode.data.dir','fs.defaultFS']
 result[path]={k:props[k] for k in keys if k in props}
result['hive_csv_serde_jars']=[os.path.basename(p) for p in glob.glob('/opt/module/hive/lib/hive-serde-*.jar')]
if os.path.isfile('/opt/module/hive/conf/hive-site.xml'):
 props={p.findtext('name'):p.findtext('value') for p in E.parse('/opt/module/hive/conf/hive-site.xml').findall('property')}
 import re
 m=re.match(r'jdbc:mysql://([^/:?]+)(?::([0-9]+))?/([^?;]+)',props.get('javax.jdo.option.ConnectionURL',''))
 if m:
  host,port,db=m.groups();env=os.environ.copy();env['MYSQL_PWD']=props.get('javax.jdo.option.ConnectionPassword','')
  query="SELECT COUNT(*) AS hive_project_database_conflicts FROM DBS WHERE NAME='air_quality_course'; SELECT COUNT(*) AS mysql_project_database_conflicts FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='air_quality_app';"
  p=subprocess.Popen(['mysql','--connect-timeout=5','--batch','--raw','-h',host,'-P',port or '3306','-u',props.get('javax.jdo.option.ConnectionUserName','hive'),db,'-e',query],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
  out,err=p.communicate();result['namespace_check']={'exit_code':p.returncode,'stdout':out,'stderr':err}
print(json.dumps(result,sort_keys=True))
'''

class PinnedKey(paramiko.MissingHostKeyPolicy):
    def __init__(self, pins):
        self.pins = pins
    def missing_host_key(self, client, hostname, key):
        fingerprint = 'SHA256:' + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')
        if self.pins.get(hostname) != fingerprint:
            raise paramiko.SSHException('Host key does not match VM1 record for ' + hostname)
        client.get_host_keys().add(hostname, key.get_name(), key)

def connect(name, password):
    evidence = json.loads((ROOT / 'data/manifests/vm_environment_check_20261210.json').read_text(encoding='utf-8'))
    pins = {n['ip']: n['ssh_host_key']['sha256'] for n in evidence['nodes']}
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(PinnedKey(pins))
    client.connect(NODES[name], username='hadoop', password=password, timeout=8, auth_timeout=10, allow_agent=False, look_for_keys=False)
    return client

def remote_command(client, cmd, timeout=30):
    bounded = 'source /etc/profile >/dev/null 2>&1; export LC_ALL=C; timeout -k 3s %ss bash -c %s' % (timeout, shlex.quote(cmd))
    _, stdout, stderr = client.exec_command('bash -lc ' + shlex.quote(bounded), timeout=timeout + 10)
    out, err = stdout.read().decode('utf-8', 'replace'), stderr.read().decode('utf-8', 'replace')
    return {'exit_code': stdout.channel.recv_exit_status(), 'stdout': out, 'stderr': err}

def probe_node(name, password):
    client = connect(name, password)
    try:
        checks = {'identity_resources': remote_command(client, 'whoami; hostname; date -Is; free -m; df -h /; /usr/local/jdk1.8.0_361/bin/jps -l; ss -lnt', 15),
                  'design_dependencies': remote_command(client, 'python -c ' + shlex.quote(PROBE), 20)}
        return {'node': name, 'ip': NODES[name], 'checked_at': now(), 'checks': checks}
    finally:
        client.close()

def package_files():
    return {
        'design/warehouse_design.json': OUT / 'warehouse_design.json',
        'design/warehouse_design.md': OUT / 'warehouse_design.md',
        'design/ods_ddl_preview.sql': OUT / 'ods_ddl_preview.sql',
        'scripts/check_vm_step2.py': ROOT / 'scripts' / 'check_vm_step2.py',
        'README.md': OUT / 'REMOTE_README.md',
    }

def make_package_manifest():
    lines = [digest(path.read_bytes()) + '  ' + rel for rel, path in sorted(package_files().items())]
    dest = OUT / 'SHA256SUMS'
    dest.write_text('\n'.join(lines) + '\n', encoding='ascii', newline='\n')
    return dest

def deploy(password):
    files = package_files()
    checksums = make_package_manifest()
    files['design/SHA256SUMS'] = checksums
    client = connect('master', password)
    try:
        sftp = client.open_sftp()
        try:
            for rel in [''] + DIRS:
                path = REMOTE if not rel else REMOTE + '/' + rel
                try:
                    info = sftp.lstat(path)
                    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                        raise RuntimeError('Expected real project directory: ' + path)
                except FileNotFoundError:
                    sftp.mkdir(path, mode=0o755)
            uploaded = []
            for rel, source in files.items():
                target = REMOTE + '/' + rel
                content = source.read_bytes()
                try:
                    info = sftp.lstat(target)
                    if not stat.S_ISREG(info.st_mode):
                        raise RuntimeError('Refusing non-regular existing target ' + target)
                    with sftp.open(target, 'rb') as f:
                        existing = f.read()
                    if existing != content:
                        if rel == 'design/SHA256SUMS' and existing.replace(b'\r\n', b'\n') == content:
                            # Repair only this generated control file's known CRLF issue.
                            with sftp.open(target, 'wb') as f:
                                f.write(content)
                            uploaded.append(rel + ' (CRLF-to-LF repair)')
                        else:
                            raise RuntimeError('Refusing to overwrite different existing file: ' + target)
                except FileNotFoundError:
                    with sftp.open(target, 'wx') as f:
                        f.write(content)
                    sftp.chmod(target, 0o644)
                    uploaded.append(rel)
        finally:
            sftp.close()
        result = remote_command(client, 'cd ' + shlex.quote(REMOTE) + ' && sha256sum -c design/SHA256SUMS && python scripts/check_vm_step2.py', 20)
        return {'node': 'master', 'deployed_at': now(), 'created_or_verified_root': REMOTE,
                'uploaded_control_files': uploaded, 'manifest_sha256': digest(checksums.read_bytes()), 'verification': result}
    finally:
        client.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--action', choices=['build', 'confirm', 'deploy'], required=True)
    args = parser.parse_args()
    if args.action == 'build':
        contract = generation()
        print(json.dumps({'batch_id': contract['batch_id'], 'tables': len(contract['source_tables']), 'output': str(OUT)}, ensure_ascii=False))
        return
    password = getpass.getpass('VM SSH password (not saved): ')
    if not password:
        raise SystemExit('Empty password')
    report = {'action': args.action, 'recorded_at': now(), 'observations_uploaded': False, 'ddl_executed': False}
    if args.action == 'confirm':
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            report['nodes'] = list(pool.map(lambda name: probe_node(name, password), NODES))
    else:
        report['deployment'] = deploy(password)
    text = json.dumps(report, ensure_ascii=False, indent=2).replace(password, '[REDACTED]')
    dest = ROOT / 'data/manifests' / ('vm_step2_%s_%s.json' % (args.action, dt.datetime.now().strftime('%Y%m%d_%H%M%S')))
    dest.write_text(text + '\n', encoding='utf-8')
    print('SAVED ' + str(dest))
    if args.action == 'confirm':
        for node in report['nodes']:
            print(node['node'] + ' ' + json.dumps(node['checks'], ensure_ascii=False))
        if any(c['exit_code'] != 0 for n in report['nodes'] for c in n['checks'].values()):
            raise SystemExit('Confirmation command failed; inspect saved outputs')
    else:
        print(json.dumps(report['deployment'], ensure_ascii=False))
        if report['deployment']['verification']['exit_code'] != 0:
            raise SystemExit('Deployment verification failed')

if __name__ == '__main__':
    main()
