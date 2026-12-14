#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Generate versioned real Hive analytics SQL; no computation on Windows."""
from __future__ import print_function,unicode_literals
import datetime,io,json,os,sys,uuid
from vm34_ingest import ROOT,read_json,write_json,sha,mkdir
from vm7_spec import *

PREFIX='''SET hive.execution.engine=mr;
SET hive.local.time.zone=Asia/Shanghai;
SET hive.exec.mode.local.auto=false;
SET hive.fetch.task.conversion=more;
SET hive.auto.convert.join=false;
SET hive.vectorized.execution.enabled=false;
SET mapreduce.job.reduces=1;
SET hive.exec.reducers.max=1;
SET hive.stats.autogather=false;
SET hive.exec.orc.default.stripe.size=8388608;
SET hive.exec.orc.default.buffer.size=32768;
USE air_quality_course;
'''
def lit(v):return "'"+v.replace('\\','\\\\').replace("'","\\'")+"'"
def textfile(p,s):
    with io.open(p,'w',encoding='utf-8') as f:f.write(s)
def level(x):return 'CASE WHEN '+x+' IS NULL THEN NULL '+''.join('WHEN '+x+' <= '+str(n)+' THEN '+str(i)+' ' for i,n in enumerate([50,100,150,200,300],1))+'ELSE 6 END'
def circular_direction():
    # Hive 3.1.3 in this environment has atan, but no atan2 UDF.
    angle='CASE WHEN a.wind_mean_cos>0 THEN atan(a.wind_mean_sin/a.wind_mean_cos) WHEN a.wind_mean_cos<0 THEN atan(a.wind_mean_sin/a.wind_mean_cos)+3.141592653589793 WHEN a.wind_mean_sin>0 THEN 1.5707963267948966 ELSE 4.71238898038469 END'
    return 'CASE WHEN sqrt(pow(a.wind_mean_sin,2)+pow(a.wind_mean_cos,2))>=0.00000001 THEN pmod(('+angle+')*57.29577951308232+360.0,360.0) ELSE NULL END'

