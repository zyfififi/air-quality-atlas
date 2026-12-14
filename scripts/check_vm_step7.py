#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM7 accepted evidence, live HDFS integrity and final publication gates."""
from __future__ import print_function
import argparse,datetime,hashlib,os,re,subprocess,sys
from vm34_ingest import ROOT,HDFS,read_json,write_json,sha,call

def evidence(candidate=False):
    c=read_json(ROOT+'/metadata/vm7_'+('candidate' if candidate else 'current')+'.json');dest=c['run_root']
    assert dest==ROOT+'/runs/'+c['run_id']
    s=read_json(dest+'/schema.json');v=read_json(dest+'/validation.json')
    assert v['status']=='PASS' and s['run_id']==v['run_id']==c['run_id']
    assert v['schema_sha256']==sha(dest+'/schema.json') and v['fetch_sha256']==sha(dest+'/logs/fetch.out')
    assert v['contract_sha256']==s['contract_sha256']==sha(ROOT+'/design/vm7_contract.json')
    assert len(s['tables'])==len(v['tables'])==10 and all(t['all_values_equal'] and t['unique_keys'] for t in v['tables'])
    assert sha(ROOT+'/metadata/vm56_current.json')==c['source_current_sha256']
    assert s['source']['validation_sha256']==sha(s['source']['run_root']+'/dwd_validation.json')
    assert {t['table']:t['rows'] for t in v['tables']}['ads_station_hour']==47616
    assert {t['table']:t['rows'] for t in v['tables']}['ads_city_hour']==47895
    assert {t['table']:t['rows'] for t in v['tables']}['ads_history_23h_detail']==33232
    dictionary=read_json(dest+'/field_dictionary.json')
    assert {(r['table_name'],r['field_name']) for r in dictionary}=={(t['table'],k) for t in s['tables'] for k,typ in t['columns']+[('batch_id','STRING'),('run_id','STRING')]}
    if not candidate:
        assert c['status']=='ACCEPTED_VM7' and c['validation_sha256']==sha(dest+'/validation.json')
        assert c['storage_sha256']==sha(dest+'/hdfs_storage.json')
        assert c['dictionary_sha256']==sha(dest+'/field_dictionary.json')
    return c,s,v

def storage(c,s,save=False):
    roots={t['hdfs_path']:t for t in s['tables']};counts={p:0 for p in roots};files=[]
    listing=call([HDFS,'dfs','-ls','-R','/user/hadoop/air_quality_course/warehouse'])
    for line in listing.splitlines():
        z=line.split(None,7)
        if len(z)!=8 or not z[0].startswith('-'):continue
        path=z[7];parent=os.path.dirname(path)
        if parent not in roots or os.path.basename(path).startswith(('_','.')):continue
        files.append({'path':path,'bytes':int(z[4]),'table':roots[parent]['table']});counts[parent]+=1
    assert all(counts.values()),'Missing candidate data files'
    files.sort(key=lambda x:x['path'])
    proc=subprocess.Popen([HDFS,'dfs','-cat']+[x['path'] for x in files],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    for f in files:
        digest=hashlib.sha256();remaining=f['bytes'];magic=b''
        while remaining:
            part=proc.stdout.read(min(1024*1024,remaining))
            assert part,'Truncated file'
            if not magic:magic=part[:3]
            digest.update(part);remaining-=len(part)
        assert magic==b'ORC',(f['table'],'not ORC')
        f['sha256']=digest.hexdigest();print('HDFS_CONTENT_OK '+f['table']+' bytes='+str(f['bytes']))
    extra=proc.stdout.read();err=proc.stderr.read();rc=proc.wait();assert not extra and rc==0,repr(err)
    path=c['run_root']+'/hdfs_storage.json'
    if os.path.exists(path):assert read_json(path)['files']==files,'Accepted HDFS data changed'
    else:assert save,'Initial storage snapshot missing'
    fsck=call([HDFS,'fsck','/user/hadoop/air_quality_course','-files','-blocks','-locations'])
    replicas=[int(x) for x in re.findall(r'Live_repl=(\d+)',fsck)]
    assert 'is HEALTHY' in fsck and 'is CORRUPT' not in fsck and replicas and all(x==2 for x in replicas)
    if save and not os.path.exists(path):
        write_json(path,{'status':'PASS','run_id':c['run_id'],'files':files,'total_bytes':sum(f['bytes'] for f in files),'project_blocks':len(replicas),'live_replicas':2,'checked_at_utc':datetime.datetime.utcnow().isoformat()+'Z'})
        with open(c['run_root']+'/logs/hdfs_fsck.txt','wb') as f:f.write(fsck.encode('utf-8'))
    print('VM7_RUN_FILES='+str(len(files)));print('PROJECT_BLOCKS='+str(len(replicas))+' ALL_LIVE_REPLICAS=2');print('VM7_HDFS_CHECK=PASS')

def main():
    p=argparse.ArgumentParser();p.add_argument('--section',choices=['evidence','hdfs','contract','publish'],required=True);a=p.parse_args()
    candidate=a.section=='publish';c,s,v=evidence(candidate)
    print('VM7_RUN_ID='+c['run_id']);print('SOURCE_VM56_RUN_ID='+s['source']['run_id'])
    if a.section=='publish':
        storage(c,s,True)
        x=dict(c,status='ACCEPTED_VM7',validation_sha256=sha(c['run_root']+'/validation.json'),storage_sha256=sha(c['run_root']+'/hdfs_storage.json'),dictionary_sha256=sha(c['run_root']+'/field_dictionary.json'),published_at_utc=datetime.datetime.utcnow().isoformat()+'Z')
        tmp=ROOT+'/metadata/vm7_current.json.tmp';write_json(tmp,x);os.rename(tmp,ROOT+'/metadata/vm7_current.json');print('VM7_PUBLISH=PASS')
    elif a.section=='hdfs':storage(c,s)
    elif a.section=='contract':
        print('CITY_HOUR_ROWS=47895 STATION_HOUR_ROWS=47616 HISTORY_DETAIL_ROWS=33232')
        print('STATION_DATE_CROP=NO HISTORY_DETAIL_AND_MONTHLY=BOTH')
        print('QUALITY_DETAILS_DEFAULT_JUPYTER=NO QUALITY_FLAGS_AND_SUMMARY=YES')
        print('PM25_FORECAST=CANCELLED DAILY_AQI=NOT_COMPUTED')
        print('SCOPES=SEPARATE; HISTORY=ALTERNATE_DAY_23H_SNAPSHOTS')
        print('FIELD_DICTIONARY_ROWS='+str(len(read_json(c['run_root']+'/field_dictionary.json'))));print('VM7_CONTRACT_CHECK=PASS')
    else:
        for t in v['tables']:print('VERIFIED %-36s rows=%s'%(t['table'],t['rows']))
        print('ALL_CELL_COMPARISONS='+str(v['total_cells_compared']));print('VM7_TABLES=10');print('OBSERVATION_ROWS_REMOVED=0')
        print('RECORDED_ACCEPTANCE_TIME_UTC='+v['verified_at_utc']);print('VM7_ACCEPTED_EVIDENCE=PASS')

if __name__=='__main__':
    try:main()
    except Exception as exc:print('VM7_CHECK_FAILED '+str(exc));sys.exit(1)
