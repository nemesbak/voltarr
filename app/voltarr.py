#!/usr/bin/env python3
"""Voltarr - a tiny, good-looking UPS monitor on top of NUT.

* Reads the UPS from the bundled NUT server (upsd on 127.0.0.1:3493, started by entrypoint.sh).
* Keeps its own history in SQLite (/config/voltarr.db): one reading per minute (every 15 s on battery)
  and events (outage, power back, low battery, self-test, start).
* Serves a single-page dashboard + JSON API on WEB_PORT (default 8095).
* Optional notifications: Telegram (TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID) and/or a generic webhook
  (WEBHOOK_URL: JSON POST; works with ntfy, Gotify, Home Assistant, n8n...).

Standard library only. No auth on purpose: keep it on your LAN.
"""
import datetime
import ipaddress
import json
import os
import socket
import sqlite3
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG = os.environ.get("CONFIG_DIR", "/config")
DB = os.path.join(CONFIG, "voltarr.db")
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
NUT_HOST = os.environ.get("NUT_HOST", "127.0.0.1")
NUT_PORT = int(os.environ.get("NUT_PORT", "3493"))
UPS = os.environ.get("UPS_NAME", "ups")
WEB_PORT = int(os.environ.get("WEB_PORT", "8095"))
DEVICE_NAME = os.environ.get("DEVICE_NAME", "Server")
BATTERY_AH_REAL = float(os.environ.get("BATTERY_AH_REAL") or 0)     # real Ah if you changed the batteries
BATTERY_INSTALLED = os.environ.get("BATTERY_INSTALLED", "")           # YYYY-MM-DD, for the age reminder
BATTERY_LIFE_YEARS = float(os.environ.get("BATTERY_LIFE_YEARS", "3"))
SHUTDOWN_AFTER_MIN = float(os.environ.get("SHUTDOWN_AFTER_MIN", "0"))  # only shown in the UI / used by the host script
KEEP_DAYS = int(os.environ.get("KEEP_DAYS", "365"))
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
WEBHOOK = os.environ.get("WEBHOOK_URL", "")
NOTIFY_LANG = os.environ.get("NOTIFY_LANG", "en")
POLL = 5

state = {"ok": False, "ts": 0, "error": "starting"}
lock = threading.Lock()

