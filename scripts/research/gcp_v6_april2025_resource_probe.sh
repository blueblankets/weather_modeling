#!/usr/bin/env bash
# Measure one bounded V6 canary build without copying raw GCS source objects.
set -Eeuo pipefail

if [ "$#" -ne 1 ]; then
  echo "usage: $0 <canary-work-dir>" >&2
  exit 2
fi

work_dir="$1"
output_dir="$work_dir/fd_measure_output"
builder="$work_dir/.venv/bin/python"
build_script="$work_dir/scripts/research/build_intraday_probability_forecast_adapter_v6.py"
config="$work_dir/configs/intraday_probability_forecast_adapter_v6_april2025_canary.json"
stdout_path="$work_dir/fd_measure_build.json"
stderr_path="$work_dir/fd_measure_build.stderr"

if [ -e "$output_dir" ]; then
  echo "refusing to reuse resource-probe output: $output_dir" >&2
  exit 3
fi

free_before="$(df -B1 -P "$work_dir" | awk 'NR==2 {print $4}')"
"$builder" "$build_script" \
  --config "$config" \
  --raw-root /mnt/v6canary \
  --output "$output_dir" \
  --stations KLAX,KNYC,KATL,KDEN \
  --start-local-date 2025-04-01 \
  --end-local-date 2025-04-30 \
  >"$stdout_path" 2>"$stderr_path" &
pid="$!"
peak_open_fds=0
peak_rss_kb=0

while kill -0 "$pid" 2>/dev/null; do
  open_fds="$(find "/proc/$pid/fd" -maxdepth 1 -type l 2>/dev/null | wc -l)"
  rss_kb="$(awk '/VmRSS:/ {print $2}' "/proc/$pid/status" 2>/dev/null || true)"
  if [ -n "$open_fds" ] && [ "$open_fds" -gt "$peak_open_fds" ]; then
    peak_open_fds="$open_fds"
  fi
  if [ -n "$rss_kb" ] && [ "$rss_kb" -gt "$peak_rss_kb" ]; then
    peak_rss_kb="$rss_kb"
  fi
  sleep 0.1
done

wait "$pid"
free_after="$(df -B1 -P "$work_dir" | awk 'NR==2 {print $4}')"
printf 'resource_probe_rc=0\npeak_open_fds=%s\npeak_builder_rss_kb=%s\nworkdir_bytes_consumed=%s\n' \
  "$peak_open_fds" "$peak_rss_kb" "$((free_before - free_after))"