def main():
    current=read_json(ROOT+'/metadata/vm56_current.json');run56=current['run_id'];batch=current['batch_id']
    assert current['status']=='ACCEPTED_VM56' and current['validation_sha256']==sha(current['run_root']+'/dwd_validation.json')
    contract=read_json(ROOT+'/design/vm7_contract.json')
    assert contract['forecast_cancelled'] and not contract['date_crop_station'] and not contract['quality_details_default_jupyter']
    run='vm7_'+datetime.datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:6]
    dest=ROOT+'/runs/'+run;mkdir(dest+'/sql');mkdir(dest+'/logs');mkdir(dest+'/quality')
    schema={'run_id':run,'run_root':dest,'batch_id':batch,'source':current,'analysis_version':VERSION,'contract_sha256':sha(ROOT+'/design/vm7_contract.json'),'builder_sha256':sha(__file__),'spec_sha256':sha(ROOT+'/scripts/vm7_spec.py'),'tables':[]}
    create=[PREFIX];build=[PREFIX];fetch=[PREFIX]
    def filt(alias='',src=False):
        a=alias+'.' if alias else ''
        return a+'batch_id='+lit(batch)+' AND '+a+'run_id='+lit(run56 if src else run)
    def add(name,columns,query,keys,layer='ads',scope='mixed_separate',rows=None):
        path='/user/hadoop/air_quality_course/warehouse/'+layer+'/'+name
        ddl='CREATE EXTERNAL TABLE IF NOT EXISTS '+name+' ('+', '.join('`'+k+'` '+t for k,t in columns)+') PARTITIONED BY (batch_id STRING,run_id STRING) STORED AS ORC LOCATION '+lit(path)+" TBLPROPERTIES ('orc.compress'='SNAPPY','orc.stripe.size'='8388608','orc.compress.size'='32768');"
        create.append(ddl)
        statement='INSERT OVERWRITE TABLE '+name+' PARTITION (batch_id='+lit(batch)+',run_id='+lit(run)+') '+query+';'
        build.extend([statement,'SELECT '+lit('__BUILT__:'+name)+';'])
        textfile(dest+'/sql/'+name+'.sql',PREFIX+statement+'\n')
        fetch.extend(['SELECT '+lit('__TABLE__:'+name)+';',"SELECT concat_ws('\\t',"+','.join("base64(encode(coalesce(cast(`"+k+"` as string),'__HIVE_NULL__'),'UTF-8'))" for k,t in columns)+') FROM '+name+' WHERE '+filt()+';'])
        schema['tables'].append({'table':name,'columns':columns,'keys':keys,'layer':layer,'scope':scope,'expected_rows':rows,'hdfs_path':path+'/batch_id='+batch+'/run_id='+run,'sql_sha256':sha(dest+'/sql/'+name+'.sql')})
    for kind,scope,air,weather,n in SCOPES:
        cols=detail_columns(kind)
        stamp='a.observation_time';month='month('+stamp+')'
        values=[stamp,'a.observation_date','a.observation_hour','substr(cast('+stamp+' as string),1,7)','year('+stamp+')','quarter('+stamp+')',"CASE WHEN "+month+" IN (12,1,2) THEN 'DJF' WHEN "+month+" IN (3,4,5) THEN 'MAM' WHEN "+month+" IN (6,7,8) THEN 'JJA' ELSE 'SON' END",'pmod(datediff(a.observation_date,\'1970-01-05\'),7)+1','a.city_code','c.city_name','c.province_name']
        values += ['s.latitude','s.longitude','a.station_code','s.station_name'] if kind=='station' else ['c.weather_request_latitude','c.weather_request_longitude']
        values += ['a.'+k for k in CORE+ROLL+(EXTRA if kind=='history' else [])]
        values += ['w.'+k for k in WEATHER]
        values += [level('a.aqi'),'+'.join('CASE WHEN a.'+k+' IS NULL THEN 0 ELSE 1 END' for k in CORE),'a.quality_flags','a.standard_period','a.statistical_scope',"CASE WHEN w.source_record_number IS NULL THEN 'UNMATCHED' ELSE 'MATCHED_CITY_ERA5_GRID' END",'a.source_record_number','a.source_file_id','a.source_column_number','w.source_record_number','w.source_file_id',lit(run56),'a.rule_version',lit(VERSION)]
        assert len(values)==len(cols)
        hints='c,w'+(',s' if kind=='station' else '')
        query='SELECT /*+ MAPJOIN('+hints+') */ '+','.join(values)+' FROM dwd_'+air+' a LEFT JOIN dim_city c ON a.city_code=c.city_code AND '+filt('c',True)
        if kind=='station':query+=' LEFT JOIN dim_station s ON a.station_code=s.station_code AND '+filt('s',True)
        query+=' LEFT JOIN dwd_'+weather+' w ON a.city_code=w.city_code AND a.observation_time=w.observation_time AND '+filt('w',True)+' WHERE '+filt('a',True)
        add(DETAIL[kind],cols,query,['station_code' if kind=='station' else 'city_code','observation_time'],scope=scope,rows=n)
    for kind,scope,air,weather,n in SCOPES:
        hist=kind=='history';station=kind=='station';ent='station_code' if station else 'city_code'
        group=['city_code']+(['station_code'] if station else [])
        period='year_month' if hist else 'cast(observation_date as string)'
        gcols=group+['sample_period','standard_period','statistical_scope']
        aggs=['count(*) AS observed_samples','count(aqi) AS aqi_valid_samples','cast(max(aqi) as double) AS aqi_peak']
        aggs += ['sum(CASE WHEN aqi_sample_level='+str(i)+' THEN 1 ELSE 0 END) AS aqi_level_'+str(i)+'_samples' for i in range(1,7)]
        aggs += ['sum(CASE WHEN aqi>100 THEN 1 ELSE 0 END) AS polluted_samples','sum(CASE WHEN aqi>200 THEN 1 ELSE 0 END) AS heavy_pollution_samples',"sum(CASE WHEN quality_flags<>'' THEN 1 ELSE 0 END) AS quality_flagged_samples"]
        for k in metrics(kind):aggs += ['count('+k+') AS '+k+'_valid_samples']+['cast('+fn+'('+k+') as double) AS '+k+'_'+suffix for fn,suffix in [('avg','mean'),('min','min'),('max','max')]]
        cond='wind_speed_10m>0 AND wind_direction_10m IS NOT NULL'
        aggs+=['cast(sum(precipitation) as double) AS precipitation_observed_sum','sum(CASE WHEN '+cond+' THEN 1 ELSE 0 END) AS wind_direction_samples','avg(CASE WHEN '+cond+' THEN sin(cast(wind_direction_10m as double)*0.017453292519943295) ELSE NULL END) AS wind_mean_sin','avg(CASE WHEN '+cond+' THEN cos(cast(wind_direction_10m as double)*0.017453292519943295) ELSE NULL END) AS wind_mean_cos']
        keyselect=','.join(group)+','+period+' AS sample_period,standard_period,statistical_scope'
        a='SELECT '+keyselect+','+','.join(aggs)+' FROM '+DETAIL[kind]+' WHERE '+filt()+' GROUP BY '+','.join(group+[period,'standard_period','statistical_scope'])
        flag='history_snapshot' if hist else 'recent_station_hour' if station else 'recent_city_hour'
        cp='substr(cast(cal.sample_date as string),1,7)' if hist else 'cast(cal.sample_date as string)'
        planned="SELECT "+cp+" AS sample_period,CASE WHEN cal.sample_date<'2026-03-01' THEN 'pre_20260301' ELSE 'from_20260301' END AS standard_period,"+('count(*)' if hist else '24')+' AS planned_samples FROM dim_sample_calendar cal WHERE '+filt('cal',True)+' AND cast(cal.'+flag+' as int)=1 GROUP BY '+cp+",CASE WHEN cal.sample_date<'2026-03-01' THEN 'pre_20260301' ELSE 'from_20260301' END"
        # Aggregate is driven by expected calendar x entity; fully absent periods remain visible.
        entity='dim_station' if station else 'dim_city'
        select=['e.city_code']+(['e.station_code'] if station else [])+['p.sample_period','p.standard_period',lit(scope),'p.planned_samples','coalesce(a.observed_samples,0)','p.planned_samples-coalesce(a.observed_samples,0)','cast(coalesce(a.observed_samples,0) as double)/p.planned_samples']
        cols=summary_columns(kind)
        for k,t in cols[len(select):]:
            if k=='source_run_id':select.append(lit(run56))
            elif k=='analysis_version':select.append(lit(VERSION))
            elif k=='wind_resultant_length':select.append('sqrt(pow(a.wind_mean_sin,2)+pow(a.wind_mean_cos,2))')
            elif k=='wind_direction_mean':select.append(circular_direction())
            elif t=='BIGINT':select.append('coalesce(a.'+k+',0)')
            else:select.append('a.'+k)
        query='SELECT '+','.join(select)+' FROM '+entity+' e CROSS JOIN ('+planned+') p LEFT JOIN ('+a+') a ON e.'+ent+'=a.'+ent+' AND p.sample_period=a.sample_period AND p.standard_period=a.standard_period WHERE '+filt('e',True)
        add(SUMMARY[kind],cols,query,group+['sample_period','standard_period'],'dws',scope)
    sources=[]
    for kind,scope,air,weather,n in SCOPES:
        sources.append('SELECT statistical_scope,city_code,'+('station_code' if kind=='station' else "''")+' AS station_code,year_month,standard_period,aqi_sample_level FROM '+DETAIL[kind]+' WHERE '+filt()+' AND aqi IS NOT NULL')
    grouped='SELECT statistical_scope,city_code,station_code,year_month,standard_period,aqi_sample_level,count(*) AS sample_count FROM ('+' UNION ALL '.join(sources)+') x GROUP BY statistical_scope,city_code,station_code,year_month,standard_period,aqi_sample_level'
    partition='statistical_scope,city_code,station_code,year_month,standard_period'
    window='SELECT *,sum(sample_count) OVER (PARTITION BY '+partition+') AS valid_denominator FROM ('+grouped+') g'
    add('ads_aqi_sample_distribution',DIST_COLS,'SELECT '+partition+',aqi_sample_level,sample_count,valid_denominator,cast(sample_count as double)/valid_denominator,'+lit(run56)+','+lit(VERSION)+' FROM ('+window+') z',partition.split(',')+['aqi_sample_level'])
    # Compare previous/next original observations BEFORE threshold filtering.
    src=' UNION ALL '.join('SELECT statistical_scope,city_code,'+('station_code' if kind=='station' else "''")+' AS station_code,observation_time,aqi,source_record_number FROM '+DETAIL[kind]+' WHERE '+filt() for kind in ['city','station'])
    part='PARTITION BY statistical_scope,city_code,station_code ORDER BY observation_time'
    win='SELECT *,lag(observation_time) OVER ('+part+') AS prev_time,lag(aqi) OVER ('+part+') AS prev_aqi,lead(observation_time) OVER ('+part+') AS next_time,lead(aqi) OVER ('+part+') AS next_aqi FROM ('+src+') s'
    diff='unix_timestamp(observation_time)-unix_timestamp(prev_time)'
    ndiff='unix_timestamp(next_time)-unix_timestamp(observation_time)'
    marks='SELECT s.*,threshold,CASE WHEN prev_time IS NULL OR '+diff+'<>3600 OR prev_aqi IS NULL OR prev_aqi<=threshold THEN 1 ELSE 0 END AS starts,CASE WHEN prev_time IS NULL OR '+diff+'<>3600 OR prev_aqi IS NULL THEN 1 ELSE 0 END AS lc,CASE WHEN next_time IS NULL OR '+ndiff+'<>3600 OR next_aqi IS NULL THEN 1 ELSE 0 END AS rc FROM ('+win+') s LATERAL VIEW explode(array(100,200)) t AS threshold WHERE aqi>threshold'
    blocks='SELECT *,sum(starts) OVER (PARTITION BY statistical_scope,city_code,station_code,threshold ORDER BY observation_time ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS episode_id FROM ('+marks+') m'
    query='SELECT statistical_scope,city_code,station_code,threshold,min(observation_time),max(observation_time),count(*),cast(max(aqi) as double),max(lc),max(rc),min(source_record_number),max(source_record_number),'+lit(run56)+','+lit(VERSION)+' FROM ('+blocks+') b GROUP BY statistical_scope,city_code,station_code,threshold,episode_id'
    add('dws_pollution_episode',EPISODE_COLS,query,['statistical_scope','city_code','station_code','aqi_threshold','episode_start'],'dws')
    cols=detail_columns('city')
    query='SELECT '+','.join('`'+k+'`' for k,t in cols)+' FROM (SELECT *,row_number() OVER (PARTITION BY city_code ORDER BY observation_time DESC) AS rn FROM ads_city_hour WHERE '+filt()+') a WHERE rn=1'
    add('ads_city_latest',cols,query,['city_code'],rows=31,scope='recent_city_hour')
    # Lightweight quality summary, preserving VM5 issue detail outside default Jupyter inputs.
    profile=read_json(current['run_root']+'/quality_profile.json');unions=[]
    for t in profile['tables']:
        q=t['quality_rows'];vals=[lit(t['table_name']),lit(t['scope']),str(t['rows']+t['missing_entity_records']),str(t['rows']),str(t['missing_entity_records']),str(t['duplicate_business_keys']),str(t['core_empty_cells']) if t['core_empty_cells'] is not None else 'cast(NULL as bigint)',str(q['rows_with_review']),str(q['rows_with_invalid']),str(q['rows_with_any_quality_issue']),lit(run56),lit(VERSION)]
        unions.append('SELECT '+','.join(vals))
    add('ads_quality_summary',QUALITY_COLS,' UNION ALL '.join(unions),['source_table'],rows=5)
    dictionary=[]
    for table in schema['tables']:
        for k,t in table['columns']+[('batch_id','STRING'),('run_id','STRING')]:dictionary.append({'table_name':table['table'],'field_name':k,'hive_type':t,'unit':unit(k),'meaning':meaning(k),'scope':table['scope']})
    write_json(dest+'/field_dictionary.json',dictionary)
    write_json(dest+'/schema.json',schema)
    textfile(dest+'/sql/create.sql','\n'.join(create)+'\n')
    textfile(dest+'/sql/build.sql','\n'.join(build)+'\n')
    textfile(dest+'/sql/fetch.sql','\n'.join(fetch)+'\n')
    candidate={'run_id':run,'run_root':dest,'batch_id':batch,'source_run_id':run56,'source_current_sha256':sha(ROOT+'/metadata/vm56_current.json'),'analysis_version':VERSION}
    write_json(ROOT+'/metadata/vm7_candidate.json',candidate)
    print('VM7_SQL_READY '+dest+' TABLES='+str(len(schema['tables']))+' FIELDS='+str(len(dictionary)))

if __name__=='__main__':main()
