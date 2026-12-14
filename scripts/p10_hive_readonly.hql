-- P10 固定样例现场复核。仅 SELECT，不启动或重建任何服务或作业。
-- 请在已授权且可用的 Hive 会话中执行；以第 24 号说明的结果为对照。

SELECT city_code, observation_time, aqi, source_record_number, source_file_id, source_column_number
FROM air_quality_course.ads_city_latest
WHERE batch_id = 'aq_core_v2_20261210_e1f0f808c0ad'
  AND run_id = 'vm7_20261210T165823Z_f59a1b' AND city_code = '110000';

SELECT city_code, aqi_threshold, episode_start, episode_end, observed_hours, aqi_peak,
       start_source_record_number, end_source_record_number
FROM air_quality_course.dws_pollution_episode
WHERE batch_id = 'aq_core_v2_20261210_e1f0f808c0ad'
  AND run_id = 'vm7_20261210T165823Z_f59a1b' AND statistical_scope = 'recent_city_hour'
  AND city_code = '140100' AND aqi_threshold = 200 AND start_source_record_number = 22758;

SELECT city_code, observation_time, aqi, pm25, source_record_number, source_file_id, source_column_number
FROM air_quality_course.ads_city_hour
WHERE batch_id = 'aq_core_v2_20261210_e1f0f808c0ad'
  AND run_id = 'vm7_20261210T165823Z_f59a1b' AND source_record_number IN (1, 47865, 22758, 22944);

SELECT city_code, observation_time, aqi, pm25, source_record_number, source_file_id, source_column_number
FROM air_quality_course.dwd_air_city_recent_hour
WHERE batch_id = 'aq_core_v2_20261210_e1f0f808c0ad'
  AND run_id = 'vm56_20261210T142046Z_2be666' AND source_record_number IN (1, 47865, 22758, 22944);

SELECT city_code, observation_time, aqi, pm25, source_record_number, source_file_id, source_column_number
FROM air_quality_course.ods_air_city_recent_hour
WHERE batch_id = 'aq_core_v2_20261210_e1f0f808c0ad' AND source_record_number IN ('1', '47865', '22758', '22944');

SELECT obs_month, city_count, pm25_ug_m3, standard_period, prior_year_pm25_ug_m3, yoy_ug_m3, yoy_status, source_url
FROM air_quality_monthly_20261211.dws_official_pm25_monthly WHERE obs_month IN ('2023-10', '2026-02');

SELECT obs_month, city_count, pm25_ug_m3, standard_period, pdf_url, pdf_page, pdf_sha256
FROM air_quality_monthly_20261211.dwd_official_pm25_monthly WHERE obs_month IN ('2023-10', '2026-02');

SELECT obs_month, city_count, pm25, standard_period, pdf_url, pdf_page, pdf_sha256
FROM air_quality_monthly_20261211.ods_official_pm25_monthly WHERE obs_month IN ('2023-10', '2026-02');
