#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Back up stopped-cluster metadata and apply narrowly scoped VM3 prerequisites."""
from __future__ import print_function
import argparse
import datetime
import hashlib
import json
import os
import shutil
import socket
import subprocess
import tarfile
import xml.etree.ElementTree as E

ROOT='/home/hadoop/air_quality_course'
BACKUP=ROOT+'/backups/vm34_before_20261210'

def patch_xml(path, updates):
    tree=E.parse(path);root=tree.getroot()
    for key,value in updates.items():
        matches=[p for p in root.findall('property') if p.findtext('name')==key]
        if len(matches)>1:raise RuntimeError('Duplicate property '+key)
        if matches:matches[0].find('value').text=value
        else:
            p=E.SubElement(root,'property');E.SubElement(p,'name').text=key;E.SubElement(p,'value').text=value
    tree.write(path,encoding='UTF-8',xml_declaration=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--action',choices=['backup','configure']);a=p.parse_args()
    node=socket.gethostname()
    if a.action=='backup':
        if os.path.exists(BACKUP+'/COMPLETE.json'):
            print('BACKUP_ALREADY_COMPLETE '+BACKUP);return
        if not os.path.isdir(BACKUP):os.makedirs(BACKUP,0o700)
        configs=['/usr/local/hadoop/etc/hadoop/hdfs-site.xml','/usr/local/hadoop/etc/hadoop/yarn-site.xml','/usr/local/hadoop/etc/hadoop/mapred-site.xml','/usr/local/hadoop/etc/hadoop/hadoop-env.sh','/usr/local/hadoop/etc/hadoop/yarn-env.sh','/usr/local/zookeeper-3.8.0/conf/zoo.cfg']
        for source in configs:shutil.copy2(source,BACKUP+'/'+os.path.basename(source))
        sources=['/usr/local/hadoop/tmp/dfs/name','/usr/local/hadoop/tmp/dfs/jn','/usr/local/zookeeper-3.8.0/tmp']
        archive=BACKUP+'/persistent_metadata.tar.gz'
        with tarfile.open(archive,'w:gz') as tar:
            for source in sources:
                if os.path.isdir(source):tar.add(source,arcname=source.lstrip('/'))
        data={'node':node,'backup':archive,'sha256':hashlib.sha256(open(archive,'rb').read()).hexdigest(),'sources':sources,'created_at_utc':datetime.datetime.utcnow().isoformat()+'Z'}
        with open(BACKUP+'/COMPLETE.json','w') as f:json.dump(data,f,indent=2)
        print(json.dumps(data));return
    if not os.path.isfile(BACKUP+'/COMPLETE.json'):raise RuntimeError('Backup required')
    patch_xml('/usr/local/hadoop/etc/hadoop/hdfs-site.xml',{'dfs.namenode.shared.edits.dir':'qjournal://master:8485;slave1:8485;slave2:8485/mycluster'})
    patch_xml('/usr/local/hadoop/etc/hadoop/yarn-site.xml',{
        'yarn.nodemanager.resource.memory-mb':'768','yarn.nodemanager.resource.cpu-vcores':'2',
        'yarn.scheduler.minimum-allocation-mb':'256','yarn.scheduler.maximum-allocation-mb':'768',
        'yarn.scheduler.increment-allocation-mb':'256','yarn.nodemanager.pmem-check-enabled':'true'})
    patch_xml('/usr/local/hadoop/etc/hadoop/mapred-site.xml',{
        'yarn.app.mapreduce.am.resource.mb':'256','yarn.app.mapreduce.am.command-opts':'-Xmx160m',
        'mapreduce.map.memory.mb':'512','mapreduce.map.java.opts':'-Xmx320m',
        'mapreduce.reduce.memory.mb':'512','mapreduce.reduce.java.opts':'-Xmx320m'})
    print('CONFIGURED '+node+' JN=3, YARN=768MiB/node, AM=256MiB, tasks=512MiB, PMEM_CHECK=true')

if __name__=='__main__':main()
