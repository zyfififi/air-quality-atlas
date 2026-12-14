#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Read-only VM2 acceptance. Python 2.7 / 3, standard library only."""
from __future__ import print_function
import hashlib
import json
import os
import re
import sys


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    failures = []
    def check(ok, label):
        print(('PASS ' if ok else 'FAIL ') + label)
        if not ok:
            failures.append(label)
    manifest_path = os.path.join(root, 'design', 'SHA256SUMS')
    with open(manifest_path, 'rb') as f:
        lines = f.read().decode('ascii').splitlines()
    for line in lines:
        expected, relative = line.split('  ', 1)
        path = os.path.abspath(os.path.join(root, relative))
        check(path.startswith(root + os.sep), 'safe_path ' + relative)
        if not path.startswith(root + os.sep):
            continue
        exists = os.path.isfile(path) and not os.path.islink(path)
        check(exists, 'file ' + relative)
        if exists:
            with open(path, 'rb') as f:
                check(hashlib.sha256(f.read()).hexdigest() == expected, 'sha256 ' + relative)
    with open(os.path.join(root, 'design', 'warehouse_design.json'), 'rb') as f:
        design = json.loads(f.read().decode('utf-8'))
    tables = design['source_tables']
    check(len(tables) == 11, 'source_table_count=11')
    check(len(set(t['file'] for t in tables)) == 11, 'source_names_unique')
    check(sum(t['rows'] for t in tables) == 213378, 'expected_source_records=213378')
    check(sum(t['bytes'] for t in tables) == 18865233, 'expected_source_bytes=18865233')
    check(all(t['rows'] <= 50000 for t in tables), 'each_input_table_at_most_50000')
    check(all(all(c['ods_type'] == 'STRING' for c in t['columns']) for t in tables), 'ods_raw_columns_all_string')
    check(all(t['ods_appended_columns'][0]['name'] == 'source_record_number' for t in tables), 'ods_record_lineage_defined')
    check(design['timezone'] == 'Asia/Shanghai', 'project_timezone=Asia/Shanghai')
    check(design['execution']['etl_host'] == 'master', 'etl_host=master')
    check(design['project_replication'] == 2, 'planned_replication=2')
    with open(os.path.join(root, 'design', 'ods_ddl_preview.sql'), 'rb') as f:
        sql = f.read().decode('utf-8')
    check(len(re.findall(r'CREATE EXTERNAL TABLE', sql)) == 11, 'ddl_preview_external_tables=11')
    check(sql.count('PARTITIONED BY (`batch_id` STRING)') == 11, 'ods_partition_by_batch=11')
    check(len(design['dwd_tables']) == 5, 'dwd_fact_designs=5')
    for relative in design['local_directories']:
        path = os.path.join(root, relative)
        check(os.path.isdir(path) and not os.path.islink(path), 'directory ' + relative)
    for relative in ['input', 'metadata', 'stage', 'quality', 'export', 'logs', 'runs']:
        path = os.path.join(root, relative)
        check(os.path.isdir(path) and not os.listdir(path), 'no_processing_outputs ' + relative)
    print('DESIGN_VERSION=' + design['design_version'])
    print('BATCH_ID=' + design['batch_id'])
    print('HIVE_DATABASE_PLANNED=' + design['hive_database'])
    print('HDFS_ROOT_PLANNED=' + design['hdfs_root'])
    print('DDL_STATUS=PREVIEW_ONLY_NOT_EXECUTED_BY_VM2')
    print('OBSERVATIONS_STATUS=NOT_UPLOADED_BY_VM2')
    print('RUNTIME_STATUS=PENDING_CLUSTER_STARTUP_AND_ACCEPTANCE')
    print('VM2_DESIGN_CHECK=' + ('PASS' if not failures else 'FAIL'))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
