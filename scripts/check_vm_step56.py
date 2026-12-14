#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Accepted-run evidence, quality summary and live HDFS integrity checks; Py2/3."""
from __future__ import print_function
import argparse,datetime,hashlib,os,re,subprocess,sys
from vm34_ingest import ROOT,HDFS,read_json,write_json,sha,call

def accepted():
    c=read_json(ROOT+'/metadata/vm56_current.json');dest=c['run_root']
    assert c['status']=='ACCEPTED_VM56' and dest==ROOT+'/runs/'+c['run_id']
    v=read_json(dest+'/dwd_validation.json');s=read_json(dest+'/schema.json');q=read_json(dest+'/quality_profile.json')
    assert c['validation_sha256']==sha(dest+'/dwd_validation.json')
    assert v['status']==q['status']=='PASS' and not q['errors']
    assert c['run_id']==v['run_id']==s['run_id']==q['run_id']
    assert c['batch_id']==v['batch_id']==s['batch_id']==q['batch_id']
    assert v['schema_sha256']==sha(dest+'/schema.json')
    assert c['rule_sha256']==v['rule_sha256']==q['rule_sha256']==sha(ROOT+'/design/vm56_quality_rules.json')
    assert sha(v['fetch_file'])==v['fetch_sha256']
    assert v['fact_rows']==210645 and v['row_deletions']==0 and v['weather_view_rows']==128743
    expected={t['table']:t['rows'] for t in s['facts']+s['auxiliary']}
    expected.update({t['view']:t['rows'] for t in s['enriched_views']})
    assert len(v['tables'])==21 and {t['table']:t['rows'] for t in v['tables']}==expected
    assert all(t['all_cells_equal'] for t in v['tables'])
    d=read_json(ROOT+'/design/warehouse_design.json')
    assert d['batch_id']==c['batch_id']
    for t in d['source_tables']:assert sha(ROOT+'/input/'+c['batch_id']+'/'+t['file'])==t['sha256']
    return c,d,s,q,v

def main():
    p=argparse.ArgumentParser();p.add_argument('--section',choices=['evidence','quality','hdfs'],required=True);p.add_argument('--save-storage-report',action='store_true');a=p.parse_args()
    c,d,s,q,v=accepted();dest=c['run_root']
    print('RUN_ID='+c['run_id']);print('BATCH_ID='+c['batch_id'])
    if a.section=='evidence':
        for t in v['tables']:print('VERIFIED %-49s rows=%s'%(t['table'],t['rows']))
        print('DWD_FACT_ROWS='+str(v['fact_rows']));print('WEATHER_JOIN_ROWS='+str(v['weather_view_rows']))
        print('ROW_DELETIONS=0');print('ACCEPTED_EVIDENCE_TIME_UTC='+v['verified_at_utc'])
        print('RECORDED_HIVE_RESULT: use vm56_verify_live.sh for a fresh query')
        print('VM56_ACCEPTED_EVIDENCE=PASS')
    elif a.section=='quality':
        print('QUALITY_RULE_VERSION='+q['rule_version']);print('BLOCKING_ERRORS=0')
        for t in q['tables']:
            z=t['quality_rows']
            print('QUALITY %-39s rows=%s duplicate=%s missing_keys=%s core_empty_cells=%s review_rows=%s invalid_rows=%s'%(t['table_name'],t['rows'],t['duplicate_business_keys'],t['missing_entity_records'],t['core_empty_cells'],z.get('rows_with_review',0),z.get('rows_with_invalid',0)))
        print('MISSING_OBSERVATION_KEYS='+str(q['missing_observation_key_rows']))
        print('RECORD_ISSUE_ROWS='+str(q['record_issue_rows']));print('SOURCE_ISSUE_REGISTRATIONS='+str(q['source_issue_rows']))
        for j in q['joins']:print('JOIN '+j['air_table']+' rows='+str(j['expected_join_rows'])+' missing_or_multiple='+str(j['missing_or_multiple_match_rows']))
        print('OVERLAP_CITY_HOUR_KEYS_AIR='+str(q['overlap']['air']['overlapping_city_hour_keys']))
        print('POLICY=separate scopes; NULL missing; review kept; no imputation; no AQI recalculation')
        print('QUALITY_SUMMARY=recorded profile reconciled by accepted all-cell Hive check')
        print('VM5_QUALITY_CHECK=PASS')
    else:
        all_tables=s['facts']+s['auxiliary'];roots={t['hdfs_path']:t for t in all_tables}
        listing=call([HDFS,'dfs','-ls','-R',d['hdfs_root']+'/warehouse'])
        files=[];counts={r:0 for r in roots}
        for line in listing.splitlines():
            parts=line.split(None,7)
            if len(parts)!=8 or not parts[0].startswith('-'):continue
            path=parts[7];parent=os.path.dirname(path)
            if parent not in roots:continue
            if os.path.basename(path).startswith(('_','.')):continue
            files.append({'path':path,'bytes':int(parts[4]),'table':roots[parent]['table']});counts[parent]+=1
        assert all(counts.values()),'Missing run data files'
        files.sort(key=lambda x:x['path'])
        proc=subprocess.Popen([HDFS,'dfs','-cat']+[x['path'] for x in files],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            for f in files:
                digest=hashlib.sha256();remaining=f['bytes'];magic=b''
                while remaining:
                    chunk=proc.stdout.read(min(1024*1024,remaining))
                    if not chunk:raise RuntimeError('Truncated HDFS '+f['path'])
                    if not magic:magic=chunk[:3]
                    digest.update(chunk);remaining-=len(chunk)
                f['sha256']=digest.hexdigest()
                t=roots[os.path.dirname(f['path'])]
                if t in s['facts']:assert magic==b'ORC',('Not ORC',f['path'])
                else:
                    assert counts[t['hdfs_path']]==1
                    assert f['sha256']==t['sha256']==sha(dest+'/auxiliary/'+t['table']+'.tsv')
                print('HDFS_CONTENT_OK '+f['table']+' bytes='+str(f['bytes']))
            extra=proc.stdout.read();err=proc.stderr.read();rc=proc.wait()
            assert rc==0 and not extra,repr(err)
        finally:
            if proc.poll() is None:proc.terminate()
        report_path=dest+'/hdfs_storage.json'
        if os.path.exists(report_path):
            old=read_json(report_path);assert old['files']==files,'Accepted HDFS bytes changed'
        else:assert a.save_storage_report,'Initial HDFS snapshot has not been recorded'
        fsck=call([HDFS,'fsck',d['hdfs_root'],'-files','-blocks','-locations'])
        reps=[int(x) for x in re.findall(r'Live_repl=(\d+)',fsck)]
        assert 'is HEALTHY' in fsck and 'is CORRUPT' not in fsck and reps and all(x==2 for x in reps)
        if a.save_storage_report and not os.path.exists(report_path):
            write_json(report_path,{'status':'PASS','run_id':c['run_id'],'files':files,'project_fsck':'HEALTHY','all_project_blocks':len(reps),'live_replicas':2,'checked_at_utc':datetime.datetime.utcnow().isoformat()+'Z'})
            with open(dest+'/logs/hdfs_fsck_initial.txt','wb') as f:f.write(fsck.encode('utf-8'))
        print('CURRENT_RUN_FILES='+str(len(files)));print('ALL_PROJECT_BLOCKS='+str(len(reps))+' ALL_LIVE_REPLICAS=2')
        print('VM56_HDFS_CHECK=PASS')
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:print('CHECK_FAILED '+str(exc));sys.exit(1)
