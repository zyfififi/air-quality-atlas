#!/bin/bash
# Only metadata and bounded samples, no DDL or data changes.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
export TZ=Asia/Shanghai
export HADOOP_HEAPSIZE=256 HADOOP_HEAPSIZE_MAX=256
export HADOOP_CLIENT_OPTS='-Xmx256m -Duser.timezone=Asia/Shanghai'
project_root=/home/hadoop/air_quality_course
/opt/module/hive/bin/hive -S -e "SET hive.execution.engine=mr; SET hive.fetch.task.conversion=more; USE air_quality_course; SHOW TABLES; DESCRIBE ods_air_city_recent_hour; SHOW PARTITIONS ods_air_city_recent_hour; SELECT observation_time,city_code,aqi,pm25,source_file_id,source_record_number FROM ods_air_city_recent_hour WHERE batch_id='aq_core_v2_20261210_e1f0f808c0ad' LIMIT 3;" 2>"$project_root/logs/vm34_catalog_last.log"
echo 'VM4_CATALOG_CHECK=PASS'
