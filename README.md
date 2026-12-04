<p align="center"><img src="unraid/voltarr.png" width="110" alt="Voltarr"></p>
<h1 align="center">Voltarr</h1>
<p align="center">A tiny, good-looking UPS monitor. Plug the UPS in by USB — Voltarr finds it by itself.</p>
<p align="center"><a href="README.es.md">Español</a></p>

<p align="center"><img src="docs/dashboard-en.png" alt="Voltarr dashboard" width="820"></p>
<p align="center"><img src="docs/mobile.png" alt="Voltarr mobile" width="240"></p>

- **Languages**: English, Español, Français, Deutsch, Italiano, Português (follows your browser, selector in the header); alerts via `NOTIFY_LANG`.
- **Zero config**: `nut-scanner` detects the USB UPS and writes the NUT config for you (APC, Eaton, CyberPower, Riello, Salicru, Phasak, Ablerex, any USB HID or Megatec/Q1 UPS… everything NUT supports).
- **Dashboard**: battery ring, grid → UPS → server flow, input/output voltage & Hz, load in W, runtime, battery voltage.
- **History** it keeps itself (most UPSes keep none): 24 h / 7 d / 30 d / 1 y charts with outage bands.
- **Event log**: outages with duration and lowest battery, low battery, battery tests.
- **Battery test** button + an automatic monthly test, with a warning when the battery starts to wear out.
- **Alerts** to Telegram and/or any webhook (ntfy, Gotify, Home Assistant, n8n…), in English or Spanish.
- **NUT server on 3493**, so Unraid, Synology, Home Assistant or `upsmon` can shut down on low battery.
- Installable as a PWA. ~65 MB image, amd64 + arm64.

## Install

### Unraid
Apps (Community Applications) → search **Voltarr**, or add the template URL:
`https://raw.githubusercontent.com/nemesbak/voltarr/main/unraid/voltarr.xml`

> Only one program can use the UPS USB at a time: disable Unraid's built-in UPS daemon (Settings → UPS Settings → Start APC UPS daemon: **No**) or the NUT plugin first.

### Docker
```bash
docker run -d --name voltarr --restart unless-stopped \
  --device /dev/bus/usb \
  -p 8095:8095 -p 3493:3493 \
  -v /path/to/voltarr:/config \
  -e DEVICE_NAME="My server" -e TZ=Europe/Madrid \
  ghcr.io/nemesbak/voltarr:latest   # also on Docker Hub: nemesbak/voltarr
```
Open `http://SERVER:8095`.

## Options (all optional)

| Variable | Default | What it does |
|---|---|---|
| `DEVICE_NAME` | `Server` | What the UPS powers (shown in the dashboard) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | Telegram alerts |
| `WEBHOOK_URL` | — | JSON POST on every alert |
| `NOTIFY_LANG` | `en` | `en` `es` `fr` `de` `it` `pt` |
| `NUT_HOST`, `NUT_PORT` | local | Read a UPS from another NUT server (Synology, Pi, NUT plugin…); no USB needed |
| `NUT_ADMIN_USER`, `NUT_ADMIN_PASSWORD` | — | Remote mode only: enables the battery test |
| `MONTHLY_TEST` | `true` | Battery test on day 1 of each month at 11:00 |
| `BATTERY_AH_REAL` | — | Real Ah if you put bigger batteries in (runtime is scaled) |
| `BATTERY_INSTALLED` | — | `YYYY-MM-DD`; reminder after `BATTERY_LIFE_YEARS` (3) |
| `NUT_PASSWORD` | `monitor` | Password of the read-only NUT user `monitor` |
| `UPS_DRIVER`, `UPS_PORT` | auto | Skip auto-detection (e.g. `usbhid-ups`, `nutdrv_qx`) |
| `UPS_OPTIONS` | — | Extra `ups.conf` lines, separated by `;` |
| `UPS_NAME` | `ups` | NUT name (`ups@SERVER:3493`) |
| `SHUTDOWN_AFTER_MIN` | — | Only displayed; see below |

The generated NUT config lives in `/config/nut` — edit it if you want, delete `ups.conf` to detect again.

## Shutting the server down
A container cannot power off its host. Pick one:
- **Unraid**: run [`scripts/unraid-shutdown.sh`](scripts/unraid-shutdown.sh) with the User Scripts plugin (*At Startup of Array*, in background). It calls Unraid's clean `powerdown` after N minutes on battery or on low battery.
- **Anything else**: point `upsmon` / Synology / Home Assistant NUT integration at `ups@SERVER:3493`, user `monitor`.

## Notes
- Riello (Dialog / iDialog / iPlug) report no battery %, so Voltarr adds `localcalculation` automatically.
- No login: keep port 8095 on your LAN (the test button only answers private IPs).

MIT licence.
