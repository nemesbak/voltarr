#!/bin/bash
# Voltarr - host shutdown helper (Unraid "User Scripts": run "At Startup of Array", in background).
# A container cannot power off its host, so this tiny loop asks Voltarr and calls Unraid's clean powerdown
# when the UPS has been on battery for SHUTDOWN_AFTER_MIN minutes or reports LOW BATTERY.
URL="${VOLTARR_URL:-http://127.0.0.1:8095/api/status}"
SHUTDOWN_AFTER_MIN="${SHUTDOWN_AFTER_MIN:-8}"
while sleep 10; do
  s=$(curl -fs --max-time 5 "$URL") || continue
  flags=$(echo "$s" | sed -n 's/.*"flags": *\[\([^]]*\)\].*/\1/p')
  out=$(echo "$s" | sed -n 's/.*"out_min": *\([0-9.]*\).*/\1/p')
  case "$flags" in *'"OB"'*) ;; *) continue ;; esac
  if echo "$flags" | grep -q '"LB"' || awk "BEGIN{exit !(${out:-0} >= $SHUTDOWN_AFTER_MIN)}"; then
    logger "voltarr: UPS on battery ${out} min / low battery -> powerdown"
    /sbin/powerdown
    exit 0
  fi
done
