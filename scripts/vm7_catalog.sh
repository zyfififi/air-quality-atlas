#!/bin/bash
# Queries only. Local logs are isolated from immutable accepted evidence.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
exec 9>"$project_root/quality/vm56_execution.lock"
flock -n 9 || { echo 'Another warehouse task is running'; exit 1; }
python "$project_root/scripts/check_vm_step7.py" --section contract
read -r batch run_id source_run < <(python -c "import json;c=json.load(open('$project_root/metadata/vm7_current.json'));print(c['batch_id']+' '+c['run_id']+' '+c['source_run_id'])")
where_run="batch_id='$batch' AND run_id='$run_id'"
case "${1:-}" in
  schema)
    query="SHOW TABLES 'ads_*'; SHOW TABLES 'dws_*'; DESCRIBE ads_city_hour; SHOW PARTITIONS dws_city_month_23h_sample;"
    ;;
  metrics)
    query="SELECT 'HISTORY_MONTH_IS_23H_SNAPSHOT'; SELECT city_code,sample_period,planned_samples,observed_samples,missing_samples,pm25_valid_samples,pm25_mean,standard_period,statistical_scope FROM dws_city_month_23h_sample WHERE $where_run AND city_code='110000' AND sample_period IN ('2021-01','2026-03','2026-12'); SELECT 'STATION_DAY_IS_SUPPLEMENT'; SELECT station_code,sample_period,observed_samples,pm25_valid_samples,pm25_mean,aqi_valid_samples FROM dws_station_day_sample WHERE $where_run LIMIT 3; SELECT 'AQI_SAMPLE_DENOMINATOR'; SELECT statistical_scope,city_code,station_code,year_month,aqi_sample_level,sample_count,valid_denominator,sample_share FROM ads_aqi_sample_distribution WHERE $where_run AND city_code='110000' AND station_code='' LIMIT 6; SELECT 'POLLUTION_EPISODE'; SELECT city_code,station_code,aqi_threshold,episode_start,episode_end,observed_hours,aqi_peak,left_censored,right_censored FROM dws_pollution_episode WHERE $where_run LIMIT 3;"
    ;;
  lineage)
    query="SELECT 'ADS_TO_DWD_TO_SOURCE'; SELECT a.observation_time,a.city_code,a.pm25,a.wind_speed_10m,a.source_record_number,a.source_file_id,a.weather_source_record_number,a.source_run_id,d.input_file_sha256,s.source_url,s.sha256_original FROM ads_city_hour a LEFT JOIN dwd_air_city_recent_hour d ON a.source_record_number=d.source_record_number AND a.batch_id=d.batch_id AND a.source_run_id=d.run_id LEFT JOIN dim_source_file s ON a.source_file_id=s.source_file_id AND a.batch_id=s.batch_id AND a.source_run_id=s.run_id WHERE a.batch_id='$batch' AND a.run_id='$run_id' AND a.source_record_number=1; SELECT 'QUALITY_SUMMARY_ONLY'; SELECT source_table,planned_samples,observed_samples,missing_samples,core_missing_cells,review_samples FROM ads_quality_summary WHERE $where_run;"
    ;;
  *) echo 'Usage: bash vm7_catalog.sh schema|metrics|lineage'; exit 2;;
esac
if [[ "${1:-}" == metrics ]]; then
  query="$query SELECT 'HEAVY_POLLUTION_EPISODE_AQI_GT_200'; SELECT city_code,station_code,aqi_threshold,episode_start,episode_end,observed_hours,aqi_peak,left_censored,right_censored FROM dws_pollution_episode WHERE $where_run AND aqi_threshold=200 LIMIT 3;"
fi
log=$(mktemp "$project_root/logs/vm7_catalog_${1}_XXXXXXXX.log")
if /opt/module/hive/bin/hive -S -e "SET hive.execution.engine=mr; SET hive.fetch.task.conversion=more; SET hive.local.time.zone=Asia/Shanghai; SET hive.auto.convert.join=false; SET hive.vectorized.execution.enabled=false; SET mapreduce.job.reduces=1; USE air_quality_course; $query" 2>"$log"; then
  echo "CATALOG_SECTION=$1 VM7_CATALOG_CHECK=PASS"
  echo "HIVE_LOG=$log"
else rc=$?; tail -30 "$log"; exit "$rc"; fi
