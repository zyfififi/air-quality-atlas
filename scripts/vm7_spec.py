#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Shared VM7 schema and documented metric definitions; Python 2/3."""
from __future__ import unicode_literals

VERSION = 'aq_analysis_v1'
CORE = ['aqi','pm25','pm10','so2','no2','o3','co']
ROLL = ['pm25_24h','pm10_24h','o3_8h']
EXTRA = ['so2_24h','no2_24h','co_24h','o3_8h_24h']
WEATHER = ['temperature_2m','relative_humidity_2m','wind_speed_10m','wind_direction_10m','precipitation']
SCOPES = [('city','recent_city_hour','air_city_recent_hour','weather_city_recent_hour',47895),
          ('station','recent_station_hour','air_station_recent_hour','weather_city_recent_hour',47616),
          ('history','history_23h_snapshot','air_city_history_snapshot','weather_city_history_snapshot',33232)]
DETAIL = {'city':'ads_city_hour','station':'ads_station_hour','history':'ads_history_23h_detail'}
SUMMARY = {'city':'dws_city_day_sample','station':'dws_station_day_sample','history':'dws_city_month_23h_sample'}

def metrics(kind):
    return CORE[1:]+ROLL+(EXTRA if kind=='history' else [])+WEATHER[:3]+['precipitation']

def detail_columns(kind):
    c=[('observation_time','TIMESTAMP'),('observation_date','DATE'),('observation_hour','INT'),
       ('year_month','STRING'),('calendar_year','INT'),('quarter_number','INT'),('season','STRING'),('weekday_iso','INT'),
       ('city_code','STRING'),('city_name','STRING'),('province_name','STRING'),('latitude','DECIMAL(20,8)'),('longitude','DECIMAL(20,8)')]
    if kind=='station': c += [('station_code','STRING'),('station_name','STRING')]
    c += [(k,'DECIMAL(20,8)') for k in CORE+ROLL+(EXTRA if kind=='history' else [])+WEATHER]
    c += [('aqi_sample_level','INT'),('core_valid_count','INT'),('quality_flags','STRING'),('standard_period','STRING'),
          ('statistical_scope','STRING'),('weather_match_status','STRING'),('source_record_number','BIGINT'),
          ('source_file_id','STRING'),('source_column_number','STRING'),('weather_source_record_number','BIGINT'),
          ('weather_source_file_id','STRING'),('source_run_id','STRING'),('rule_version','STRING'),('analysis_version','STRING')]
    return c

def summary_columns(kind):
    c=[('city_code','STRING')]
    if kind=='station':c += [('station_code','STRING')]
    c += [('sample_period','STRING'),('standard_period','STRING'),('statistical_scope','STRING'),
          ('planned_samples','BIGINT'),('observed_samples','BIGINT'),('missing_samples','BIGINT'),('coverage_ratio','DOUBLE'),
          ('aqi_valid_samples','BIGINT'),('aqi_peak','DOUBLE')]
    c += [('aqi_level_'+str(i)+'_samples','BIGINT') for i in range(1,7)]
    c += [('polluted_samples','BIGINT'),('heavy_pollution_samples','BIGINT'),('quality_flagged_samples','BIGINT')]
    for k in metrics(kind):
        c += [(k+'_valid_samples','BIGINT'),(k+'_mean','DOUBLE'),(k+'_min','DOUBLE'),(k+'_max','DOUBLE')]
    c += [('precipitation_observed_sum','DOUBLE'),('wind_direction_samples','BIGINT'),('wind_mean_sin','DOUBLE'),
          ('wind_mean_cos','DOUBLE'),('wind_resultant_length','DOUBLE'),('wind_direction_mean','DOUBLE'),
          ('source_run_id','STRING'),('analysis_version','STRING')]
    return c

DIST_COLS=[('statistical_scope','STRING'),('city_code','STRING'),('station_code','STRING'),('year_month','STRING'),
           ('standard_period','STRING'),('aqi_sample_level','INT'),('sample_count','BIGINT'),('valid_denominator','BIGINT'),
           ('sample_share','DOUBLE'),('source_run_id','STRING'),('analysis_version','STRING')]
