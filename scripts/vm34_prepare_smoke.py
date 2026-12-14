#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Create isolated dialect/typed-ORC fixtures; no production measurement edits."""
from __future__ import print_function
import csv,io,json,os,sys
from vm34_ingest import ROOT,mkdir,put_verified,write_ods_row

def main():
    path=ROOT+'/quality/vm34_smoke'
    mkdir(path)
    rows=[['1','comma,value','quote"value','back\\slash','中文','','\\N'],
          ['2','','plain','two\\\\slashes','北京','0','tail']]
    if sys.version_info[0]<3:
        rows=[[x.encode('utf-8') if isinstance(x,unicode) else x for x in r] for r in rows]
    f=open(path+'/fixture.csv','wb') if sys.version_info[0]<3 else io.open(path+'/fixture.csv','w',encoding='utf-8',newline='')
    for row in rows:write_ods_row(f,row)
    f.close()
    put_verified(path+'/fixture.csv','/user/hadoop/air_quality_course/checks/vm34_smoke_v2/csv/fixture.csv')
    sql=r'''SET hive.execution.engine=mr;
SET hive.exec.mode.local.auto=false;
SET hive.fetch.task.conversion=more;
SET hive.local.time.zone=Asia/Shanghai;
SET hive.exec.reducers.max=1;
CREATE DATABASE IF NOT EXISTS air_quality_course_checks LOCATION '/user/hadoop/air_quality_course/checks';
USE air_quality_course_checks;
CREATE EXTERNAL TABLE IF NOT EXISTS vm34_csv_fixture_v2 (id STRING,a STRING,b STRING,c STRING,d STRING,e STRING,f STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar"=",", "quoteChar"="\"", "escapeChar"="\\")
STORED AS TEXTFILE LOCATION '/user/hadoop/air_quality_course/checks/vm34_smoke_v2/csv';
SELECT concat_ws('\t',base64(encode(id,'UTF-8')),base64(encode(a,'UTF-8')),base64(encode(b,'UTF-8')),base64(encode(c,'UTF-8')),base64(encode(d,'UTF-8')),base64(encode(e,'UTF-8')),base64(encode(f,'UTF-8'))) FROM vm34_csv_fixture_v2;
CREATE EXTERNAL TABLE IF NOT EXISTS vm34_typed_orc (id INT,n DECIMAL(20,8),ts TIMESTAMP,blank_is_empty BOOLEAN)
STORED AS ORC LOCATION '/user/hadoop/air_quality_course/checks/vm34_smoke/orc';
INSERT OVERWRITE TABLE vm34_typed_orc SELECT cast(id as int),cast('12.34000000' as decimal(20,8)),cast('2026-10-01 00:00:00' as timestamp),e='' FROM vm34_csv_fixture_v2;
SELECT id,n,ts,blank_is_empty FROM vm34_typed_orc;
SELECT count(*),sum(id) FROM vm34_typed_orc;
'''
    if sys.version_info[0]<3:sql=sql.decode('utf-8')
    with io.open(ROOT+'/sql/vm34_smoke.sql','w',encoding='utf-8') as f:f.write(sql)
    print('SMOKE_FIXTURE_READY')

if __name__=='__main__':main()
