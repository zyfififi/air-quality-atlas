#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Generate audited DIM/metadata and real Hive typed-ORC DWD SQL on master."""
from __future__ import print_function,unicode_literals
import datetime,io,json,os,sys
from vm34_ingest import ROOT,read_json,write_json,sha,mkdir,put_verified
from vm56_profile import ods_rows,numeric_fields,CORE,WEATHER

PREFIX='''SET hive.execution.engine=mr;
SET hive.local.time.zone=Asia/Shanghai;
SET hive.exec.mode.local.auto=false;
SET hive.fetch.task.conversion=more;
SET hive.exec.reducers.max=1;
SET hive.auto.convert.join=false;
SET hive.vectorized.execution.enabled=false;
SET hive.exec.orc.default.stripe.size=8388608;
SET hive.exec.orc.default.buffer.size=32768;
SET hive.stats.autogather=false;
USE air_quality_course;
'''

def lit(v):return "'"+str(v).replace('\\','\\\\').replace("'","\\'")+"'"
def txt(path,s):
    if sys.version_info[0]<3 and isinstance(s,str):s=s.decode('utf-8')
    with io.open(path,'w',encoding='utf-8') as f:f.write(s)
def col(k):return '`'+k+'`'
def clean_name(k):return k
def invalid(k,x):
    if k=='temperature_2m':return 'false'
    if k=='grid_latitude':return '('+x+' < -90 OR '+x+' > 90)'
    if k=='grid_longitude':return '('+x+' < -180 OR '+x+' > 180)'
    return '('+x+' < 0'+(' OR '+x+' > 100' if k=='relative_humidity_2m' else ' OR '+x+' > 360' if k=='wind_direction_10m' else '')+')'

