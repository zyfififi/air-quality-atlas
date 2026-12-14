#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Read-only current-input and HDFS checks; Python 2.7/3."""
from __future__ import print_function
import argparse,csv,io,json,os,subprocess,sys
from vm34_ingest import ROOT,HDFS,sha,reader,read_json,call

def main():
    p=argparse.ArgumentParser();p.add_argument('--section',choices=['input','hdfs','evidence'],required=True);p.add_argument('--save-hdfs-report',action='store_true');a=p.parse_args()
    d=read_json(ROOT+'/design/warehouse_design.json');b=d['batch_id'];meta=ROOT+'/metadata/'+b
    if sha(meta+'/manifest.json')!=d['input_manifest_sha256']:raise RuntimeError('Manifest mismatch')
    if a.section=='input':
        total=0
        for t in d['source_tables']:
            fpath=ROOT+'/input/'+b+'/'+t['file']
            if sha(fpath)!=t['sha256']:raise RuntimeError('Input hash mismatch '+t['file'])
            f,r=reader(fpath);next(r);n=sum(1 for _ in r);f.close()
            if n!=t['rows']:raise RuntimeError('Input row mismatch')
            total+=n;print('INPUT_OK %-38s rows=%s'%(t['file'],n))
        print('INPUT_FILES=11 TOTAL_ROWS='+str(total));print('VM3_INPUT_CHECK=PASS')
    elif a.section=='hdfs':
        import hashlib
        norm=read_json(meta+'/normalization_report.json');stages={x['file']:x for x in norm['tables']}
        files=[]
        for t in d['source_tables']:
            files.extend([(t['raw_hdfs_path'].format(batch_id=b)+'/'+t['file'],t['sha256'],t['bytes']),
                          (t['ods_hdfs_path'].format(batch_id=b)+'/part-00000.csv',stages[t['file']]['stage_sha256'],stages[t['file']]['stage_bytes'])])
        for name in ['manifest.json','normalization_report.json']:
            files.append((d['hdfs_root']+'/metadata/'+b+'/'+name,sha(meta+'/'+name),os.stat(meta+'/'+name).st_size))
        q=subprocess.Popen([HDFS,'dfs','-cat']+[x[0] for x in files],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        for path,expected,size in files:
            h=hashlib.sha256();remaining=size
            while remaining:
                part=q.stdout.read(min(1024*1024,remaining))
                if not part:raise RuntimeError('Truncated HDFS content '+path)
                remaining-=len(part);h.update(part)
            if h.hexdigest()!=expected:raise RuntimeError('HDFS content mismatch '+path)
            print('HDFS_HASH_OK '+path.rsplit('/',1)[-1])
        extra=q.stdout.read();err=q.stderr.read();rc=q.wait()
        if rc or extra:raise RuntimeError('HDFS stream failure '+repr(err))
        out=call([HDFS,'fsck',d['hdfs_root'],'-files','-blocks','-locations'])
        if 'is HEALTHY' not in out or 'is CORRUPT' in out:raise RuntimeError('Project fsck failure '+out)
        import re
        reps=[int(x) for x in re.findall(r'Live_repl=(\d+)',out)]
        if not reps or any(x!=2 for x in reps):raise RuntimeError('Project blocks must have exactly two live replicas')
        if a.save_hdfs_report:
            from vm34_ingest import write_json
            write_json(meta+'/hdfs_transfer_report.json',{'batch_id':b,'files':[{'path':p,'sha256':h,'bytes':n} for p,h,n in files],'all_hashes_match':True,'live_replicas':2,'project_fsck':'HEALTHY'})
        print('PROJECT_BLOCKS='+str(len(reps))+' ALL_LIVE_REPLICAS=2');print('VM3_HDFS_CHECK=PASS')
    else:
        # Evidence describes a completed all-cell Hive query, not a fresh query.
        v=read_json(meta+'/ods_validation.json')
        if v['status']!='PASS' or v['batch_id']!=b or v['total_rows']!=213378:raise RuntimeError('ODS evidence invalid')
        for t in v['tables']:print('VERIFIED_ODS %-38s rows=%s'%(t['ods_table'],t['rows']))
        print('HIVE_VERIFIED_ROWS='+str(v['total_rows']))
        print('SOURCE_CELLS_COMPARED='+str(v['total_source_cells_compared']))
        print('EVIDENCE_ONLY: use vm34_verify_live.sh for a fresh Hive all-cell check')
        print('VM4_RECORDED_ODS_CHECK=PASS')
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as e:print('CHECK_FAILED '+str(e));sys.exit(1)
