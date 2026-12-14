#!/usr/bin/env bash
source /etc/profile
set -euo pipefail
cd "$(dirname "$0")"
execid=${1:?Azkaban execution ID required}
[[ "$execid" =~ ^[0-9]+$ ]] || exit 2
out=/home/hadoop/air_quality_course/runs/official_monthly_20261211/exec_$execid
mkdir -p "$(dirname "$out")"
mkdir "$out"
ods=/user/hadoop/aq_official_monthly_20261211/ods
awk -F '\t' 'NR==1 {next} {print}' official_pm25_monthly.tsv > "$out/input.tsv"
awk -F '\t' 'NF != 9 || $2 != 339 || $3 !~ /^[0-9]+([.][0-9]+)?$/ || $3 <= 0 ||
    $1 != sprintf("%04d-%02d",2021+int((NR-1)/12),1+(NR-1)%12) {exit 1}
    END {if (NR != 70) exit 1}' "$out/input.tsv"
sha256sum official_pm25_monthly.tsv
hdfs dfs -mkdir -p "$ods"
hdfs dfs -put -f "$out/input.tsv" "$ods/monthly.tsv"
export HADOOP_HEAPSIZE_MAX=256
hive -S --hivevar ods_path="$ods" --hivevar export_path="$out/export" -f monthly.hql
find "$out/export" -maxdepth 1 -type f -name '[0-9]*' -exec cat {} + | LC_ALL=C sort > "$out/dws_official_pm25_monthly.tsv"
[[ $(wc -l < "$out/dws_official_pm25_monthly.tsv") -eq 70 ]]
cut -f1 "$out/input.tsv" | diff - <(cut -f1 "$out/dws_official_pm25_monthly.tsv")
sha256sum "$out/dws_official_pm25_monthly.tsv"
echo "OFFICIAL_MONTHLY_HIVE=PASS exec_id=$execid rows=70 output=$out"
