#!/bin/bash
# VM9 job 05: publish check, compares the rebuilt Hive output with the MySQL copy
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
source /etc/profile >/dev/null 2>&1
BATCH=${1:-aq_core_v2_20261210_e1f0f808c0ad}
TAG=${2:-05}
EXECID=${3:-unknown}
EXECID=$(echo "$EXECID" | tr -c 'A-Za-z0-9_.-' '_' | cut -c1-40)
PROJ=/home/hadoop/air_quality_course
LOGDIR=$PROJ/runs/vm9_jobs
STAGE=$LOGDIR/stage/ads_city_latest_t
DB=air_quality_app_jobtest
TBL=ads_city_latest_t
mkdir -p "$LOGDIR"
log(){ echo "[$(date '+%F %T')] [$TAG] $*" | tee -a "$LOGDIR/pipeline.log"; }

stage_rows=$(awk 'END{print NR}' "$STAGE"/* 2>/dev/null)
stage_aqi=$(awk -F'\t' '{s+=$3} END{printf "%.8f", s}' "$STAGE"/* 2>/dev/null)
db_rows=$(MYSQL_PWD="${AQ_DB_PASS:-}" mysql -u "${AQ_DB_USER:-aq_sync}" -h127.0.0.1 -N -B -e "select count(*) from $DB.$TBL;" 2>/dev/null) || exit 1
db_aqi=$(MYSQL_PWD="${AQ_DB_PASS:-}" mysql -u "${AQ_DB_USER:-aq_sync}" -h127.0.0.1 -N -B -e "select ifnull(sum(aqi),0) from $DB.$TBL;" 2>/dev/null) || exit 1
log "stage_rows=$stage_rows db_rows=$db_rows stage_aqi=$stage_aqi db_aqi=$db_aqi"

rec="$LOGDIR/run_record_${EXECID}.json"
cat > "$rec" <<JSON
{
 "flow": "aq_pipeline",
 "execution_id": "$EXECID",
 "batch_id": "$BATCH",
 "rebuilt_table": "air_quality_course_jobtest.ads_city_latest_t",
 "synced_table": "$DB.$TBL",
 "stage_rows": $stage_rows,
 "mysql_rows": $db_rows,
 "stage_aqi_sum": $stage_aqi,
 "mysql_aqi_sum": $db_aqi,
 "finished_at": "$(date '+%Y-%m-%dT%H:%M:%S%z')"
}
JSON
log "run record written $rec"

if [ "$stage_rows" != "$db_rows" ]; then log "FAIL row count mismatch"; exit 1; fi
awk -v a="$stage_aqi" -v b="$db_aqi" 'BEGIN{d=a-b; if (d<0) d=-d; exit (d>0.000001)}'
if [ $? -ne 0 ]; then log "FAIL aqi sum mismatch"; exit 1; fi
log "publish check PASS"