def main():
    d=read_json(ROOT+'/design/warehouse_design.json');rules=read_json(ROOT+'/design/vm56_quality_rules.json');p=read_json(ROOT+'/metadata/vm56_candidate.json')
    run=p['run_id'];b=d['batch_id'];dest=p['run_root'];profile=read_json(dest+'/quality_profile.json')
    if os.path.exists(dest+'/dwd_validation.json'):raise RuntimeError('Accepted run is immutable; create a fresh candidate')
    if profile['status']!='PASS':raise RuntimeError('Quality gate blocked')
    if profile['rule_sha256']!=sha(ROOT+'/design/vm56_quality_rules.json'):raise RuntimeError('Rules changed')
    tables,evidence=ods_rows(d);hroot=d['hdfs_root'];schemas={};sql=[PREFIX];schemas['facts']=[];schemas['auxiliary']=[];mkdir(dest+'/sql');mkdir(dest+'/auxiliary')
    def aux(name,columns,rows,layer='dim'):
        path=dest+'/auxiliary/'+name+'.tsv'
        def esc(x):return '\\N' if x is None else str(x).replace('\\','\\\\').replace('\t','\\t').replace('\n','\\n').replace('\r','\\r')
        # str(unicode) on Python 2 must not implicitly use ASCII.
        def cell(x):
            if x is None:return '\\N'
            if isinstance(x,(dict,list)):x=json.dumps(x,ensure_ascii=False,sort_keys=True)
            if sys.version_info[0]<3:
                x=x if isinstance(x,unicode) else unicode(x)
            else:x=str(x)
            return x.replace('\\','\\\\').replace('\t','\\t').replace('\n','\\n').replace('\r','\\r')
        txt(path,''.join('\t'.join(cell(v) for v in row)+'\n' for row in rows))
        remote=hroot+'/warehouse/'+layer+'/'+name+'/batch_id='+b+'/run_id='+run
        put_verified(path,remote+'/part-00000.tsv')
        ddl='CREATE EXTERNAL TABLE IF NOT EXISTS '+name+' ('+', '.join(col(k)+' '+typ for k,typ in columns)+") PARTITIONED BY (batch_id STRING,run_id STRING) ROW FORMAT DELIMITED FIELDS TERMINATED BY '\\t' ESCAPED BY '\\\\' STORED AS TEXTFILE LOCATION "+lit(hroot+'/warehouse/'+layer+'/'+name)+";\nALTER TABLE "+name+' ADD IF NOT EXISTS PARTITION (batch_id='+lit(b)+',run_id='+lit(run)+') LOCATION '+lit(remote)+';\n'
        sql.append(ddl);schemas['auxiliary'].append({'table':name,'columns':columns,'rows':len(rows),'hdfs_path':remote,'sha256':sha(path),'layer':layer})
        print('AUX_READY '+name+' rows='+str(len(rows)));sys.stdout.flush()
    # Preserve source strings and provenance; add typed coordinates in dimensions.
    for file,name in [('city_info.csv','dim_city'),('station_info.csv','dim_station'),('sample_calendar.csv','dim_sample_calendar'),('source_files.csv','dim_source_file')]:
        spec=next(t for t in d['source_tables'] if t['file']==file);columns=[]
        numeric={'weather_request_latitude','weather_request_longitude','longitude','latitude','approx_city_distance_km'}
        ints={'selection_core_nonempty_cells','source_record_number','recent_city_hour','recent_station_hour','history_snapshot','history_hour','original_bytes','original_retained'}
        for c in spec['columns']+spec['ods_appended_columns']:
            k=c['name'];columns.append((k,'DECIMAL(20,8)' if k in numeric else 'BIGINT' if k in ints else 'DATE' if k=='sample_date' else 'STRING'))
        original_columns=list(columns)
        columns += [('input_file_sha256','STRING'),('rule_version','STRING')]
        if file=='source_files.csv':columns.append(('source_file_issue_count','INT'))
        issue_counts={}
        for r in tables['source_issues.csv']:issue_counts[r['source_file_id']]=issue_counts.get(r['source_file_id'],0)+1
        rows=[[r[k] if r[k]!='' or typ=='STRING' else None for k,typ in original_columns]+[spec['sha256'],rules['rule_version']]+([issue_counts.get(r['source_file_id'],0)] if file=='source_files.csv' else []) for r in tables[file]]
        aux(name,columns,rows)
    periods=[]
    for key,start,end in [('pre_20260301','2021-01-01','2026-02-28'),('from_20260301','2026-03-01','9999-12-31')]:
        ref=rules['standard_sources'][key]
        periods.append([key,start,end,ref['gb'],ref['aqi'],ref['gb_url'],ref['aqi_url'],'period_metadata_only_not_source_method_proof',rules['rule_version']])
    aux('dim_standard_period',[(k,t) for k,t in [('standard_period','STRING'),('valid_from','DATE'),('valid_to','DATE'),('gb_reference','STRING'),('aqi_reference','STRING'),('gb_source_url','STRING'),('aqi_source_url','STRING'),('meaning','STRING'),('rule_version','STRING')]],periods)
    norm=read_json(ROOT+'/metadata/'+b+'/normalization_report.json');norm={x['file']:x for x in norm['tables']}
    aux('meta_ingest_file',[(k,t) for k,t in [('file_name','STRING'),('input_sha256','STRING'),('input_bytes','BIGINT'),('input_rows','BIGINT'),('stage_sha256','STRING'),('ods_table','STRING'),('input_manifest_sha256','STRING')]],[[t['file'],t['sha256'],t['bytes'],t['rows'],norm[t['file']]['stage_sha256'],t['ods_table'],d['input_manifest_sha256']] for t in d['source_tables']],'meta')
    for file,name in [('field_dictionary.csv','meta_field_dictionary'),('source_issues.csv','meta_source_issue')]:
        t=next(t for t in d['source_tables'] if t['file']==file);columns=[(c['name'],'STRING') for c in t['columns']]+[('source_record_number','BIGINT')]
        aux(name,columns,[[r[k] for k,typ in columns] for r in tables[file]],'meta')
    for fname,name,columns in [('record_issues.json','dq_record_issue',[('table_name','STRING'),('source_record_number','BIGINT'),('city_code','STRING'),('station_code','STRING'),('observation_time','TIMESTAMP'),('flags','STRING'),('field_issues_json','STRING'),('source_file_id','STRING')]),('time_coverage.json','dq_time_coverage',[('table_name','STRING'),('entity_code','STRING'),('expected_records','BIGINT'),('observed_records','BIGINT'),('missing_records','BIGINT'),('unexpected_records','BIGINT'),('missing_times_json','STRING'),('scope','STRING')]),('missing_observation_keys.json','dq_missing_observation',[('table_name','STRING'),('entity_code','STRING'),('observation_time','TIMESTAMP'),('reason','STRING')])]:
        rows=read_json(dest+'/'+fname);aux(name,columns,[[r[k] for k,t in columns] for r in rows],'quality')
    rule_rows=[]
    for t in profile['tables']:
        for field,s in t['fields'].items():
            for status,n in s['status_counts'].items():rule_rows.append([t['table_name'],field,status,n,'MEASUREMENT_CELL',rules['rule_version']])
        for k,n in [('duplicate_business_keys',t['duplicate_business_keys']),('missing_entity_records',t['missing_entity_records'])]:rule_rows.append([t['table_name'],'',k,n,'RECORD',rules['rule_version']])
    aux('dq_rule_result',[(k,t) for k,t in [('table_name','STRING'),('field_name','STRING'),('rule_id','STRING'),('issue_count','BIGINT'),('count_grain','STRING'),('rule_version','STRING')]],rule_rows,'quality')
    aux('meta_batch_run',[(k,t) for k,t in [('stage_status','STRING'),('profiled_at_utc','STRING'),('rule_version','STRING'),('rule_sha256','STRING'),('ods_fetch_sha256','STRING'),('profile_code_sha256','STRING'),('builder_code_sha256','STRING'),('acceptance_policy','STRING')]], [['CANDIDATE_PROFILE_PASSED',profile['profiled_at_utc'],rules['rule_version'],profile['rule_sha256'],evidence['fetch_sha256'],profile['code_sha256'],sha(__file__),'metadata/vm56_current.json points only to separately verified run']],'meta')
    for spec in d['source_tables']:
        fields=numeric_fields(spec)
        if not fields:continue
        file=spec['file'];name='dwd_'+file[:-4];history='history' in file;air=file.startswith('air_')
        columns=[];select=[]
        for c in spec['columns']:
            k=c['name']
            columns.append((k+'_raw' if k in fields or k=='observation_time' else k,'STRING'))
            select.append('o.'+col(k))
        columns += [('source_record_number','BIGINT'),('observation_time','TIMESTAMP'),('observation_date','DATE'),('observation_hour','INT')]
        select += ['cast(o.source_record_number as bigint)','cast(o.observation_time as timestamp)','cast(substr(o.observation_time,1,10) as date)','hour(cast(o.observation_time as timestamp))']
        statuses=[]
        for k in fields:
            raw='o.'+col(k);x='cast('+raw+' as decimal(20,8))';valid=raw+' RLIKE '+lit(rules['numeric_pattern'])+' AND '+x+' IS NOT NULL AND length(regexp_extract('+raw+", '[.]([0-9]+)$', 1)) <= 8"
            review=x+' > 500' if k=='aqi' else '('+x+' < -60 OR '+x+' > 60)' if k=='temperature_2m' else 'false'
            status='CASE WHEN '+raw+"='' THEN 'MISSING' WHEN NOT ("+valid+") THEN 'PARSE_ERROR' WHEN "+invalid(k,x)+" THEN 'INVALID_PHYSICAL_RANGE' WHEN "+review+" THEN 'REVIEW_RANGE' ELSE 'VALID' END"
            parsed='CASE WHEN '+valid+' THEN '+x+' ELSE cast(NULL as decimal(20,8)) END'
            analysis='CASE WHEN '+valid+' AND NOT '+invalid(k,x)+' THEN '+x+' ELSE cast(NULL as decimal(20,8)) END'
            columns += [(k+'_parsed','DECIMAL(20,8)'),(k,'DECIMAL(20,8)'),(k+'_status','STRING')]
            select += [parsed,analysis,status];statuses.append((k,status))
        cols_extra=[('standard_period','STRING'),('statistical_scope','STRING'),('input_file_sha256','STRING'),('rule_version','STRING'),('rule_sha256','STRING'),('quality_flags','STRING'),('source_file_issue_count','INT')]
        columns+=cols_extra
        scope='history_23h_snapshot' if history else 'recent_station_hour' if 'station' in file else 'recent_city_hour'
        flags=["CASE WHEN ("+s+") <> 'VALID' THEN concat("+lit(k+':')+','+s+') ELSE NULL END' for k,s in statuses]
        if air:flags.append("CASE WHEN cast(o.pm25 as decimal(20,8)) > cast(o.pm10 as decimal(20,8)) AND cast(o.pm10 as decimal(20,8))>=0 THEN 'pm25_pm10:REVIEW_INCONSISTENT_ORDER' ELSE NULL END")
        select += ["CASE WHEN o.observation_time < '2026-03-01 00:00:00' THEN 'pre_20260301' ELSE 'from_20260301' END",lit(scope),lit(spec['sha256']),lit(rules['rule_version']),lit(profile['rule_sha256']),"concat_ws(';',"+','.join(flags)+')','coalesce(si.source_file_issue_count,0)']
        remote=hroot+'/warehouse/dwd/'+name+'/batch_id='+b+'/run_id='+run
        sql.append('CREATE EXTERNAL TABLE IF NOT EXISTS '+name+' ('+', '.join(col(k)+' '+typ for k,typ in columns)+') PARTITIONED BY (batch_id STRING,run_id STRING) STORED AS ORC LOCATION '+lit(hroot+'/warehouse/dwd/'+name)+" TBLPROPERTIES ('orc.compress'='SNAPPY','orc.stripe.size'='8388608','orc.compress.size'='32768');\n")
        insert='INSERT OVERWRITE TABLE '+name+' PARTITION (batch_id='+lit(b)+',run_id='+lit(run)+')\nSELECT '+',\n'.join(select)+'\nFROM '+spec['ods_table']+' o LEFT JOIN dim_source_file si ON o.source_file_id=si.source_file_id AND si.batch_id='+lit(b)+' AND si.run_id='+lit(run)+' WHERE o.batch_id='+lit(b)+';\n'
        # candidate partition is new; source issue join is a tiny lookup, use mapjoin.
        insert=insert.replace('SELECT '+select[0],'SELECT /*+ MAPJOIN(si) */ '+select[0],1)
        txt(dest+'/sql/'+name+'.sql',PREFIX+insert)
        schemas['facts'].append({'table':name,'file':file,'columns':columns,'rows':spec['rows'],'hdfs_path':remote,'sql_file':dest+'/sql/'+name+'.sql'})
    # Same-batch/run weather association is a view, keeps the five ORC facts single-grain.
    schemas['enriched_views']=[]
    for air,weather in [('air_city_recent_hour','weather_city_recent_hour'),('air_station_recent_hour','weather_city_recent_hour'),('air_city_history_snapshot','weather_city_history_snapshot')]:
        view='dwd_'+air+'_with_weather'
        # Hive 3.1.3 can persist a SELECT hint in a view as bare MAPJOIN(w),
        # then fail when the metastore expands the view.  The inputs are small
        # enough that the hint is unnecessary, so recreate a portable view.
        body='DROP VIEW IF EXISTS '+view+';\nCREATE VIEW '+view+' AS SELECT a.*,w.source_record_number AS weather_source_record_number,w.source_file_id AS weather_source_file_id,w.input_file_sha256 AS weather_input_file_sha256,'+','.join('w.'+k+' AS weather_'+k+',w.'+k+'_status AS weather_'+k+'_status' for k in WEATHER)+",CASE WHEN w.source_record_number IS NULL THEN 'UNMATCHED' ELSE 'MATCHED_CITY_ERA5_GRID' END AS weather_match_status FROM dwd_"+air+' a LEFT JOIN dwd_'+weather+' w ON a.city_code=w.city_code AND a.observation_time=w.observation_time AND a.batch_id=w.batch_id AND a.run_id=w.run_id;\n'
        sql.append(body);schemas['enriched_views'].append({'view':view,'air_table':'dwd_'+air,'weather_table':'dwd_'+weather,'rows':next(t['rows'] for t in schemas['facts'] if t['table']=='dwd_'+air)})
    schemas.update({'run_id':run,'batch_id':b,'rule_version':rules['rule_version'],'rule_sha256':profile['rule_sha256'],'builder_code_sha256':sha(__file__)})
    write_json(dest+'/schema.json',schemas);txt(dest+'/sql/create_tables.sql','\n'.join(sql));txt(dest+'/sql/build_all.sql',PREFIX+'\n'.join(io.open(x['sql_file'],encoding='utf-8').read() for x in schemas['facts']))
    # Runtime fetch all facts and auxiliary strings with explicit NULL sentinel.
    fetch=[PREFIX]
    for t in schemas['facts']+schemas['auxiliary']:
        fetch += ['SELECT '+lit('__TABLE__:'+t['table'])+';',"SELECT concat_ws('\\t',"+','.join("base64(encode(coalesce(cast("+col(k)+" as string),'__HIVE_NULL__'),'UTF-8'))" for k,typ in t['columns'])+') FROM '+t['table']+' WHERE batch_id='+lit(b)+' AND run_id='+lit(run)+';']
    for v in schemas['enriched_views']:
        cols=['source_record_number','weather_source_record_number','weather_source_file_id','weather_input_file_sha256']+sum(([('weather_'+k),('weather_'+k+'_status')] for k in WEATHER),[])+['weather_match_status']
        fetch += ['SELECT '+lit('__TABLE__:'+v['view'])+';',"SELECT concat_ws('\\t',"+','.join("base64(encode(coalesce(cast("+col(k)+" as string),'__HIVE_NULL__'),'UTF-8'))" for k in cols)+') FROM '+v['view']+' WHERE batch_id='+lit(b)+' AND run_id='+lit(run)+';']
        v['verification_columns']=cols
    write_json(dest+'/schema.json',schemas)
    txt(dest+'/sql/fetch_all.sql','\n'.join(fetch));print('VM56_SQL_READY '+dest);sys.stdout.flush()

if __name__=='__main__':main()
