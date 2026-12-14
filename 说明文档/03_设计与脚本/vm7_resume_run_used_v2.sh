#!/bin/bash
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'Another warehouse task is running'; exit 1; }
run_root=$(python -c "import json;print(json.load(open('$project_root/metadata/vm7_candidate.json'))['run_root'])")
if [[ -f "$run_root/validation.json" ]]; then echo 'Already validated'; exit 2; fi
python "$project_root/scripts/vm7_resume.py"
echo "VM7_RESUME_START $(date -Is)"
if /opt/module/hive/bin/hive -S -f "$run_root/sql/build_remaining_v2.sql" >"$run_root/logs/build_v2.out" 2>"$run_root/logs/build_v2.log"; then
  echo "VM7_build_SQL=PASS $(date -Is)"
else rc=$?; tail -35 "$run_root/logs/build_v2.log"; exit "$rc"; fi
if /opt/module/hive/bin/hive -S -f "$run_root/sql/fetch.sql" >"$run_root/logs/fetch.out" 2>"$run_root/logs/fetch.log"; then
  echo "VM7_fetch_SQL=PASS $(date -Is)"
else rc=$?; tail -35 "$run_root/logs/fetch.log"; exit "$rc"; fi
python "$project_root/scripts/vm7_verify_v2.py" --fetch-file "$run_root/logs/fetch.out" --output "$run_root/validation.json" --accept
echo "VM7_CORE_DONE $(date -Is)"
