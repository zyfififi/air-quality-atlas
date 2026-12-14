#!/bin/bash
# Fresh Hive SELECTs; preserve accepted DWD, schemas, partitions and evidence.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
set -u
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'VM56 task already running'; exit 1; }
python "$project_root/scripts/check_vm_step56.py" --section evidence
run_root=$(python -c "import json;print(json.load(open('$project_root/metadata/vm56_current.json'))['run_root'])")
verify_dir=$(mktemp -d "$project_root/quality/vm56_live_XXXXXXXX")
echo 'Reading 5 ORC facts, 13 auxiliary tables and 3 weather views; please wait...'
if ! /opt/module/hive/bin/hive -S -f "$run_root/sql/fetch_all.sql" >"$verify_dir/hive_all_base64.tsv" 2>"$verify_dir/hive.log"; then
  tail -30 "$verify_dir/hive.log"
  exit 1
fi
python "$project_root/scripts/vm56_verify_live_v2.py" --metadata-file "$project_root/metadata/vm56_current.json" --fetch-file "$verify_dir/hive_all_base64.tsv" --output "$verify_dir/validation.json"
echo "LIVE_VERIFICATION=$verify_dir/validation.json"
echo 'VM56_LIVE_CHECK=PASS'
