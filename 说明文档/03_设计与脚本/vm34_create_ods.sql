SET hive.execution.engine=mr;
SET hive.fetch.task.conversion=more;
SET hive.local.time.zone=Asia/Shanghai;
-- VM2 preview only. NOT executed. Run only after VM3/VM4 environment and input acceptance.
-- Input path must contain normalized CSV without BOM/header. All ODS columns are STRING.
CREATE DATABASE IF NOT EXISTS air_quality_course
LOCATION '/user/hadoop/air_quality_course/warehouse';

USE air_quality_course;

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_air_city_recent_hour` (
  `observation_time` STRING,
  `city_code` STRING,
  `aqi` STRING,
  `pm25` STRING,
  `pm10` STRING,
  `so2` STRING,
  `no2` STRING,
  `o3` STRING,
  `co` STRING,
  `pm25_24h` STRING,
  `pm10_24h` STRING,
  `o3_8h` STRING,
  `source_file_id` STRING,
  `source_column_number` STRING,
  `absent_source_types` STRING,
  `source_hour_has_short_row` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_air_city_recent_hour';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_air_station_recent_hour` (
  `observation_time` STRING,
  `city_code` STRING,
  `station_code` STRING,
  `aqi` STRING,
  `pm25` STRING,
  `pm10` STRING,
  `so2` STRING,
  `no2` STRING,
  `o3` STRING,
  `co` STRING,
  `pm25_24h` STRING,
  `pm10_24h` STRING,
  `o3_8h` STRING,
  `source_file_id` STRING,
  `source_column_number` STRING,
  `absent_source_types` STRING,
  `source_hour_has_short_row` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_air_station_recent_hour';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_air_city_history_snapshot` (
  `observation_time` STRING,
  `city_code` STRING,
  `aqi` STRING,
  `pm25` STRING,
  `pm10` STRING,
  `so2` STRING,
  `no2` STRING,
  `o3` STRING,
  `co` STRING,
  `pm25_24h` STRING,
  `pm10_24h` STRING,
  `so2_24h` STRING,
  `no2_24h` STRING,
  `o3_8h` STRING,
  `o3_8h_24h` STRING,
  `co_24h` STRING,
  `source_file_id` STRING,
  `source_column_number` STRING,
  `absent_source_types` STRING,
  `source_hour_has_short_row` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_air_city_history_snapshot';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_weather_city_recent_hour` (
  `observation_time` STRING,
  `city_code` STRING,
  `temperature_2m` STRING,
  `relative_humidity_2m` STRING,
  `wind_speed_10m` STRING,
  `wind_direction_10m` STRING,
  `precipitation` STRING,
  `grid_latitude` STRING,
  `grid_longitude` STRING,
  `source_file_id` STRING,
  `source_hour_index` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_weather_city_recent_hour';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_weather_city_history_snapshot` (
  `observation_time` STRING,
  `city_code` STRING,
  `temperature_2m` STRING,
  `relative_humidity_2m` STRING,
  `wind_speed_10m` STRING,
  `wind_direction_10m` STRING,
  `precipitation` STRING,
  `grid_latitude` STRING,
  `grid_longitude` STRING,
  `source_file_id` STRING,
  `source_hour_index` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_weather_city_history_snapshot';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_city_info` (
  `city_code` STRING,
  `city_name` STRING,
  `province_name` STRING,
  `weather_request_latitude` STRING,
  `weather_request_longitude` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_city_info';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_station_info` (
  `station_code` STRING,
  `station_name` STRING,
  `city_code` STRING,
  `city_name` STRING,
  `province_name` STRING,
  `longitude` STRING,
  `latitude` STRING,
  `metadata_source_file_id` STRING,
  `selection_core_nonempty_cells` STRING,
  `approx_city_distance_km` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_station_info';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_sample_calendar` (
  `sample_date` STRING,
  `recent_city_hour` STRING,
  `recent_station_hour` STRING,
  `history_snapshot` STRING,
  `history_hour` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_sample_calendar';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_source_files` (
  `source_file_id` STRING,
  `source_url` STRING,
  `retrieved_at` STRING,
  `sha256_original` STRING,
  `sha256_stored_at_acquisition` STRING,
  `original_bytes` STRING,
  `original_project_path` STRING,
  `original_retained` STRING,
  `github_blob_sha` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_source_files';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_source_issues` (
  `issue_id` STRING,
  `source_file_id` STRING,
  `issue_type` STRING,
  `source_line` STRING,
  `details` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_source_issues';

CREATE EXTERNAL TABLE IF NOT EXISTS `ods_field_dictionary` (
  `table_name` STRING,
  `field_name` STRING,
  `suggested_type` STRING,
  `unit` STRING,
  `meaning` STRING,
  `empty_meaning` STRING,
  `source_record_number` STRING
)
PARTITIONED BY (`batch_id` STRING)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES ("separatorChar" = ",", "quoteChar" = "\"", "escapeChar" = "\\")
STORED AS TEXTFILE
LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_field_dictionary';

ALTER TABLE air_quality_course.ods_air_city_recent_hour ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_air_city_recent_hour/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_air_station_recent_hour ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_air_station_recent_hour/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_air_city_history_snapshot ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_air_city_history_snapshot/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_weather_city_recent_hour ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_weather_city_recent_hour/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_weather_city_history_snapshot ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_weather_city_history_snapshot/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_city_info ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_city_info/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_station_info ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_station_info/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_sample_calendar ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_sample_calendar/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_source_files ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_source_files/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_source_issues ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_source_issues/batch_id=aq_core_v2_20261210_e1f0f808c0ad';

ALTER TABLE air_quality_course.ods_field_dictionary ADD IF NOT EXISTS PARTITION (batch_id='aq_core_v2_20261210_e1f0f808c0ad') LOCATION '/user/hadoop/air_quality_course/warehouse/ods/ods_field_dictionary/batch_id=aq_core_v2_20261210_e1f0f808c0ad';
