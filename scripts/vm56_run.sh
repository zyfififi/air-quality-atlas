#!/bin/bash
# Stage-scoped execution. Fresh run_id data only; never rebuild an accepted run.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
run_root=$(python -c "import json;print(json.load(open('$project_root/metadata/vm56_candidate.json'))['run_root'])")
case "$run_root" in "$project_root"/runs/vm56_*) ;; *) echo 'Invalid run directory'; exit 2;; esac
action=${1:-}
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'VM56 task already running'; exit 1; }
if [[ -f "$run_root/dwd_validation.json" ]]; then
  echo 'Run already validated; use vm56_verify_live.sh for a fresh read-only check'
  exit 2
fi
case "$action" in
  create) sql_file="$run_root/sql/create_tables.sql" ;;
  build)
    if [[ -f "$run_root/dwd_validation.json" ]]; then echo 'Run already validated; create another candidate to rebuild'; exit 2; fi
    sql_file="$run_root/sql/build_all.sql" ;;
  fetch) sql_file="$run_root/sql/fetch_all.sql" ;;
  *) echo 'Usage: bash vm56_run.sh create|build|fetch'; exit 2 ;;
esac
mkdir -p "$run_root/logs" "$run_root/quality"
output="$run_root/logs/${action}.out"
if [[ "$action" == fetch ]]; then output="$run_root/quality/hive_all_base64.tsv"; fi
echo "VM56_${action}_START $run_root"
if /opt/module/hive/bin/hive -S -f "$sql_file" >"$output" 2>"$run_root/logs/${action}.log"; then
  echo "VM56_${action}_SQL=PASS"
else
  rc=$?
  tail -40 "$run_root/logs/${action}.log"
  exit "$rc"
fi
if [[ "$action" == fetch ]]; then
  python "$project_root/scripts/vm56_verify.py" --fetch-file "$output" --accept
fi
