#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Independently recompute every VM7 output value from immutable inputs."""
from __future__ import print_function,unicode_literals
import argparse,base64,collections,csv,datetime,decimal,gc,io,json,math,os,sys
from vm34_ingest import ROOT,read_json,write_json,sha,reader
from vm56_profile import convert
from vm7_spec import *

NULL='__HIVE_NULL__'
def raw(file):
    d=read_json(ROOT+'/design/warehouse_design.json');spec=next(t for t in d['source_tables'] if t['file']==file+'.csv')
    p=ROOT+'/input/'+d['batch_id']+'/'+file+'.csv';assert sha(p)==spec['sha256']
    f,r=reader(p);h=next(r)
    if sys.version_info[0]<3:h=[x.decode('utf-8') for x in h]
    try:
        for n,row in enumerate(r,1):
            if sys.version_info[0]<3:row=[x.decode('utf-8') for x in row]
            yield dict(zip(h,row),source_record_number=n)
    finally:f.close()

def detail(kind,source):
    _,scope,air,weather,n=next(s for s in SCOPES if s[0]==kind)
    rules=read_json(ROOT+'/design/vm56_quality_rules.json')
    cities={r['city_code']:r for r in raw('city_info')};stations={r['station_code']:r for r in raw('station_info')}
    lookup={(r['city_code'],r['observation_time']):r for r in raw(weather)}
    for a in raw(air):
        stamp=datetime.datetime.strptime(a['observation_time'],'%Y-%m-%d %H:%M:%S');c=cities[a['city_code']];w=lookup[(a['city_code'],a['observation_time'])]
        x={'observation_time':a['observation_time'],'observation_date':a['observation_time'][:10],'observation_hour':stamp.hour,'year_month':a['observation_time'][:7],'calendar_year':stamp.year,'quarter_number':(stamp.month-1)//3+1,'season':'DJF' if stamp.month in [12,1,2] else 'MAM' if stamp.month in [3,4,5] else 'JJA' if stamp.month in [6,7,8] else 'SON','weekday_iso':stamp.isoweekday(),'city_code':a['city_code'],'city_name':c['city_name'],'province_name':c['province_name'],'latitude':float(c['weather_request_latitude']),'longitude':float(c['weather_request_longitude'])}
        if kind=='station':
            s=stations[a['station_code']];x.update(station_code=a['station_code'],station_name=s['station_name'],latitude=float(s['latitude']),longitude=float(s['longitude']))
        flags=[]
        source_fields=CORE+['pm25_24h','pm10_24h']+(['so2_24h','no2_24h'] if kind=='history' else [])+['o3_8h']+(['o3_8h_24h','co_24h'] if kind=='history' else [])
        for k in source_fields:
            _,v,status=convert(a[k],k,rules);x[k]=None if v is None else float(v)
            if status!='VALID':flags.append(k+':'+status)
        if x['pm25'] is not None and x['pm10'] is not None and x['pm25']>x['pm10']:flags.append('pm25_pm10:REVIEW_INCONSISTENT_ORDER')
        for k in WEATHER:
            _,v,_=convert(w[k],k,rules);x[k]=None if v is None else float(v)
        q=x['aqi'];x.update(aqi_sample_level=None if q is None else next((i for i,b in enumerate([50,100,150,200,300],1) if q<=b),6),core_valid_count=sum(x[k] is not None for k in CORE),quality_flags=';'.join(flags),standard_period='pre_20260301' if stamp<datetime.datetime(2026,3,1) else 'from_20260301',statistical_scope=scope,weather_match_status='MATCHED_CITY_ERA5_GRID',source_record_number=a['source_record_number'],source_file_id=a['source_file_id'],source_column_number=a['source_column_number'],weather_source_record_number=w['source_record_number'],weather_source_file_id=w['source_file_id'],source_run_id=source['run_id'],rule_version=rules['rule_version'],analysis_version=VERSION)
        yield x

def summary(kind,source):
    data=collections.defaultdict(list)
    station=kind=='station';hist=kind=='history';entity='station_code' if station else 'city_code'
    for x in detail(kind,source):data[(x[entity],x['year_month'] if hist else x['observation_date'],x['standard_period'])].append(x)
    cal=list(raw('sample_calendar'));flag='history_snapshot' if hist else 'recent_station_hour' if station else 'recent_city_hour'
    planned=collections.Counter((r['sample_date'][:7] if hist else r['sample_date'],'pre_20260301' if r['sample_date']<'2026-03-01' else 'from_20260301') for r in cal if r[flag]=='1')
    entities=list(raw('station_info' if station else 'city_info'))
    scope=next(s[1] for s in SCOPES if s[0]==kind)
    for e in entities:
        for (period,std),cnt in sorted(planned.items()):
            xs=data[(e[entity],period,std)];plan=cnt if hist else 24
            out={'city_code':e['city_code'],'sample_period':period,'standard_period':std,'statistical_scope':scope,'planned_samples':plan,'observed_samples':len(xs),'missing_samples':plan-len(xs),'coverage_ratio':len(xs)/float(plan),'aqi_valid_samples':sum(x['aqi'] is not None for x in xs),'aqi_peak':max([x['aqi'] for x in xs if x['aqi'] is not None] or [None]),'polluted_samples':sum(x['aqi'] is not None and x['aqi']>100 for x in xs),'heavy_pollution_samples':sum(x['aqi'] is not None and x['aqi']>200 for x in xs),'quality_flagged_samples':sum(bool(x['quality_flags']) for x in xs),'source_run_id':source['run_id'],'analysis_version':VERSION}
            if station:out['station_code']=e['station_code']
            for i in range(1,7):out['aqi_level_'+str(i)+'_samples']=sum(x['aqi_sample_level']==i for x in xs)
            for k in metrics(kind):
                vals=[x[k] for x in xs if x[k] is not None]
                out.update({k+'_valid_samples':len(vals),k+'_mean':math.fsum(vals)/len(vals) if vals else None,k+'_min':min(vals) if vals else None,k+'_max':max(vals) if vals else None})
            vals=[x['precipitation'] for x in xs if x['precipitation'] is not None];wind=[x['wind_direction_10m'] for x in xs if x['wind_speed_10m'] is not None and x['wind_speed_10m']>0 and x['wind_direction_10m'] is not None]
            sn=math.fsum(math.sin(math.radians(v)) for v in wind)/len(wind) if wind else None;cs=math.fsum(math.cos(math.radians(v)) for v in wind)/len(wind) if wind else None
            r=math.hypot(sn,cs) if wind else None
            out.update(precipitation_observed_sum=math.fsum(vals) if vals else None,wind_direction_samples=len(wind),wind_mean_sin=sn,wind_mean_cos=cs,wind_resultant_length=r,wind_direction_mean=(math.degrees(math.atan2(sn,cs))+360)%360 if r is not None and r>=1e-8 else None)
            yield out

def distributions(source):
    c=collections.Counter()
    for kind,scope,air,weather,n in SCOPES:
        for x in detail(kind,source):
            if x['aqi'] is not None:c[(scope,x['city_code'],x.get('station_code',''),x['year_month'],x['standard_period'],x['aqi_sample_level'])]+=1
    denom=collections.Counter()
    for k,n in c.items():denom[k[:-1]]+=n
    for k,n in sorted(c.items()):
        x=dict(zip(['statistical_scope','city_code','station_code','year_month','standard_period','aqi_sample_level'],k));x.update(sample_count=n,valid_denominator=denom[k[:-1]],sample_share=n/float(denom[k[:-1]]),source_run_id=source['run_id'],analysis_version=VERSION);yield x

def episodes(source):
    for kind in ['city','station']:
        groups=collections.defaultdict(list)
        for x in detail(kind,source):groups[(x['city_code'],x.get('station_code',''))].append((x['observation_time'],x['aqi'],x['source_record_number']))
        for (city,station),xs in sorted(groups.items()):
            xs.sort();times=[datetime.datetime.strptime(x[0],'%Y-%m-%d %H:%M:%S') for x in xs]
            for threshold in [100,200]:
                start=None
                for i in range(len(xs)+1):
                    ispoll=i<len(xs) and xs[i][1] is not None and xs[i][1]>threshold
                    contiguous=i>0 and i<len(xs) and (times[i]-times[i-1]).total_seconds()==3600
                    if start is not None and (not ispoll or not contiguous):
                        j=i-1
                        lc=start==0 or (times[start]-times[start-1]).total_seconds()!=3600 or xs[start-1][1] is None
                        rc=j==len(xs)-1 or (times[j+1]-times[j]).total_seconds()!=3600 or xs[j+1][1] is None
                        yield {'statistical_scope':'recent_station_hour' if kind=='station' else 'recent_city_hour','city_code':city,'station_code':station,'aqi_threshold':threshold,'episode_start':xs[start][0],'episode_end':xs[j][0],'observed_hours':j-start+1,'aqi_peak':max(x[1] for x in xs[start:j+1]),'left_censored':int(lc),'right_censored':int(rc),'start_source_record_number':xs[start][2],'end_source_record_number':xs[j][2],'source_run_id':source['run_id'],'analysis_version':VERSION}
                        start=None
                    if ispoll and start is None:start=i

def expected(table,source):
    for kind in DETAIL:
        if table==DETAIL[kind]:return detail(kind,source)
        if table==SUMMARY[kind]:return summary(kind,source)
    if table=='ads_aqi_sample_distribution':return distributions(source)
    if table=='dws_pollution_episode':return episodes(source)
    if table=='ads_city_latest':
        latest={}
        for x in detail('city',source):
            if x['city_code'] not in latest or x['observation_time']>latest[x['city_code']]['observation_time']:latest[x['city_code']]=x
        return iter(latest.values())
    if table=='ads_quality_summary':
        p=read_json(source['run_root']+'/quality_profile.json');out=[]
        for t in p['tables']:
            q=t['quality_rows'];out.append(dict(zip([k for k,typ in QUALITY_COLS],[t['table_name'],t['scope'],t['rows']+t['missing_entity_records'],t['rows'],t['missing_entity_records'],t['duplicate_business_keys'],t['core_empty_cells'],q['rows_with_review'],q['rows_with_invalid'],q['rows_with_any_quality_issue'],source['run_id'],VERSION])))
        return iter(out)
    raise ValueError(table)

def normalized(v,typ):
    if v is None or v==NULL:return None
    if typ in ['INT','BIGINT']:return int(v)
    if typ.startswith('DECIMAL') or typ=='DOUBLE':return float(v)
    return v

def main():
    p=argparse.ArgumentParser();p.add_argument('--fetch-file',required=True);p.add_argument('--metadata-file',default=ROOT+'/metadata/vm7_candidate.json');p.add_argument('--output',required=True);p.add_argument('--accept',action='store_true');a=p.parse_args()
    c=read_json(a.metadata_file);s=read_json(c['run_root']+'/schema.json');source=s['source']
    assert sha(ROOT+'/metadata/vm56_current.json')==c['source_current_sha256']
    assert sha(source['run_root']+'/dwd_validation.json')==source['validation_sha256']
    assert sha(ROOT+'/design/vm7_contract.json')==s['contract_sha256']
    specs={t['table']:t for t in s['tables']};seen=set();report=[];current=None;rows={};total_cells=0
    def finish(name,actual):
        t=specs[name];assert name not in seen;seen.add(name);n=0;cells=0
        for x in expected(name,source):
            key=tuple(x[k] for k in t['keys']);assert key in actual,(name,'missing key',key)
            got=actual.pop(key)
            for v,(k,typ) in zip(got,t['columns']):
                want=x[k];value=normalized(v,typ)
                if value is None or want is None:ok=value is None and want is None
                elif typ=='DOUBLE' or typ.startswith('DECIMAL'):
                    delta=abs(value-float(want));ok=delta<=max(1e-7,abs(float(want))*1e-8)
                    if k=='wind_direction_mean':ok=min(delta,abs(delta-360))<=1e-5
                else:ok=value==want
                if not ok:raise AssertionError((name,key,k,want,value))
                cells+=1
            n+=1
        assert not actual,(name,'unexpected rows',len(actual))
        if t['expected_rows'] is not None:assert n==t['expected_rows']
        report.append({'table':name,'rows':n,'cells_compared':cells,'unique_keys':True,'all_values_equal':True})
        print('VM7_VERIFIED '+name+' rows='+str(n));sys.stdout.flush();gc.collect()
        return cells
    with io.open(a.fetch_file,encoding='utf-8') as f:
        for line in f:
            line=line.rstrip('\n')
            if line.startswith('__TABLE__:'):
                if current is not None:total_cells+=finish(current,rows)
                current=line.split(':',1)[1];assert current in specs;rows={};continue
            assert current is not None
            vals=[base64.b64decode(v.encode('ascii')).decode('utf-8') for v in line.split('\t')]
            t=specs[current];assert len(vals)==len(t['columns']);x=dict(zip([k for k,typ in t['columns']],vals))
            key=tuple(normalized(x[k],dict(t['columns'])[k]) for k in t['keys']);assert key not in rows,(current,'duplicate key',key);rows[key]=vals
        if current is not None:total_cells+=finish(current,rows)
    assert seen==set(specs)
    result={'status':'PASS','run_id':c['run_id'],'batch_id':c['batch_id'],'source_run_id':source['run_id'],'tables':report,'total_cells_compared':total_cells,'verified_at_utc':datetime.datetime.utcnow().isoformat()+'Z','fetch_sha256':sha(a.fetch_file),'schema_sha256':sha(c['run_root']+'/schema.json'),'contract_sha256':s['contract_sha256'],'verifier_sha256':sha(__file__),'method':'All Hive DWS/ADS output cells independently recomputed from immutable original CSVs and accepted VM5 quality profile; floats relative 1e-8/absolute 1e-7','forecast_cancelled':True,'station_date_crop':False,'observation_rows_removed':0}
    if a.accept and os.path.exists(c['run_root']+'/validation.json'):raise RuntimeError('Already accepted; preserve original evidence')
    write_json(a.output,result)
    print('VM7_TABLES='+str(len(report)));print('VM7_CELLS_COMPARED='+str(total_cells));print('VM7_VALUE_CHECK=PASS')

if __name__=='__main__':main()