T = {
    "en": {"out": "⚡ Power outage: {dev} is running on battery ({pct} %, ~{rt} min left).",
           "back": "✅ Power is back after {min} min (lowest battery {low} %).",
           "low": "🪫 UPS reports LOW BATTERY ({pct} %). Shut down now.",
           "lost": "⚠️ Voltarr cannot read the UPS for 3 min: {err}",
           "test": "🧪 Battery test: {a} V → min {b} V (drop {d} V).",
           "worse": "⚠️ The battery drops more than in the first test ({first} V): it is wearing out.",
           "age": "🔋 Batteries are {age} years old: consider replacing them."},
    "es": {"out": "⚡ Se ha ido la luz: {dev} tira del SAI ({pct} %, quedan ~{rt} min).",
           "back": "✅ Volvió la luz tras {min} min (batería mínima {low} %).",
           "low": "🪫 El SAI avisa de BATERÍA BAJA ({pct} %). Apaga ya.",
           "lost": "⚠️ Voltarr no puede leer el SAI desde hace 3 min: {err}",
           "test": "🧪 Prueba de batería: {a} V → mínimo {b} V (caída {d} V).",
           "worse": "⚠️ La batería cae más que en la primera prueba ({first} V): se está desgastando.",
           "age": "🔋 Las baterías tienen {age} años: piensa en cambiarlas."},
    "fr": {"out": "⚡ Coupure de courant : {dev} est sur batterie ({pct} %, ~{rt} min restantes).",
           "back": "✅ Le courant est revenu après {min} min (batterie minimale {low} %).",
           "low": "🪫 L'onduleur signale une BATTERIE FAIBLE ({pct} %). Éteignez maintenant.",
           "lost": "⚠️ Voltarr ne lit plus l'onduleur depuis 3 min : {err}",
           "test": "🧪 Test batterie : {a} V → min {b} V (chute {d} V).",
           "worse": "⚠️ La batterie chute plus qu'au premier test ({first} V) : elle s'use.",
           "age": "🔋 Les batteries ont {age} ans : pensez à les remplacer."},
    "de": {"out": "⚡ Stromausfall: {dev} läuft auf Akku ({pct} %, noch ~{rt} min).",
           "back": "✅ Strom ist nach {min} min zurück (Akku mindestens {low} %).",
           "low": "🪫 Die USV meldet AKKU SCHWACH ({pct} %). Jetzt herunterfahren.",
           "lost": "⚠️ Voltarr kann die USV seit 3 min nicht lesen: {err}",
           "test": "🧪 Akkutest: {a} V → min {b} V (Abfall {d} V).",
           "worse": "⚠️ Der Akku fällt stärker ab als beim ersten Test ({first} V): er verschleißt.",
           "age": "🔋 Die Akkus sind {age} Jahre alt: bitte austauschen."},
    "it": {"out": "⚡ Blackout: {dev} è a batteria ({pct} %, ~{rt} min rimasti).",
           "back": "✅ La corrente è tornata dopo {min} min (batteria minima {low} %).",
           "low": "🪫 L'UPS segnala BATTERIA SCARICA ({pct} %). Spegni ora.",
           "lost": "⚠️ Voltarr non legge l'UPS da 3 min: {err}",
           "test": "🧪 Test batteria: {a} V → min {b} V (calo {d} V).",
           "worse": "⚠️ La batteria cala più del primo test ({first} V): si sta consumando.",
           "age": "🔋 Le batterie hanno {age} anni: valuta di sostituirle."},
    "pt": {"out": "⚡ Corte de energia: {dev} está na bateria ({pct} %, ~{rt} min restantes).",
           "back": "✅ A energia voltou após {min} min (bateria mínima {low} %).",
           "low": "🪫 A UPS indica BATERIA FRACA ({pct} %). Desligue agora.",
           "lost": "⚠️ O Voltarr não consegue ler a UPS há 3 min: {err}",
           "test": "🧪 Teste de bateria: {a} V → mín {b} V (queda {d} V).",
           "worse": "⚠️ A bateria cai mais do que no primeiro teste ({first} V): está a desgastar-se.",
           "age": "🔋 As baterias têm {age} anos: considere substituí-las."},
}


def tr(key, **kw):
    return T.get(NOTIFY_LANG, T["en"])[key].format(**kw)


