#!/bin/bash
# Fresh SELECTs and independent all-cell recomputation; never overwrites tables.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'Another warehouse task is running'; exit 1; }
python "$project_root/scripts/check_vm_step7.py" --section evidence
run_root=$(python -c "import json;print(json.load(open('$project_root/metadata/vm7_current.json'))['run_root'])")
verify_dir=$(mktemp -d "$project_root/quality/vm7_live_XXXXXXXX")
echo 'Reading 10 DWS/ADS tables and independently recalculating all output values...'
if /opt/module/hive/bin/hive -S -f "$run_root/sql/fetch.sql" >"$verify_dir/fetch.tsv" 2>"$verify_dir/hive.log"; then
  python "$project_root/scripts/vm7_verify_v2.py" --metadata-file "$project_root/metadata/vm7_current.json" --fetch-file "$verify_dir/fetch.tsv" --output "$verify_dir/validation.json"
else rc=$?; tail -30 "$verify_dir/hive.log"; exit "$rc"; fi
echo "VM7_LIVE_RESULT=$verify_dir/validation.json"
echo 'VM7_LIVE_CHECK=PASS'
