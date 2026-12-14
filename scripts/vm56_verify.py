#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Independently reconcile every Hive typed/raw/status/lineage cell and join."""
from __future__ import print_function,unicode_literals
import argparse,base64,collections,datetime,decimal,hashlib,io,json,os,sys
from vm34_ingest import ROOT,read_json,write_json,sha,reader
from vm56_profile import convert,numeric_fields,CORE,WEATHER

NULL='__HIVE_NULL__'
def same(actual,expected,typ):
    if expected is None:return actual==NULL
    if actual==NULL:return False
    if typ.startswith('DECIMAL'):return decimal.Decimal(actual)==decimal.Decimal(expected)
    if typ in ['INT','BIGINT']:return int(actual)==int(expected)
    return actual==expected

def decode_tsv(s):
    if s=='\\N':return None
    out=[];i=0
    while i<len(s):
        if s[i]=='\\' and i+1<len(s):
            i+=1;out.append({'t':'\t','n':'\n','r':'\r','\\':'\\'}.get(s[i],s[i]))
        else:out.append(s[i])
        i+=1
    return ''.join(out)

def main():
    p=argparse.ArgumentParser();p.add_argument('--fetch-file',required=True);p.add_argument('--accept',action='store_true');p.add_argument('--metadata-file',default=ROOT+'/metadata/vm56_candidate.json');p.add_argument('--output');a=p.parse_args()
    candidate=read_json(a.metadata_file);dest=candidate['run_root'];s=read_json(dest+'/schema.json');d=read_json(ROOT+'/design/warehouse_design.json');rules=read_json(ROOT+'/design/vm56_quality_rules.json')
    assert candidate['run_id']==s['run_id'] and candidate['batch_id']==s['batch_id']==d['batch_id']
    if a.accept and os.path.exists(dest+'/dwd_validation.json'):
        raise RuntimeError('Already validated; use a separate --output for read-only revalidation')
    if not a.accept and not a.output:
        raise RuntimeError('Read-only revalidation requires a separate --output; preserve accepted evidence')
    assert s['rule_sha256']==sha(ROOT+'/design/vm56_quality_rules.json')
    specs={t['file']:t for t in d['source_tables']}
    source_issues=collections.Counter()
    f,r=reader(ROOT+'/input/'+d['batch_id']+'/source_issues.csv');h=next(r)
    for row in r:source_issues[dict(zip(h,row))['source_file_id']]+=1
    f.close();current=None;observed=[];reports=[]
    facts={x['table']:x for x in s['facts']};aux={x['table']:x for x in s['auxiliary']};views={x['view']:x for x in s['enriched_views']}
    def raw_table(file):
        spec=specs[file];path=ROOT+'/input/'+d['batch_id']+'/'+file
        assert sha(path)==spec['sha256'];f,r=reader(path);h=next(r);rows=[]
        for n,row in enumerate(r,1):
            if sys.version_info[0]<3:row=[x.decode('utf-8') for x in row]
            rows.append(dict(zip(h,row),source_record_number=str(n)))
        f.close();return rows
    # HEADER bytes remain ASCII; dictionary keys interoperate with Unicode on Py2.
    def finish(name,rows):
        assert name not in [x['table'] for x in reports],(name,'duplicate table marker')
        expected_width=len((facts.get(name) or aux.get(name))['columns']) if name not in views else len(views[name]['verification_columns'])
        assert all(len(row)==expected_width for row in rows),(name,'column count')
        if name in facts:
            t=facts[name];spec=specs[t['file']];raw=raw_table(t['file']);fields=numeric_fields(spec);byid={int(row[[k for k,typ in t['columns']].index('source_record_number')]):row for row in rows}
            assert len(byid)==len(rows)==len(raw),(name,'row/key count')
            for n,o in enumerate(raw,1):
                actual=byid[n];expected={};flags=[]
                for c in spec['columns']:
                    k=c['name'];expected[k+'_raw' if k in fields or k=='observation_time' else k]=o[k]
                for k in fields:
                    parsed,analysis,status=convert(o[k],k,rules);expected[k+'_parsed']=parsed;expected[k]=analysis;expected[k+'_status']=status
                    if status!='VALID':flags.append(k+':'+status)
                if t['file'].startswith('air_'):
                    x=convert(o['pm25'],'pm25',rules)[1];y=convert(o['pm10'],'pm10',rules)[1]
                    if x is not None and y is not None and x>y:flags.append('pm25_pm10:REVIEW_INCONSISTENT_ORDER')
                expected.update({'source_record_number':n,'observation_time':o['observation_time'],'observation_date':o['observation_time'][:10],'observation_hour':int(o['observation_time'][11:13]),'standard_period':'pre_20260301' if o['observation_time']<'2026-03-01 00:00:00' else 'from_20260301','statistical_scope':'history_23h_snapshot' if 'history' in t['file'] else 'recent_station_hour' if 'station' in t['file'] else 'recent_city_hour','input_file_sha256':spec['sha256'],'rule_version':rules['rule_version'],'rule_sha256':s['rule_sha256'],'quality_flags':';'.join(flags),'source_file_issue_count':source_issues[o['source_file_id']]})
                for v,(k,typ) in zip(actual,t['columns']):
                    if not same(v,expected[k],typ):raise RuntimeError(name+' record='+str(n)+' '+k+' expected='+repr(expected[k])+' actual='+repr(v))
        elif name in aux:
            t=aux[name];path=dest+'/auxiliary/'+name+'.tsv';assert sha(path)==t['sha256']
            expected=[]
            with io.open(path,encoding='utf-8') as f:
                for line in f:expected.append([decode_tsv(x) for x in line.rstrip('\n').split('\t')])
            def signature(row):
                out=[]
                for value,(k,typ) in zip(row,t['columns']):
                    if value is None or value==NULL:out.append(NULL)
                    elif typ.startswith('DECIMAL'):out.append(str(decimal.Decimal(value).normalize()))
                    elif typ in ['BIGINT','INT']:out.append(str(int(value)))
                    else:out.append(value)
                return tuple(out)
            assert collections.Counter(signature(r) for r in rows)==collections.Counter(signature(r) for r in expected),(name,'auxiliary content mismatch')
        else:
            v=views[name];air=raw_table(v['air_table'][4:]+'.csv');weather=raw_table(v['weather_table'][4:]+'.csv');lookup={(r['city_code'],r['observation_time']):r for r in weather};columns=v['verification_columns'];byid={int(row[0]):dict(zip(columns,row)) for row in rows}
            assert len(byid)==len(rows)==len(air),(name,'join cardinality')
            for n,o in enumerate(air,1):
                actual=byid[n];w=lookup[(o['city_code'],o['observation_time'])]
                assert int(actual['weather_source_record_number'])==int(w['source_record_number'])
                assert actual['weather_source_file_id']==w['source_file_id']
                assert actual['weather_input_file_sha256']==specs[v['weather_table'][4:]+'.csv']['sha256']
                assert actual['weather_match_status']=='MATCHED_CITY_ERA5_GRID'
                for k in WEATHER:
                    parsed,value,status=convert(w[k],k,rules)
                    assert same(actual['weather_'+k],value,'DECIMAL(20,8)') and actual['weather_'+k+'_status']==status,(name,n,k)
        expected_count=(facts.get(name) or aux.get(name) or views.get(name))['rows'];assert len(rows)==expected_count
        reports.append({'table':name,'rows':len(rows),'all_cells_equal':True,'columns':len(rows[0]) if rows else len((aux.get(name) or facts.get(name))['columns'])})
        print('VERIFIED '+name+' rows='+str(len(rows)));sys.stdout.flush()
    with io.open(a.fetch_file,encoding='utf-8') as f:
        for line in f:
            line=line.rstrip('\n')
            if line.startswith('__TABLE__:'):
                if current is not None:finish(current,observed)
                current=line.split(':',1)[1];observed=[]
                if current not in facts and current not in aux and current not in views:raise RuntimeError('Unexpected table')
            else:
                if current is None:raise RuntimeError('Unexpected query output')
                observed.append([base64.b64decode(x.encode('ascii')).decode('utf-8') for x in line.split('\t')])
        if current is not None:finish(current,observed)
    assert set(x['table'] for x in reports)==set(facts)|set(aux)|set(views)
    result={'status':'PASS','run_id':s['run_id'],'batch_id':s['batch_id'],'rule_version':s['rule_version'],'rule_sha256':s['rule_sha256'],'schema_sha256':sha(dest+'/schema.json'),'fetch_sha256':sha(a.fetch_file),'fetch_file':a.fetch_file,'verified_at_utc':datetime.datetime.utcnow().isoformat()+'Z','tables':reports,'fact_rows':sum(t['rows'] for t in s['facts']),'row_deletions':0,'weather_view_rows':sum(v['rows'] for v in s['enriched_views']),'method':'every raw, parsed, analysis, status, lineage and auxiliary value vs immutable input/profile; real Hive ORC and join results','verified_code_sha256':sha(__file__)}
    write_json(a.output or dest+'/dwd_validation.json',result)
    if a.accept:
        current=dict(candidate,status='ACCEPTED_VM56',validation_sha256=sha(dest+'/dwd_validation.json'),rule_sha256=s['rule_sha256'])
        temp=ROOT+'/metadata/vm56_current.json.tmp';write_json(temp,current);os.rename(temp,ROOT+'/metadata/vm56_current.json')
    print('DWD_FACT_ROWS='+str(result['fact_rows']));print('WEATHER_JOIN_ROWS='+str(result['weather_view_rows']));print('VM56_DWD_CHECK=PASS')

if __name__=='__main__':main()
