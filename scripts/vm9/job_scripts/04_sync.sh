#!/bin/bash
# VM9 job 04: sync the rebuilt table into an isolated MySQL schema through DataX
set -o pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
source /etc/profile >/dev/null 2>&1
: "${AQ_DB_PASS?Set AQ_DB_PASS in the executor environment for DataX}"
export AQ_DB_PASS
export AQ_DB_USER="${AQ_DB_USER:-aq_sync}"
umask 077
TAG=${2:-04}
PROJ=/home/hadoop/air_quality_course
LOGDIR=$PROJ/runs/vm9_jobs
STAGE=$LOGDIR/stage/ads_city_latest_t
DB=air_quality_app_jobtest
TBL=ads_city_latest_t
mkdir -p "$LOGDIR"
log(){ echo "[$(date '+%F %T')] [$TAG] $*" | tee -a "$LOGDIR/pipeline.log"; }
job_config=$(mktemp "$LOGDIR/datax_${TAG}.XXXXXX") || exit 1
trap 'rm -f -- "$job_config"' EXIT
job_login=$(python -c 'import json, os; print(json.dumps({k: os.environ[v] for k, v in (("username", "AQ_DB_USER"), ("password", "AQ_DB_PASS"))})[1:-1])') || exit 1

# Hadoop LocalFileSystem leaves .crc sidecars and a trailing LF; both break DataX record counting
find "$STAGE" -name ".*" -type f -delete
for f in "$STAGE"/*; do
  sz=$(stat -c %s "$f")
  last=$(tail -c 1 "$f" | od -An -c | tr -d ' ')
  if [ "$last" = "\n" ]; then truncate -s $((sz-1)) "$f"; fi
done

MYSQL_PWD="${AQ_MYSQL_ADMIN_PASS:-}" mysql -u "${AQ_MYSQL_ADMIN_USER:-root}" -e "
create database if not exists $DB default character set utf8mb4;
create table if not exists $DB.$TBL (
  city_code varchar(16) not null,
  observation_time datetime not null,
  aqi decimal(20,8),
  pm25 decimal(20,8),
  pm10 decimal(20,8),
  source_record_number bigint,
  batch_id varchar(64),
  run_id varchar(64),
  primary key (city_code, observation_time)
) engine=InnoDB default charset=utf8mb4;
truncate table $DB.$TBL;" 2>>"$LOGDIR/mysql_$TAG.err"
if [ $? -ne 0 ]; then log "FAIL mysql ddl"; exit 1; fi

cat > "$job_config" <<JSON
{
 "job": {
  "setting": {"speed": {"channel": 1}, "errorLimit": {"record": 0, "percentage": 0.0}},
  "content": [{
   "reader": {
    "name": "txtfilereader",
    "parameter": {
      "path": ["$STAGE"],
      "encoding": "UTF-8",
      "fieldDelimiter": "\t",
      "skipHeader": false,
      "nullFormat": "\\\\N",
      "column": [
        {"index":0,"type":"string"},{"index":1,"type":"string"},{"index":2,"type":"string"},
        {"index":3,"type":"string"},{"index":4,"type":"string"},{"index":5,"type":"string"},
        {"index":6,"type":"string"},{"index":7,"type":"string"}
      ]
    }
   },
   "writer": {
    "name": "mysqlwriter",
    "parameter": {
      $job_login,
      "writeMode": "replace",
      "batchSize": 512,
      "column": ["\`city_code\`","\`observation_time\`","\`aqi\`","\`pm25\`","\`pm10\`","\`source_record_number\`","\`batch_id\`","\`run_id\`"],
      "preSql": ["truncate table $TBL"],
      "connection": [{"jdbcUrl": "jdbc:mysql://127.0.0.1:3306/$DB?useUnicode=true&characterEncoding=utf8&useSSL=false", "table": ["$TBL"]}]
    }
   }
  }]
 }
}
JSON

python /opt/module/datax/bin/datax.py "$job_config" --jvm='-Xms128m -Xmx320m' >>"$LOGDIR/datax_$TAG.log" 2>&1
rc=$?
cnt=$(MYSQL_PWD="$AQ_DB_PASS" mysql -u "$AQ_DB_USER" -h127.0.0.1 -N -B -e "select count(*) from $DB.$TBL;" 2>/dev/null)
log "datax_rc=$rc mysql_rows=$cnt"
if [ $rc -ne 0 ]; then log "FAIL datax rc=$rc"; tail -5 "$LOGDIR/datax_$TAG.log" | tee -a "$LOGDIR/pipeline.log"; exit 1; fi
if [ "$cnt" != "31" ]; then log "FAIL mysql rows expected 31 got '$cnt'"; exit 1; fi
log "sync PASS"
