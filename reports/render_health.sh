#!/usr/bin/env bash
# Render 5 thẻ sức khỏe. Chạy trong container r, từ thư mục gốc repo, sau spark/jobs/j11_health.py:
#   bash reports/render_health.sh [data_version]
set -euo pipefail
DV="${1:-local-$(date +%F)}"
mkdir -p work/reports
for s in ostrava shenzhen farfum hvdropdb rop_vl; do
  quarto render reports/health_card.qmd -P "source:$s" -P "data_version:$DV" > /dev/null 2>&1 \
    || { quarto render reports/health_card.qmd -P "source:$s" -P "data_version:$DV"; exit 1; }
  mv reports/health_card.html "work/reports/health_${s}_${DV}.html"
  echo "work/reports/health_${s}_${DV}.html"
done
