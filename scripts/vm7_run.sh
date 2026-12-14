#!/bin/bash
# Run once for a fresh VM7 candidate; accepted partitions are immutable.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'Another warehouse task is running'; exit 1; }
run_root=$(python -c "import json;print(json.load(open('$project_root/metadata/vm7_candidate.json'))['run_root'])")
case "$run_root" in "$project_root"/runs/vm7_*) ;; *) exit 2;; esac
if [[ -f "$run_root/validation.json" ]]; then echo 'Candidate already validated'; exit 2; fi
for stage in create build fetch; do
  echo "VM7_${stage}_START $(date -Is)"
  if /opt/module/hive/bin/hive -S -f "$run_root/sql/$stage.sql" >"$run_root/logs/$stage.out" 2>"$run_root/logs/$stage.log"; then
    echo "VM7_${stage}_SQL=PASS $(date -Is)"
  else
    rc=$?; tail -35 "$run_root/logs/$stage.log"; echo "VM7_FAILED=$stage EXIT=$rc"; exit "$rc"
  fi
done
python "$project_root/scripts/vm7_verify.py" --fetch-file "$run_root/logs/fetch.out" --output "$run_root/validation.json" --accept
echo "VM7_CORE_DONE $(date -Is)"
