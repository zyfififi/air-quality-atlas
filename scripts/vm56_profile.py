#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM5: profile a fresh verified Hive ODS fetch; retain all observations."""
from __future__ import print_function, unicode_literals
import argparse,base64,collections,datetime,decimal,hashlib,io,json,os,re,sys,uuid
from vm34_ingest import ROOT,read_json,write_json,sha,mkdir

CORE=['aqi','pm25','pm10','so2','no2','o3','co']
WEATHER=['temperature_2m','relative_humidity_2m','wind_speed_10m','wind_direction_10m','precipitation']
DEC=decimal.Decimal
_CONVERT_CACHE={}

def numeric_fields(t):
    if t['file'].startswith('air_'):return [c['name'] for c in t['columns'] if c['name'] in CORE or c['name'].endswith(('_24h','_8h'))]
    if t['file'].startswith('weather_'):return WEATHER+['grid_latitude','grid_longitude']
    return []

def convert(raw,field,rules):
    key=(field,raw)
    if key not in _CONVERT_CACHE:_CONVERT_CACHE[key]=_convert(raw,field,rules)
    return _CONVERT_CACHE[key]

def _convert(raw,field,rules):
    if raw=='':return None,None,'MISSING'
    if not re.match(rules['numeric_pattern'],raw):return None,None,'PARSE_ERROR'
    try:value=DEC(raw)
    except decimal.InvalidOperation:return None,None,'PARSE_ERROR'
    if abs(value)>=DEC('1000000000000') or max(0,-value.as_tuple().exponent)>8:return None,None,'PRECISION_ERROR'
    invalid=(field not in ['temperature_2m','grid_latitude','grid_longitude'] and value<0)
    invalid=invalid or (field=='relative_humidity_2m' and value>100) or (field=='wind_direction_10m' and value>360)
    invalid=invalid or (field=='grid_latitude' and not -90<=value<=90) or (field=='grid_longitude' and not -180<=value<=180)
    if invalid:return value,None,'INVALID_PHYSICAL_RANGE'
    if (field=='aqi' and value>500) or (field=='temperature_2m' and not -60<=value<=60):return value,value,'REVIEW_RANGE'
    return value,value,'VALID'

def ods_rows(design):
    evidence=read_json(ROOT+'/metadata/'+design['batch_id']+'/ods_validation.json')
    if evidence['status']!='PASS' or sha(evidence['fetch_file'])!=evidence['fetch_sha256']:raise RuntimeError('ODS fetch evidence changed')
    tables={};name=None
    with io.open(evidence['fetch_file'],encoding='utf-8') as f:
        for line in f:
            line=line.rstrip('\n')
            if line.startswith('__TABLE__:'):name=line.split(':',1)[1];tables[name]=[];continue
            cells=[base64.b64decode(x.encode('ascii')).decode('utf-8') for x in line.split('\t')]
            if name is None:raise RuntimeError('Missing ODS marker')
            tables[name].append(cells)
    result={}
    for t in design['source_tables']:
        cols=[c['name'] for c in t['columns']]+['source_record_number']
        rows=tables[t['file']]
        if len(rows)!=t['rows'] or any(len(r)!=len(cols) for r in rows):raise RuntimeError('ODS shape changed')
        result[t['file']]=[dict(zip(cols,row)) for row in rows]
    return result,evidence