EPISODE_COLS=[('statistical_scope','STRING'),('city_code','STRING'),('station_code','STRING'),('aqi_threshold','INT'),
              ('episode_start','TIMESTAMP'),('episode_end','TIMESTAMP'),('observed_hours','BIGINT'),('aqi_peak','DOUBLE'),
              ('left_censored','INT'),('right_censored','INT'),('start_source_record_number','BIGINT'),
              ('end_source_record_number','BIGINT'),('source_run_id','STRING'),('analysis_version','STRING')]
QUALITY_COLS=[('source_table','STRING'),('statistical_scope','STRING'),('planned_samples','BIGINT'),('observed_samples','BIGINT'),
              ('missing_samples','BIGINT'),('duplicate_keys','BIGINT'),('core_missing_cells','BIGINT'),('review_samples','BIGINT'),
              ('invalid_samples','BIGINT'),('quality_flagged_samples','BIGINT'),('source_run_id','STRING'),('analysis_version','STRING')]

def unit(name):
    if name in ['co','co_24h'] or name.startswith(('co_mean','co_min','co_max','co_24h_mean','co_24h_min','co_24h_max')):return 'mg/m3'
    if name.startswith(('pm25','pm10','so2','no2','o3')) and not name.endswith('samples'):return 'ug/m3'
    if name.startswith('temperature_2m') and not name.endswith('samples'):return 'degC'
    if name.startswith('relative_humidity_2m') and not name.endswith('samples'):return '%'
    if name.startswith('wind_speed_10m') and not name.endswith('samples'):return 'm/s'
    if name.startswith('precipitation') and not name.endswith('samples'):return 'mm'
    if name in ['latitude','longitude','wind_direction_10m','wind_direction_mean']:return 'degree'
    return ''

def meaning(k):
    explicit={'aqi_sample_level':'Published AQI sample interval 1..6; NULL if AQI absent; not recalculated daily AQI',
      'sample_period':'Calendar date for recent summaries; YYYY-MM for fixed-23h history snapshots',
      'planned_samples':'Planned calendar keys; history uses alternate-day 23h dates, recent uses 24 hours/day',
      'observed_samples':'Existing air observation rows; missing measurement cells do not remove a row',
      'missing_samples':'Planned keys minus observed rows; no invented observations',
      'quality_flags':'VM56 measurement missing/review markers retained; issue details are not default Jupyter input',
      'precipitation_observed_sum':'Sum of observed hourly precipitation only, not a complete official daily total',
      'wind_direction_mean':'Circular direction of non-calm wind; NULL if resultant length <1e-8',
      'source_run_id':'Immutable accepted VM56 run; this table partition run_id identifies VM7',
      'statistical_scope':'recent_city_hour / recent_station_hour / history_23h_snapshot; do not combine scopes',
      'core_valid_count':'Count of non-NULL AQI and six pollutant analysis values; review values retained',
      'season':'Meteorological season DJF/MAM/JJA/SON from observation month',
      'weekday_iso':'Monday=1 through Sunday=7',
      'left_censored':'1 if preceding observed hour/AQI is unavailable or a time gap exists; not proof of episode onset',
      'right_censored':'1 if following observed hour/AQI is unavailable or a time gap exists; not proof of episode end',
      'aqi_threshold':'100 for polluted observed-hour runs; 200 for heavy polluted observed-hour runs',
      'sample_share':'sample_count / valid_denominator within same scope/entity/month/standard period',
      'standard_period':'Date-based standard period metadata; no proof that source AQI was recomputed',
      'latitude':'City approximate ERA5 request coordinate; station table uses station dictionary coordinate',
      'longitude':'City approximate ERA5 request coordinate; station table uses station dictionary coordinate'}
    if k in explicit:return explicit[k]
    if k.endswith('_valid_samples'):return 'Non-NULL contributing measurement count for '+k[:-14]
    for suffix,desc in [('_mean','Arithmetic mean of available analysis values; no interpolation'),('_min','Minimum available analysis value'),('_max','Maximum available analysis value')]:
        if k.endswith(suffix):return desc+' for '+k[:-len(suffix)]
    if k in ROLL+EXTRA:return 'Unchanged source rolling-window measurement '+k+'; not a project calendar-day mean'
    return k.replace('_',' ')+'; see VM7 implementation contract and source field dictionary'
