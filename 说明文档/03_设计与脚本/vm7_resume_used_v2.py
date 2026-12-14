#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Repair unsupported atan2 in an unaccepted candidate; preserve failed SQL/logs."""
from __future__ import print_function,unicode_literals
import io,os
from vm34_ingest import ROOT,read_json,write_json,sha
from vm7_build_v2 import PREFIX,circular_direction,textfile

def main():
    c=read_json(ROOT+'/metadata/vm7_candidate.json');dest=c['run_root'];s=read_json(dest+'/schema.json')
    assert not os.path.exists(dest+'/validation.json')
    output=io.open(dest+'/logs/build.out',encoding='utf-8').read()
    completed=[x.split(':',1)[1] for x in output.splitlines() if x.startswith('__BUILT__:')]
    assert completed==['ads_city_hour','ads_station_hour','ads_history_23h_detail']
    old='CASE WHEN sqrt(pow(a.wind_mean_sin,2)+pow(a.wind_mean_cos,2))>=0.00000001 THEN pmod(atan2(a.wind_mean_sin,a.wind_mean_cos)*57.29577951308232+360.0,360.0) ELSE NULL END'
    sql=[PREFIX];full=[PREFIX];repairs=[]
    for t in s['tables']:
        p=dest+'/sql/'+t['table']+'.sql';original=io.open(p,encoding='utf-8').read();fixed=original.replace(old,circular_direction())
        if fixed!=original:
            q=dest+'/sql/'+t['table']+'_v2.sql';textfile(q,fixed);repairs.append({'table':t['table'],'original_sql_sha256':sha(p),'fixed_sql_sha256':sha(q)});t['sql_sha256']=sha(q)
        statement=fixed[len(PREFIX):]
        full += [statement,'SELECT \'__BUILT__:'+t['table']+'\';']
        if t['table'] not in completed:sql += [statement,'SELECT \'__BUILT__:'+t['table']+'\';']
    assert len(repairs)==3
    textfile(dest+'/sql/build_remaining_v2.sql','\n'.join(sql))
    textfile(dest+'/sql/build_fixed_v2.sql','\n'.join(full))
    if not os.path.exists(dest+'/schema_initial.json'):write_json(dest+'/schema_initial.json',read_json(dest+'/schema.json'))
    s['compatibility_repair']='atan2 unsupported; atan with explicit quadrants; completed detail inserts preserved'
    write_json(dest+'/schema.json',s);write_json(dest+'/sql_repair.json',{'completed_preserved':completed,'repairs':repairs,'resume_sql_sha256':sha(dest+'/sql/build_remaining_v2.sql')})
    print('VM7_REPAIR_READY PRESERVED=3 REMAINING=7')

if __name__=='__main__':main()