# ------------------------------------------------------------------ storage
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    os.makedirs(CONFIG, exist_ok=True)
    with db() as c:
        c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS readings(ts INTEGER PRIMARY KEY, status TEXT, load INTEGER, charge INTEGER,
                battery_v REAL, runtime INTEGER, input_v REAL);
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, start INTEGER NOT NULL,
                end INTEGER, charge_min INTEGER, battery_v_min REAL, note TEXT);
            CREATE INDEX IF NOT EXISTS events_start ON events(start);
        """)
        boot = int(time.time())
        c.execute("INSERT INTO events(kind,start,note) VALUES('start',?,?)", (boot, "Voltarr started"))


# ------------------------------------------------------------------ NUT
def nut_vars():
    with socket.create_connection((NUT_HOST, NUT_PORT), timeout=5) as s:
        s.sendall(f"LIST VAR {UPS}\n".encode())
        buf = b""
        while b"END LIST VAR" not in buf and b"ERR" not in buf[:20]:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
    v = {}
    for line in buf.decode(errors="replace").splitlines():
        if line.startswith("VAR "):
            _, _, k, val = line.split(" ", 3)
            v[k] = val.strip('"')
        elif line.startswith("ERR"):
            raise RuntimeError(line)
    if v.get("ups.status", "WAIT") == "WAIT":
        raise RuntimeError("driver still connecting to the UPS")
    return v


def nut_cmd(cmd):
    user = os.environ.get("NUT_ADMIN_USER", "admin")
    pw = os.environ.get("NUT_ADMIN_PASSWORD") or open(os.path.join(CONFIG, "nut", ".admin_password")).read().strip()
    with socket.create_connection((NUT_HOST, NUT_PORT), timeout=10) as s:
        f = s.makefile("rw")
        for line in (f"USERNAME {user}", f"PASSWORD {pw}", f"INSTCMD {UPS} {cmd}"):
            f.write(line + "\n")
            f.flush()
            r = f.readline().strip()
            if not r.startswith("OK"):
                raise RuntimeError(f"{line.split()[0]}: {r}")


def nut_cmds():
    try:
        with socket.create_connection((NUT_HOST, NUT_PORT), timeout=5) as s:
            s.sendall(f"LIST CMD {UPS}\n".encode())
            buf = b""
            while b"END LIST CMD" not in buf:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
        return [l.split(" ", 2)[2] for l in buf.decode().splitlines() if l.startswith("CMD ")]
    except Exception:
        return []


def f(v, k, kind=float):
    try:
        return kind(float(v[k]))
    except (KeyError, ValueError, TypeError):
        return None


def runtime_s(v):
    r = f(v, "battery.runtime")
    if r is None:
        return None
    cap = f(v, "battery.capacity")
    if BATTERY_AH_REAL and cap:
        r = r * BATTERY_AH_REAL / cap
    return int(r)


# ------------------------------------------------------------------ notifications
def notify(text):
    if TG_TOKEN and TG_CHAT:
        try:
            data = json.dumps({"chat_id": TG_CHAT, "text": text, "disable_web_page_preview": True}).encode()
            urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                                                          data=data, headers={"Content-Type": "application/json"}),
                                   timeout=15)
        except Exception as e:
            print("telegram:", e, flush=True)
    if WEBHOOK:
        try:
            data = json.dumps({"source": "voltarr", "device": DEVICE_NAME, "message": text,
                               "status": state.get("status")}).encode()
            urllib.request.urlopen(urllib.request.Request(WEBHOOK, data=data,
                                                          headers={"Content-Type": "application/json"}), timeout=15)
        except Exception as e:
            print("webhook:", e, flush=True)


# ------------------------------------------------------------------ monitor loop
def loop():
    out_since = None
    ob_count = 0
    lost_since, lost_told, low_told = None, False, False
    low_pct = low_v = None
    last_reading = 0
    test_started = None
    while True:
        try:
            v = nut_vars()
            flags = v["ups.status"].split()
            lost_since, lost_told = None, False
            ob, lb = "OB" in flags, "LB" in flags
            pct, bv, rt = f(v, "battery.charge", int), f(v, "battery.voltage"), runtime_s(v)
            now = time.time()
            ob_count = ob_count + 1 if ob and not test_started else 0
            if ob_count == 3 and out_since is None:
                out_since = now - 2 * POLL
                low_pct, low_v = pct, bv
                with db() as c:
                    c.execute("INSERT INTO events(kind,start,note) VALUES('outage',?,?)", (int(out_since), "on battery"))
                notify(tr("out", dev=DEVICE_NAME, pct=pct if pct is not None else "?", rt=int((rt or 0) / 60)))
            if out_since and ob:
                low_pct = min([x for x in (low_pct, pct) if x is not None], default=None)
                low_v = min([x for x in (low_v, bv) if x is not None], default=None)
            if out_since and lb and not low_told:
                low_told = True
                with db() as c:
                    c.execute("INSERT INTO events(kind,start,charge_min,note) VALUES('lowbatt',?,?,?)",
                              (int(now), pct, "UPS reports low battery"))
                notify(tr("low", pct=pct if pct is not None else "?"))
            if not ob and out_since:
                with db() as c:
                    c.execute("UPDATE events SET end=?, charge_min=?, battery_v_min=?, note='power back' "
                              "WHERE kind='outage' AND start=?", (int(now), low_pct, low_v, int(out_since)))
                notify(tr("back", min=int((now - out_since) / 60), low=low_pct if low_pct is not None else "?"))
                out_since, low_told = None, False
            if test_started and now - test_started["t"] > 90:
                finish_test(test_started)
                test_started = None
            if test_started:
                test_started["min"] = min(test_started["min"], bv or test_started["min"])
            if now - last_reading >= (15 if ob else 60):
                last_reading = now
                with db() as c:
                    c.execute("INSERT OR REPLACE INTO readings VALUES(?,?,?,?,?,?,?)",
                              (int(now), v["ups.status"], f(v, "ups.load", int), pct, bv, rt, f(v, "input.voltage")))
                    if int(now) % 86400 < 60:
                        c.execute("DELETE FROM readings WHERE ts < ?", (int(now) - KEEP_DAYS * 86400,))
            nominal_w = f(v, "ups.realpower.nominal", int) or (int(f(v, "ups.power.nominal") * 0.6) if f(v, "ups.power.nominal") else None)
            with lock:
                state.clear()
                state.update({
                    "ok": True, "ts": int(now), "status": v["ups.status"], "flags": flags,
                    "out_min": round((now - out_since) / 60, 1) if out_since else 0,
                    "charge": pct, "runtime_min": int(rt / 60) if rt is not None else None,
                    "load": f(v, "ups.load", int),
                    "watts": round((f(v, "ups.load") or 0) * nominal_w / 100) if nominal_w else f(v, "ups.realpower", int),
                    "battery_v": bv, "battery_v_nominal": f(v, "battery.voltage.nominal"),
                    "battery_v_low": f(v, "battery.voltage.low"),
                    "battery_ah": BATTERY_AH_REAL or f(v, "battery.capacity"),
                    "input_v": f(v, "input.voltage"), "input_hz": f(v, "input.frequency"),
                    "output_v": f(v, "output.voltage"), "output_hz": f(v, "output.frequency"),
                    "output_v_nominal": f(v, "output.voltage.nominal", int) or f(v, "input.voltage.nominal", int),
                    "va_nominal": f(v, "ups.power.nominal", int), "w_nominal": nominal_w,
                    "temperature": f(v, "ups.temperature") or f(v, "battery.temperature"),
                    "manufacturer": (v.get("device.mfr") or v.get("ups.mfr") or "").strip(),
                    "model": (v.get("device.model") or v.get("ups.model") or "").strip(),
                    "firmware": (v.get("ups.firmware") or "").strip(), "serial": (v.get("ups.serial") or "").strip(),
                    "driver": f"NUT {v.get('driver.version', '')} · {v.get('driver.name', '')}".strip(),
                    "device_name": DEVICE_NAME, "shutdown_after_min": SHUTDOWN_AFTER_MIN,
                    "battery_installed": BATTERY_INSTALLED, "can_test": test_cmd() is not None,
                    "testing": bool(test_started), "raw": v,
                })
        except Exception as e:
            with lock:
                state.update({"ok": False, "error": str(e)})
            lost_since = lost_since or time.time()
            if time.time() - lost_since > 180 and not lost_told:
                lost_told = True
                notify(tr("lost", err=e))
        test_started = TEST_QUEUE.pop() if TEST_QUEUE else test_started
        time.sleep(POLL)


TEST_QUEUE = []
_cmds = {"list": None, "t": 0}


def test_cmd():
    if _cmds["list"] is None or time.time() - _cmds["t"] > 600:
        _cmds["list"], _cmds["t"] = nut_cmds(), time.time()
    if NUT_HOST not in ("127.0.0.1", "localhost") and not os.environ.get("NUT_ADMIN_PASSWORD"):
        return None   # remote NUT without an admin password: no tests
    for c in ("test.battery.start.quick", "test.battery.start"):
        if c in _cmds["list"]:
            return c
    return None


def start_test(note):
    cmd = test_cmd()
    if not cmd:
        raise RuntimeError("this UPS does not support a battery test")
    before = state.get("battery_v")
    nut_cmd(cmd)
    TEST_QUEUE.append({"t": time.time(), "before": before, "min": before or 99, "note": note})


def finish_test(t):
    before, low = t["before"], t["min"]
    drop = round((before or 0) - (low or 0), 2)
    with db() as c:
        first = c.execute("SELECT battery_v_min FROM events WHERE kind='test' AND battery_v_min IS NOT NULL "
                          "ORDER BY start LIMIT 1").fetchone()
        c.execute("INSERT INTO events(kind,start,end,battery_v_min,note) VALUES('test',?,?,?,?)",
                  (int(t["t"]), int(time.time()), low, f"{t['note']}: {before} V → {low} V (drop {drop} V)"))
    msg = tr("test", a=before, b=low, d=drop)
    if first and first[0] and low and low < first[0] - 0.6:
        msg += "\n" + tr("worse", first=first[0])
    if BATTERY_INSTALLED:
        try:
            age = (datetime.date.today() - datetime.date.fromisoformat(BATTERY_INSTALLED)).days / 365.25
            if age >= BATTERY_LIFE_YEARS:
                msg += "\n" + tr("age", age=f"{age:.1f}")
        except ValueError:
            pass
    notify(msg)


def monthly_test():
    """Day 1 of each month at 11:00 local time (MONTHLY_TEST=false to disable)."""
    if os.environ.get("MONTHLY_TEST", "true").lower() in ("0", "false", "no"):
        return
    done = None
    while True:
        n = datetime.datetime.now()
        if n.day == 1 and n.hour == 11 and done != n.date():
            done = n.date()
            try:
                if "OL" in (state.get("flags") or []):
                    start_test("Monthly test")
            except Exception as e:
                print("monthly test:", e, flush=True)
        time.sleep(60)


# ------------------------------------------------------------------ web
def history(rng):
    span, bucket = {"24h": (86400, 300), "7d": (7 * 86400, 1800), "30d": (30 * 86400, 7200),
                    "1y": (365 * 86400, 86400)}.get(rng, (86400, 300))
    with db() as c:
        rows = c.execute(f"""SELECT (ts/{bucket})*{bucket} t, round(avg(charge)) charge, round(avg(load)) load,
                                    round(avg(input_v),1) input_v, max(instr(status,'OB')>0) outage
                             FROM readings WHERE ts > ? GROUP BY 1 ORDER BY 1""", (int(time.time()) - span,)).fetchall()
    return [dict(r) for r in rows]


def events():
    now = int(time.time())
    with db() as c:
        ev = [dict(r) for r in c.execute("SELECT * FROM events WHERE kind!='start' OR start > ? ORDER BY start DESC LIMIT 300",
                                         (now - 30 * 86400,))]
        s = c.execute("""SELECT count(*) n, coalesce(sum(coalesce(end, ?) - start),0) secs FROM events
                         WHERE kind='outage' AND start > ?""", (now, now - 30 * 86400)).fetchone()
        last = c.execute("SELECT max(start) FROM events WHERE kind='outage'").fetchone()[0]
    return {"events": ev, "outages30": s["n"], "seconds30": s["secs"], "last_outage": last}


def private(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


class Web(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, q = self.path.partition("?")
        try:
            if path == "/health":
                ok = state.get("ok") and time.time() - state.get("ts", 0) < 60
                return self.send(200 if ok else 503, {"ok": bool(ok)})
            if path == "/api/status":
                with lock:
                    return self.send(200, {k: v for k, v in state.items() if k != "raw"})
            if path == "/api/raw":
                with lock:
                    return self.send(200, state.get("raw", {}))
            if path == "/api/history":
                return self.send(200, history(q.replace("r=", "")))
            if path == "/api/events":
                return self.send(200, events())
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            full = os.path.realpath(os.path.join(WEB, name))
            if full.startswith(os.path.realpath(WEB)) and os.path.isfile(full):
                ctype = {".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
                         ".json": "application/manifest+json"}.get(os.path.splitext(full)[1], "application/octet-stream")
                return self.send(200, open(full, "rb").read(), ctype)
            self.send(404, {"error": "not found"})
        except Exception as e:
            self.send(500, {"error": str(e)})

    def do_POST(self):
        if not private(self.client_address[0]):
            return self.send(403, {"error": "LAN only"})
        if self.path != "/api/test":
            return self.send(404, {"error": "not found"})
        if "OB" in (state.get("flags") or []):
            return self.send(409, {"error": "on battery right now"})
        try:
            start_test("Manual test")
            self.send(200, {"ok": True})
        except Exception as e:
            self.send(500, {"error": str(e)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    init_db()
    threading.Thread(target=monthly_test, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", WEB_PORT), Web)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Voltarr on :{WEB_PORT} · UPS '{UPS}' at {NUT_HOST}:{NUT_PORT}", flush=True)
    loop()