def main():
    d=read_json(ROOT+'/design/warehouse_design.json');rules=read_json(ROOT+'/design/vm56_quality_rules.json')
    tables,evidence=ods_rows(d);batch=d['batch_id']
    run='vm56_'+datetime.datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:6]
    dest=ROOT+'/runs/'+run;mkdir(dest)
    city={r['city_code']:r for r in tables['city_info.csv']};stations={r['station_code']:r for r in tables['station_info.csv']}
    sources={r['source_file_id']:r for r in tables['source_files.csv']};cal=tables['sample_calendar.csv']
    issues_by_source=collections.Counter(r['source_file_id'] for r in tables['source_issues.csv'])
    errors=[];stats=[];record_issues=[];coverage=[];missing_keys=[];expected={};parsed_times={}
    for t in d['source_tables']:
        rows=tables[t['file']];keys=[tuple(r[k] for k in t['primary_key']) for r in rows]
        if len(set(keys))!=len(keys) or any(not all(k) for k in keys):errors.append(t['file']+': key')
        if {c['name']:sum(r[c['name']]=='' for r in rows) for c in t['columns']}!=t['empty_cells']:errors.append(t['file']+': empty count')
        if not numeric_fields(t):continue
        fields=numeric_fields(t);statuses={k:collections.Counter() for k in fields};ranges={k:[] for k in fields};quality=collections.Counter();periods=collections.Counter()
        fk=collections.Counter();source_marks=collections.Counter();time_keys=set();entity_hours=collections.defaultdict(set)
        history='history' in t['file'];station='station' in t['file'];air=t['file'].startswith('air_')
        scope='history_23h_snapshot' if history else ('recent_station_hour' if station else 'recent_city_hour')
        for r in rows:
            try:
                if r['observation_time'] not in parsed_times:
                    stamp=datetime.datetime.strptime(r['observation_time'],'%Y-%m-%d %H:%M:%S');assert stamp.strftime('%Y-%m-%d %H:%M:%S')==r['observation_time'] and stamp.minute==stamp.second==0
                    parsed_times[r['observation_time']]=stamp
                stamp=parsed_times[r['observation_time']]
            except (ValueError,AssertionError):errors.append(t['file']+': time');continue
            ent=r['station_code'] if station else r['city_code'];entity_hours[ent].add(r['observation_time']);time_keys.add(r['observation_time'])
            fk['city_missing']+=int(r['city_code'] not in city);fk['source_missing']+=int(r['source_file_id'] not in sources)
            if station:fk['station_missing_or_city_disagrees']+=int(r['station_code'] not in stations or stations[r['station_code']]['city_code']!=r['city_code'])
            marks=[];v={};detail={}
            for k in fields:
                parsed,analysis,status=convert(r[k],k,rules);v[k]=analysis;statuses[k][status]+=1
                if parsed is not None:ranges[k].append(parsed)
                if status!='VALID':marks.append(k+':'+status);detail[k]={'raw':r[k],'status':status}
                if status in ['PARSE_ERROR','PRECISION_ERROR']:errors.append(t['file']+': '+k+' '+status)
            if air and v['pm25'] is not None and v['pm10'] is not None and v['pm25']>v['pm10']:
                marks.append('pm25_pm10:REVIEW_INCONSISTENT_ORDER');quality['pm25_gt_pm10_rows']+=1
            if marks:record_issues.append({'table_name':t['file'],'source_record_number':r['source_record_number'],'city_code':r['city_code'],'station_code':r.get('station_code',''),'observation_time':r['observation_time'],'flags':';'.join(marks),'field_issues_json':json.dumps(detail,ensure_ascii=False,sort_keys=True),'source_file_id':r['source_file_id']})
            quality['rows_with_missing']+=int(any(x.endswith(':MISSING') for x in marks))
            quality['rows_with_invalid']+=int(any(x.endswith(':INVALID_PHYSICAL_RANGE') for x in marks))
            quality['rows_with_review']+=int(any(':REVIEW_' in x for x in marks))
            quality['rows_with_any_quality_issue']+=int(bool(marks))
            periods['pre_20260301' if r['observation_time']<'2026-03-01 00:00:00' else 'from_20260301']+=1
            if air:
                source_marks['nonempty_absent_source_types_rows']+=int(bool(r['absent_source_types']))
                source_marks['source_short_row_flag_rows']+=int(r['source_hour_has_short_row']=='1')
                source_marks['rows_from_source_file_with_reported_issues']+=int(issues_by_source[r['source_file_id']]>0)
        if any(fk.values()):errors.append(t['file']+': FK '+repr(dict(fk)))
        dates=[x['sample_date'] for x in cal if x['history_snapshot' if history else 'recent_station_hour' if station else 'recent_city_hour']=='1']
        plan=set(day+(' 23:00:00' if history else ' %02d:00:00'%h) for day in dates for h in ([23] if history else range(24)))
        for ent in sorted(stations if station else city):
            found=entity_hours[ent];missing=sorted(plan-found);extra=sorted(found-plan)
            coverage.append({'table_name':t['file'],'entity_code':ent,'expected_records':len(plan),'observed_records':len(found),'missing_records':len(missing),'unexpected_records':len(extra),'missing_times_json':json.dumps(missing),'scope':scope})
            if extra:errors.append(t['file']+': out of calendar')
            missing_keys.extend({'table_name':t['file'],'entity_code':ent,'observation_time':s,'reason':'MISSING_OBSERVATION_NOT_IMPUTED'} for s in missing)
        stats.append({'table_name':t['file'],'dwd_table':'dwd_'+t['file'][:-4],'rows':len(rows),'scope':scope,'distinct_source_hours':len(time_keys),'expected_source_hours':len(plan),'missing_source_hours':len(plan-time_keys),'missing_entity_records':sum(x['missing_records'] for x in coverage if x['table_name']==t['file']),'duplicate_business_keys':len(keys)-len(set(keys)),'foreign_key_errors':dict(fk),'fields':{k:{'status_counts':dict(statuses[k]),'min':str(min(ranges[k])) if ranges[k] else None,'max':str(max(ranges[k])) if ranges[k] else None} for k in fields},'quality_rows':dict(quality),'standard_period_rows':dict(periods),'source_marks':dict(source_marks),'core_empty_cells':sum(statuses[k]['MISSING'] for k in CORE) if air else None})
        print('PROFILE_TABLE_DONE '+t['file']);sys.stdout.flush()
    joins=[]
    for name in ['air_city_recent_hour.csv','air_station_recent_hour.csv','air_city_history_snapshot.csv']:
        wname='weather_city_history_snapshot.csv' if 'history' in name else 'weather_city_recent_hour.csv'
        keys=collections.Counter((r['city_code'],r['observation_time']) for r in tables[wname]);rows=tables[name]
        mismatch=sum(keys[(r['city_code'],r['observation_time'])]!=1 for r in rows)
        joins.append({'air_table':name,'weather_table':wname,'air_rows':len(rows),'missing_or_multiple_match_rows':mismatch,'expected_join_rows':sum(max(1,keys[(r['city_code'],r['observation_time'])]) for r in rows)})
        if mismatch:errors.append(name+': weather join')
    overlap={}
    for kind in ['air','weather']:
        recent={(r['city_code'],r['observation_time']) for r in tables[kind+'_city_recent_hour.csv']}
        history={(r['city_code'],r['observation_time']) for r in tables[kind+'_city_history_snapshot.csv']}
        overlap[kind]={'overlapping_city_hour_keys':len(recent & history),'policy':'keep separate scopes; no combined total'}
    for r in tables['source_issues.csv']:
        if r['source_file_id'] not in sources:errors.append('source_issue FK')
    for r in stations.values():
        if r['metadata_source_file_id'] not in sources:errors.append('station metadata FK')
    result={'status':'PASS' if not errors else 'BLOCKED','run_id':run,'batch_id':batch,'rule_version':rules['rule_version'],'rule_sha256':sha(ROOT+'/design/vm56_quality_rules.json'),'code_sha256':sha(__file__),'started_from_verified_hive_fetch_sha256':evidence['fetch_sha256'],'profiled_at_utc':datetime.datetime.utcnow().isoformat()+'Z','tables':stats,'joins':joins,'overlap':overlap,'record_issue_rows':len(record_issues),'source_issue_rows':len(tables['source_issues.csv']),'coverage_entity_rows':len(coverage),'missing_observation_key_rows':len(missing_keys),'errors':sorted(set(errors)),'no_imputation':True,'no_observation_row_deletion':True,'no_daily_aqi':True,'scope':'VM5 profiling, not DWD build acceptance'}
    write_json(dest+'/quality_profile.json',result);write_json(dest+'/record_issues.json',record_issues);write_json(dest+'/time_coverage.json',coverage);write_json(dest+'/missing_observation_keys.json',missing_keys)
    write_json(ROOT+'/metadata/vm56_candidate.json',{'run_id':run,'batch_id':batch,'run_root':dest})
    for t in stats:print('PROFILE '+t['table_name']+' rows='+str(t['rows'])+' missing_records='+str(t['missing_entity_records'])+' core_empty='+str(t['core_empty_cells'])+' quality='+repr(t['quality_rows']))
    print('RUN_ID='+run);print('VM5_PROFILE='+result['status']);print('BLOCKING_ERRORS='+str(len(set(errors))));sys.stdout.flush()
    if errors:raise RuntimeError(repr(sorted(set(errors))))

if __name__=='__main__':main()
