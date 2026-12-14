#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Python2/3 CSV normalization and HDFS ingestion. No measurement cleaning."""
from __future__ import print_function
import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import time

ROOT='/home/hadoop/air_quality_course'
HDFS='/usr/local/hadoop/bin/hdfs'

def read_json(p):
    with io.open(p,encoding='utf-8') as f:return json.load(f)

def write_json(path,data):
    text=json.dumps(data,ensure_ascii=False,indent=2)
    if sys.version_info[0]<3 and isinstance(text,str):text=text.decode('utf-8')
    with io.open(path,'w',encoding='utf-8') as f:f.write(text)

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def reader(p,stage=False):
    if sys.version_info[0]<3:
        f=open(p,'rb')
        if f.read(3)!=b'\xef\xbb\xbf':f.seek(0)
    else:f=io.open(p,'r',encoding='utf-8-sig',newline='')
    kwargs={'escapechar':'\\','doublequote':False} if stage else {}
    return f,csv.reader(f,**kwargs)

def mkdir(p):
    if not os.path.isdir(p):os.makedirs(p)

def write_ods_row(out,row):
    # Python 2 csv.writer does not escape escapechar itself (bpo-12178).
    # Explicit QUOTE_ALL serialization produces identical bytes on Python 2/3.
    out.write(','.join('"'+x.replace('\\','\\\\').replace('"','\\"')+'"' for x in row)+'\n')

def call(args):
    p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    out,err=p.communicate()
    if p.returncode:raise RuntimeError('Command failed: '+repr(args)+'\n'+err.decode('utf-8','replace'))
    return out.decode('utf-8','replace')

def hdfs(*args):return call([HDFS,'dfs']+list(args))

