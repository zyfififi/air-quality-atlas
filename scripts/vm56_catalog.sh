#!/bin/bash
# Only Hive metadata and bounded samples; no table/partition writes.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'VM56 task already running'; exit 1; }
read -r batch run_id < <(python -c "import json;c=json.load(open('$project_root/metadata/vm56_current.json'));print(c['batch_id']+' '+c['run_id'])")
where_run="batch_id='$batch' AND run_id='$run_id'"
case "${1:-}" in
  schema)
    query="SHOW TABLES 'dim_*'; SHOW TABLES 'dwd_*'; SHOW TABLES 'dq_*'; SHOW TABLES 'meta_*'; DESCRIBE FORMATTED dwd_air_city_recent_hour; SHOW PARTITIONS dwd_air_city_recent_hour;"
    ;;
  samples)
    query="SELECT 'RAW_TYPED_STATUS'; SELECT observation_time_raw,city_code,pm25_raw,pm25,pm25_status,quality_flags,source_record_number FROM dwd_air_city_recent_hour WHERE $where_run LIMIT 3; SELECT 'NULL_REMAINS_NULL'; SELECT observation_time,station_code,aqi_raw,aqi,aqi_status,source_record_number FROM dwd_air_station_recent_hour WHERE $where_run AND aqi_status='MISSING' LIMIT 3; SELECT 'REVIEW_VALUES_KEPT'; SELECT observation_time,city_code,pm25,pm10,quality_flags,source_record_number FROM dwd_air_city_history_snapshot WHERE $where_run AND quality_flags LIKE '%REVIEW_INCONSISTENT_ORDER%' LIMIT 3;"
    ;;
  lineage)
    query="SELECT 'CITY_HOUR_WITH_ERA5'; SELECT observation_time,city_code,pm25,weather_temperature_2m,weather_wind_speed_10m,weather_match_status,source_record_number,weather_source_record_number FROM dwd_air_city_recent_hour_with_weather WHERE $where_run LIMIT 3; SELECT 'FINAL_CSV_TO_SOURCE_URL'; SELECT a.observation_time,a.city_code,a.source_record_number,a.source_file_id,a.source_column_number,a.input_file_sha256,a.rule_version,a.standard_period,s.source_url,s.sha256_original,s.original_retained FROM dwd_air_city_recent_hour a LEFT JOIN dim_source_file s ON a.source_file_id=s.source_file_id AND a.batch_id=s.batch_id AND a.run_id=s.run_id WHERE a.batch_id='$batch' AND a.run_id='$run_id' AND a.source_record_number=1;"
    ;;
  *) echo 'Usage: bash vm56_catalog.sh schema|samples|lineage'; exit 2 ;;
esac
log=$(mktemp "$project_root/logs/vm56_catalog_${1}_XXXXXXXX.log")
if ! /opt/module/hive/bin/hive -S -e "SET hive.execution.engine=mr; SET hive.fetch.task.conversion=more; SET hive.local.time.zone=Asia/Shanghai; SET hive.auto.convert.join=false; SET hive.exec.reducers.max=1; SET hive.vectorized.execution.enabled=false; USE air_quality_course; $query" 2>"$log"; then
  tail -30 "$log"
  exit 1
fi
echo "CATALOG_SECTION=$1 VM6_CATALOG_CHECK=PASS"
echo "HIVE_LOG=$log"
