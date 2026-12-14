SET hive.exec.mode.local.auto=true;
SET mapreduce.framework.name=local;
SET hive.exec.parallel=false;
CREATE DATABASE IF NOT EXISTS air_quality_monthly_20261211;
USE air_quality_monthly_20261211;

CREATE EXTERNAL TABLE IF NOT EXISTS ods_official_pm25_monthly (
  obs_month string, city_count string, pm25 string, standard_period string,
  published_on string, source_url string, pdf_url string, pdf_page string, pdf_sha256 string
) ROW FORMAT DELIMITED FIELDS TERMINATED BY '\t' STORED AS TEXTFILE
LOCATION '${hivevar:ods_path}';

CREATE TABLE IF NOT EXISTS dwd_official_pm25_monthly (
  obs_month string, city_count int, pm25_ug_m3 decimal(6,1), standard_period string,
  published_on date, source_url string, pdf_url string, pdf_page int, pdf_sha256 string
) STORED AS ORC;

INSERT OVERWRITE TABLE dwd_official_pm25_monthly
SELECT obs_month, CAST(city_count AS int), CAST(pm25 AS decimal(6,1)), standard_period,
       CAST(published_on AS date), source_url, pdf_url, CAST(pdf_page AS int), pdf_sha256
FROM ods_official_pm25_monthly;

CREATE TABLE IF NOT EXISTS dws_official_pm25_monthly (
  obs_month string, city_count int, pm25_ug_m3 decimal(6,1), standard_period string,
  prior_year_pm25_ug_m3 decimal(6,1), yoy_ug_m3 decimal(7,1), yoy_pct decimal(9,3),
  yoy_status string, source_url string
) STORED AS ORC;

INSERT OVERWRITE TABLE dws_official_pm25_monthly
SELECT a.obs_month, a.city_count, a.pm25_ug_m3, a.standard_period, b.pm25_ug_m3,
       CASE WHEN a.standard_period=b.standard_period AND a.city_count=b.city_count
            THEN a.pm25_ug_m3-b.pm25_ug_m3 END,
       CASE WHEN a.standard_period=b.standard_period AND a.city_count=b.city_count AND b.pm25_ug_m3>0
            THEN CAST(100.0*(a.pm25_ug_m3-b.pm25_ug_m3)/b.pm25_ug_m3 AS decimal(9,3)) END,
       CASE WHEN b.obs_month IS NULL THEN 'no_prior_year'
            WHEN a.standard_period<>b.standard_period THEN 'different_reporting_standard'
            WHEN a.city_count<>b.city_count THEN 'different_city_count'
            ELSE 'comparable_report_fields' END,
       a.source_url
FROM dwd_official_pm25_monthly a LEFT OUTER JOIN dwd_official_pm25_monthly b
ON b.obs_month=concat(cast(cast(substr(a.obs_month,1,4) as int)-1 as string),substr(a.obs_month,5,3));

INSERT OVERWRITE LOCAL DIRECTORY '${hivevar:export_path}' ROW FORMAT DELIMITED FIELDS TERMINATED BY '\t'
SELECT * FROM dws_official_pm25_monthly;
