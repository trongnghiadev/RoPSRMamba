#!/usr/bin/env bash
# Render báo cáo R, gắn data_version vào tên tệp. Chạy trong container r, từ thư mục gốc repo:
#   bash reports/render.sh [data_version]        (mặc định local-<ngày hôm nay>)
set -euo pipefail
DV="${1:-local-$(date +%F)}"
quarto render reports/rop_stats.qmd -P "data_version:$DV"
mkdir -p work/reports
mv reports/rop_stats.html "work/reports/rop_stats_${DV}.html"
echo "work/reports/rop_stats_${DV}.html"
