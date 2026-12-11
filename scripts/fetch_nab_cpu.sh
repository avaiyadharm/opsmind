#!/usr/bin/env bash
# Pinned three-series research subset. Invoke only after dataset download approval.
set -euo pipefail
target="${1:?Usage: fetch_nab_cpu.sh NEW_DATASET_DIRECTORY}"
[ ! -e "$target" ] || { echo "Choose an unused output directory" >&2; exit 1; }
mkdir -p "$(dirname "$target")"
stage="$(mktemp -d "$(dirname "$target")/.nab-cpu.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
revision=ea702d75cc2258d9d7dd35ca8e5e2539d71f3140
for file in LICENSE.txt labels/combined_windows.json data/realAWSCloudwatch/ec2_cpu_utilization_24ae8d.csv \
  data/realAWSCloudwatch/ec2_cpu_utilization_825cc2.csv data/realKnownCause/cpu_utilization_asg_misconfiguration.csv; do
  mkdir -p "$stage/$(dirname "$file")"
  curl --fail --silent --show-error --max-time 45 --max-filesize 2000000 \
    "https://raw.githubusercontent.com/numenta/NAB/$revision/$file" -o "$stage/$file"
done
echo "$revision" > "$stage/REVISION"
mv "$stage" "$target"
