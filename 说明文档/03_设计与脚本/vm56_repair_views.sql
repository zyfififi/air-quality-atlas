SET hive.local.time.zone=Asia/Shanghai;
SET hive.auto.convert.join=false;
USE air_quality_course;

DROP VIEW IF EXISTS dwd_air_city_recent_hour_with_weather;
CREATE VIEW dwd_air_city_recent_hour_with_weather AS
SELECT a.*,
       w.source_record_number AS weather_source_record_number,
       w.source_file_id AS weather_source_file_id,
       w.input_file_sha256 AS weather_input_file_sha256,
       w.temperature_2m AS weather_temperature_2m,
       w.temperature_2m_status AS weather_temperature_2m_status,
       w.relative_humidity_2m AS weather_relative_humidity_2m,
       w.relative_humidity_2m_status AS weather_relative_humidity_2m_status,
       w.wind_speed_10m AS weather_wind_speed_10m,
       w.wind_speed_10m_status AS weather_wind_speed_10m_status,
       w.wind_direction_10m AS weather_wind_direction_10m,
       w.wind_direction_10m_status AS weather_wind_direction_10m_status,
       w.precipitation AS weather_precipitation,
       w.precipitation_status AS weather_precipitation_status,
       CASE WHEN w.source_record_number IS NULL THEN 'UNMATCHED' ELSE 'MATCHED_CITY_ERA5_GRID' END AS weather_match_status
FROM dwd_air_city_recent_hour a
LEFT JOIN dwd_weather_city_recent_hour w
  ON a.city_code=w.city_code
 AND a.observation_time=w.observation_time
 AND a.batch_id=w.batch_id
 AND a.run_id=w.run_id;

DROP VIEW IF EXISTS dwd_air_station_recent_hour_with_weather;
CREATE VIEW dwd_air_station_recent_hour_with_weather AS
SELECT a.*,
       w.source_record_number AS weather_source_record_number,
       w.source_file_id AS weather_source_file_id,
       w.input_file_sha256 AS weather_input_file_sha256,
       w.temperature_2m AS weather_temperature_2m,
       w.temperature_2m_status AS weather_temperature_2m_status,
       w.relative_humidity_2m AS weather_relative_humidity_2m,
       w.relative_humidity_2m_status AS weather_relative_humidity_2m_status,
       w.wind_speed_10m AS weather_wind_speed_10m,
       w.wind_speed_10m_status AS weather_wind_speed_10m_status,
       w.wind_direction_10m AS weather_wind_direction_10m,
       w.wind_direction_10m_status AS weather_wind_direction_10m_status,
       w.precipitation AS weather_precipitation,
       w.precipitation_status AS weather_precipitation_status,
       CASE WHEN w.source_record_number IS NULL THEN 'UNMATCHED' ELSE 'MATCHED_CITY_ERA5_GRID' END AS weather_match_status
FROM dwd_air_station_recent_hour a
LEFT JOIN dwd_weather_city_recent_hour w
  ON a.city_code=w.city_code
 AND a.observation_time=w.observation_time
 AND a.batch_id=w.batch_id
 AND a.run_id=w.run_id;

DROP VIEW IF EXISTS dwd_air_city_history_snapshot_with_weather;
CREATE VIEW dwd_air_city_history_snapshot_with_weather AS
SELECT a.*,
       w.source_record_number AS weather_source_record_number,
       w.source_file_id AS weather_source_file_id,
       w.input_file_sha256 AS weather_input_file_sha256,
       w.temperature_2m AS weather_temperature_2m,
       w.temperature_2m_status AS weather_temperature_2m_status,
       w.relative_humidity_2m AS weather_relative_humidity_2m,
       w.relative_humidity_2m_status AS weather_relative_humidity_2m_status,
       w.wind_speed_10m AS weather_wind_speed_10m,
       w.wind_speed_10m_status AS weather_wind_speed_10m_status,
       w.wind_direction_10m AS weather_wind_direction_10m,
       w.wind_direction_10m_status AS weather_wind_direction_10m_status,
       w.precipitation AS weather_precipitation,
       w.precipitation_status AS weather_precipitation_status,
       CASE WHEN w.source_record_number IS NULL THEN 'UNMATCHED' ELSE 'MATCHED_CITY_ERA5_GRID' END AS weather_match_status
FROM dwd_air_city_history_snapshot a
LEFT JOIN dwd_weather_city_history_snapshot w
  ON a.city_code=w.city_code
 AND a.observation_time=w.observation_time
 AND a.batch_id=w.batch_id
 AND a.run_id=w.run_id;
