#!/bin/sh
set -e
cd /work
psql -X -U postgres -d lostlink_e1_sandbox -v ON_ERROR_STOP=1 \
  -f database/tests/e1_local.sql -f database/002_private_images.sql \
  -f database/003_report_details.sql -f database/004_found_summaries.sql \
  -f database/005_my_reports.sql -f database/tests/job_upgrade.sql \
  -f database/007_match_reasons.sql \
  -f database/tests/report_checks.sql -f database/tests/summary_checks.sql
psql -X -U postgres -d lostlink_e1_sandbox -v ON_ERROR_STOP=1 \
  -c "create role lab_runner login in role lostlink_worker"
