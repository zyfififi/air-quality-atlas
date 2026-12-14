#!/bin/bash
# Fresh read-only Hive query; writes only local verification outputs/logs.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
set -u
export TZ=Asia/Shanghai
export HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
batch=aq_core_v2_20261210_e1f0f808c0ad
exec 9>"$project_root/quality/vm34_verify.lock"
flock -n 9 || { echo 'Another verification is running'; exit 1; }
verify_dir=$(mktemp -d "$project_root/quality/$batch/verify_XXXXXXXX")
echo 'Reading all 11 Hive tables; please wait...'
if ! /opt/module/hive/bin/hive -S -f "$project_root/sql/vm34_fetch_ods.sql" >"$verify_dir/ods_fetch_base64.tsv" 2>"$verify_dir/hive.log"; then
  tail -30 "$verify_dir/hive.log"
  exit 1
fi
python "$project_root/scripts/verify_ods_fetch.py" --fetch-file "$verify_dir/ods_fetch_base64.tsv"
echo "VERIFY_LOG=$verify_dir/hive.log"