def put_verified(local,remote):
    exists=subprocess.call([HDFS,'dfs','-test','-e',remote])==0
    if not exists:
        hdfs('-mkdir','-p',os.path.dirname(remote));hdfs('-put',local,remote)
    p=subprocess.Popen([HDFS,'dfs','-cat',remote],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    h=hashlib.sha256()
    for chunk in iter(lambda:p.stdout.read(1024*1024),b''):h.update(chunk)
    err=p.stderr.read();rc=p.wait()
    if rc or h.hexdigest()!=sha(local):raise RuntimeError('HDFS hash mismatch '+remote+' '+err.decode('utf-8','replace'))
    return h.hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument('--action',choices=['normalize','hdfs','sql'],required=True);a=p.parse_args()
    design=read_json(ROOT+'/design/warehouse_design.json');batch=design['batch_id']
    incoming=ROOT+'/input/'+batch;meta=ROOT+'/metadata/'+batch;stage=ROOT+'/stage/'+batch
    mkdir(meta);mkdir(stage)
    if sha(meta+'/manifest.json')!=design['input_manifest_sha256']:raise RuntimeError('Manifest hash changed')
    manifest=read_json(meta+'/manifest.json')
    if a.action=='normalize':
        records=[]
        for spec in design['source_tables']:
            raw=incoming+'/'+spec['file']; target=stage+'/'+spec['file']
            if sha(raw)!=spec['sha256'] or os.stat(raw).st_size!=spec['bytes']:raise RuntimeError('Raw hash mismatch '+raw)
            f,r=reader(raw);header=next(r);expected=[x['name'] for x in spec['columns']]
            if sys.version_info[0]<3:expected=[s.encode('utf-8') for s in expected]
            if header!=expected:raise RuntimeError('Header mismatch '+raw)
            out=open(target,'wb') if sys.version_info[0]<3 else io.open(target,'w',encoding='utf-8',newline='')
            count=0
            empty={k:0 for k in expected}
            for count,row in enumerate(r,1):
                if len(row)!=len(header):raise RuntimeError('Width mismatch '+raw)
                for k,v in zip(header,row):empty[k]+=int(v=='')
                write_ods_row(out,row+[str(count)])
            f.close();out.close()
            if count!=spec['rows']:raise RuntimeError('Row mismatch '+raw)
            if sys.version_info[0]<3:empty={k.decode('utf-8'):v for k,v in empty.items()}
            if empty!=spec['empty_cells']:raise RuntimeError('Empty-cell count changed')
            # Independent parse and all-cell equality in normalized stage.
            f,r=reader(raw);next(r);g,s=reader(target,True)
            checked=0
            for checked,row in enumerate(r,1):
                stage_row=next(s)
                if row+[str(checked)]!=stage_row:raise RuntimeError('Stage cell mismatch '+raw+' '+str(checked))
            try:next(s);raise RuntimeError('Stage has extra records')
            except StopIteration:pass
            f.close();g.close()
            records.append({'file':spec['file'],'rows':count,'raw_sha256':sha(raw),'stage_sha256':sha(target),'stage_bytes':os.stat(target).st_size,'all_source_cells_unchanged':True,'empty_cells':empty})
            print('NORMALIZED '+spec['file']+' rows='+str(count));sys.stdout.flush()
        report={'batch_id':batch,'tables':records,'raw_bytes_unchanged':True,'measurement_cleaning_performed':False,'ods_record_number_appended':True}
        write_json(meta+'/normalization_report.json',report)
    elif a.action=='hdfs':
        report=read_json(meta+'/normalization_report.json');transfers=[]
        for spec in design['source_tables']:
            rawremote=spec['raw_hdfs_path'].format(batch_id=batch)+'/'+spec['file']
            odsremote=spec['ods_hdfs_path'].format(batch_id=batch)+'/part-00000.csv'
            for local,remote in [(incoming+'/'+spec['file'],rawremote),(stage+'/'+spec['file'],odsremote)]:
                hashed=put_verified(local,remote);transfers.append({'path':remote,'sha256':hashed})
            print('HDFS_VERIFIED '+spec['file']);sys.stdout.flush()
        root=design['hdfs_root']
        for name in ['manifest.json','normalization_report.json']:
            put_verified(meta+'/'+name,root+'/metadata/'+batch+'/'+name)
        write_json(meta+'/hdfs_transfer_report.json',{'batch_id':batch,'files':transfers,'all_hashes_match':True})
    else:
        sql=io.open(ROOT+'/design/ods_ddl_preview.sql',encoding='utf-8').read()
        sql='SET hive.execution.engine=mr;\nSET hive.fetch.task.conversion=more;\nSET hive.local.time.zone=Asia/Shanghai;\n'+sql
        for spec in design['source_tables']:
            sql+="\nALTER TABLE air_quality_course.%s ADD IF NOT EXISTS PARTITION (batch_id='%s') LOCATION '%s';\n"%(spec['ods_table'],batch,spec['ods_hdfs_path'].format(batch_id=batch))
        with io.open(ROOT+'/sql/vm34_create_ods.sql','w',encoding='utf-8') as f:f.write(sql)
        verify=['SET hive.execution.engine=mr;','SET hive.fetch.task.conversion=more;','USE air_quality_course;']
        for spec in design['source_tables']:
            # SELECT without aggregates is a fetch task, keeping VM4 independent of heavy MR.
            cols=', '.join("base64(encode(coalesce(`%s`, '__HIVE_NULL__'),'UTF-8'))"%c['name'] for c in spec['columns']+spec['ods_appended_columns'])
            verify.append("SELECT '__TABLE__:%s';"%spec['file'])
            verify.append("SELECT concat_ws('\\t', %s) FROM `%s` WHERE batch_id='%s';"%(cols,spec['ods_table'],batch))
        with io.open(ROOT+'/sql/vm34_fetch_ods.sql','w',encoding='utf-8') as f:f.write('\n'.join(verify))
        print('SQL_READY '+ROOT+'/sql/vm34_create_ods.sql')

if __name__=='__main__':main()
