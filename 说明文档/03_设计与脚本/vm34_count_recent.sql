SET hive.execution.engine=mr;
SET hive.exec.mode.local.auto=false;
SET hive.fetch.task.conversion=none;
SET hive.exec.reducers.max=1;
USE air_quality_course;
SELECT count(*) AS recent_city_rows,
sum(CASE WHEN aqi='' THEN 1 ELSE 0 END) AS empty_aqi,
sum(CASE WHEN aqi IS NULL THEN 1 ELSE 0 END) AS null_aqi,
min(cast(source_record_number AS int)) AS first_record,
max(cast(source_record_number AS int)) AS last_record
FROM ods_air_city_recent_hour
WHERE batch_id='aq_core_v2_20261210_e1f0f808c0ad';
