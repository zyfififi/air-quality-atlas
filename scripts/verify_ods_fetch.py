#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Compare every Hive-fetched ODS cell with immutable input, including blanks."""
from __future__ import print_function
import argparse
import base64
import datetime
import io
import json
import os
import sys
from vm34_ingest import reader,sha,read_json,write_json,ROOT

def main():
    p=argparse.ArgumentParser();p.add_argument('--fetch-file');a=p.parse_args()
    design=read_json(ROOT+'/design/warehouse_design.json');batch=design['batch_id']
    actual={};current=None
    fetched=a.fetch_file or ROOT+'/quality/'+batch+'/ods_fetch_base64.tsv'
    with io.open(fetched,encoding='utf-8') as f:
        for line in f:
            line=line.rstrip('\n')
            if line.startswith('__TABLE__:'):
                current=line.split(':',1)[1];actual[current]=[];continue
            if current is None:raise RuntimeError('Unexpected Hive output before table marker '+line)
            cells=[base64.b64decode(c.encode('ascii')) for c in line.split('\t')]
            if sys.version_info[0]>=3:cells=[c.decode('utf-8') for c in cells]
            actual[current].append(cells)
    report=[];total_cells=0
    for spec in design['source_tables']:
        raw=ROOT+'/input/'+batch+'/'+spec['file']
        if sha(raw)!=spec['sha256']:raise RuntimeError('Raw hash changed')
        f,r=reader(raw);next(r);expected=[row+[str(i)] for i,row in enumerate(r,1)];f.close()
        found=actual.get(spec['file'],[])
        if len(found)!=len(expected):raise RuntimeError('Hive row mismatch '+spec['file']+' '+str(len(found)))
        by_id={int(row[-1]):row for row in found}
        if len(by_id)!=len(found):raise RuntimeError('Duplicate source_record_number '+spec['file'])
        for i,row in enumerate(expected,1):
            if by_id.get(i)!=row:raise RuntimeError('Hive cell mismatch '+spec['file']+' record='+str(i)+' expected='+repr(row)+' actual='+repr(by_id.get(i)))
        cells=len(expected)*len(spec['columns']);total_cells+=cells
        report.append({'file':spec['file'],'ods_table':spec['ods_table'],'rows':len(found),'source_cells_compared':cells,'all_cells_equal':True,'empty_cells':spec['empty_cells']})
        print('ODS_OK '+spec['ods_table']+' rows='+str(len(found)))
    result={'batch_id':batch,'status':'PASS','verified_at_utc':datetime.datetime.utcnow().isoformat()+'Z','fetch_file':fetched,'fetch_sha256':sha(fetched),'total_rows':sum(x['rows'] for x in report),'total_source_cells_compared':total_cells,'tables':report,'method':'Hive base64 UTF-8 fetch; compare every source cell by appended CSV logical record number; order independent','numeric_cleaning_performed':False}
    dest=ROOT+'/metadata/'+batch+'/ods_validation.json'
    write_json(dest,result)
    print('TOTAL_ODS_ROWS='+str(result['total_rows']));print('SOURCE_CELLS_COMPARED='+str(total_cells));print('VM34_ODS_CHECK=PASS')

if __name__=='__main__':main()
