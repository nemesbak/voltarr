#!/bin/sh
# Voltarr entrypoint: find the UPS (USB auto-detect with nut-scanner, or UPS_DRIVER/UPS_PORT), write the NUT
# config into /config/nut (kept between restarts, edit it if you want), start driver + upsd, then the web app.
set -u
CONF=/config/nut
UPS_NAME="${UPS_NAME:-ups}"
mkdir -p "$CONF" /run/nut /var/state/ups
chmod 770 /run/nut /var/state/ups

log() { echo "[voltarr] $*"; }

# Remote mode: the UPS is already served by another NUT server (Synology, a Pi, Unraid's NUT plugin...)
case "${NUT_HOST:-127.0.0.1}" in 127.0.0.1|localhost) ;; *)
  log "remote mode: reading UPS '$UPS_NAME' from ${NUT_HOST}:${NUT_PORT:-3493} (no local driver)"
  exec python3 -u /app/voltarr.py ;;
esac

# --- 1. ups.conf ------------------------------------------------------------------------------------------
if [ ! -s "$CONF/ups.conf" ]; then
  if [ -n "${UPS_DRIVER:-}" ]; then
    log "using UPS_DRIVER=$UPS_DRIVER"
    printf '[%s]\n  driver = %s\n  port = %s\n' "$UPS_NAME" "$UPS_DRIVER" "${UPS_PORT:-auto}" > "$CONF/ups.conf"
  else
    log "looking for a USB UPS (nut-scanner)..."
    while :; do
      found=$(nut-scanner -U -q 2>/dev/null)
      echo "$found" | grep -q 'driver *=' && break
      log "no USB UPS found yet - is it plugged in and passed to the container (--device /dev/bus/usb)? retrying in 30 s"
      sleep 30
    done
    # first device only; keep driver/port/vendorid/productid/serial, drop the commented lines
    echo "$found" | awk -v n="$UPS_NAME" '
      /^\[/ { c++; if (c == 1) print "[" n "]"; next }
      c == 1 && /^[ \t]*(driver|port|vendorid|productid|serial)[ \t]*=/ { print }' > "$CONF/ups.conf"
    log "found: $(grep driver "$CONF/ups.conf" | tr -d ' \t')"
  fi
  # Riello iDialog/iPlug/Dialog report no (or a wrong) battery %: let the driver calculate it
  grep -q 'riello' "$CONF/ups.conf" && echo "  localcalculation" >> "$CONF/ups.conf"
  echo "  pollinterval = ${POLL_INTERVAL:-5}" >> "$CONF/ups.conf"
  # extra driver options, separated by ';'  e.g. UPS_OPTIONS="ignorelb;override.battery.charge.low=30"
  if [ -n "${UPS_OPTIONS:-}" ]; then
    echo "$UPS_OPTIONS" | tr ';' '\n' | sed 's/^/  /' >> "$CONF/ups.conf"
  fi
fi

# --- 2. upsd.conf / upsd.users ------------------------------------------------------------------------------
[ -s "$CONF/upsd.conf" ] || printf 'LISTEN 0.0.0.0 3493\nMAXAGE 30\n' > "$CONF/upsd.conf"
if [ ! -s "$CONF/.admin_password" ]; then
  head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' > "$CONF/.admin_password"
fi
if [ ! -s "$CONF/upsd.users" ]; then
  {
    printf '[admin]\n  password = %s\n  instcmds = ALL\n  actions = SET\n\n' "$(cat "$CONF/.admin_password")"
    # read-only user for other NUT clients on your LAN (Unraid, Synology, Home Assistant, upsmon...)
    printf '[%s]\n  password = %s\n  upsmon secondary\n' "${NUT_USER:-monitor}" "${NUT_PASSWORD:-monitor}"
  } > "$CONF/upsd.users"
fi
cp "$CONF/ups.conf" "$CONF/upsd.conf" "$CONF/upsd.users" /etc/nut/
echo "MODE=netserver" > /etc/nut/nut.conf
chmod 640 /etc/nut/*.conf /etc/nut/upsd.users
chown root:nut /etc/nut/*.conf /etc/nut/upsd.users 2>/dev/null || true

# --- 3. driver + upsd ---------------------------------------------------------------------------------------
until upsdrvctl -u root start >/tmp/driver.log 2>&1; do
  log "driver did not start (retrying in 15 s):"; tail -3 /tmp/driver.log
  upsdrvctl -u root stop >/dev/null 2>&1
  sleep 15
done
upsd -u root
log "NUT ready on :3493 (UPS name: $UPS_NAME)"

# --- 4. web app (PID 1 via exec; tini reaps the NUT daemons) ------------------------------------------------
exec python3 -u /app/voltarr.py
