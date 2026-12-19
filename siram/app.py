import os, time, threading
from collections import deque
from flask import Flask, jsonify, render_template, request
from sensors import get_sensors, SIMULATE

ENABLE_FAN = os.getenv("ENABLE_FAN", "0") == "1"   # kipas belum dirakit -> default mati
INTERVAL = 2          # detik antar pembacaan
MAX_PUMP = 30         # batas aman pompa nyala (detik)
COOLDOWN = 60 if not SIMULATE else 15   # jeda antar penyiraman biar air meresap

app = Flask(__name__)
hw = get_sensors()
lock = threading.Lock()
history = deque(maxlen=300)
st = dict(mode="auto", soil_min=35, temp_max=32, pump_sec=5, pump=False, fan=False,
          pump_until=0, last_water=0, soil_low=False, hot=False, data={}, log=deque(maxlen=30))


def note(msg):
    st["log"].appendleft(f"{time.strftime('%H:%M:%S')} {msg}")


def loop():
    while True:
        d = hw.read()
        now = time.time()
        with lock:
            st["data"] = d
            history.append(dict(t=time.strftime("%H:%M:%S"), soil=d["soil"], temp=d["temp"], hum=d["hum"]))
            if st["pump"] and now >= st["pump_until"]:
                st["pump"] = False; hw.set_pump(False); note("Pompa mati")

            # catat perubahan kondisi (pakai histeresis biar log tidak spam)
            if not st["soil_low"] and d["soil"] < st["soil_min"]:
                st["soil_low"] = True; note(f"Tanah kering ({d['soil']}%), di bawah batas {st['soil_min']:g}%")
            elif st["soil_low"] and d["soil"] >= st["soil_min"] + 2:
                st["soil_low"] = False; note(f"Tanah kembali lembap ({d['soil']}%)")
            if d["temp"] is not None:
                if not st["hot"] and d["temp"] > st["temp_max"]:
                    st["hot"] = True; note(f"Suhu tinggi ({d['temp']}°C)")
                elif st["hot"] and d["temp"] < st["temp_max"] - 1:
                    st["hot"] = False; note(f"Suhu kembali normal ({d['temp']}°C)")

            if st["mode"] == "auto":
                if not st["pump"] and d["soil"] < st["soil_min"] and now - st["last_water"] > COOLDOWN:
                    start_pump(now, "otomatis: tanah kering")
                if ENABLE_FAN and d["temp"] is not None:
                    if d["temp"] > st["temp_max"] and not st["fan"]: set_fan(True, "otomatis: suhu tinggi")
                    elif d["temp"] < st["temp_max"] - 1 and st["fan"]: set_fan(False, "otomatis: suhu turun")
        time.sleep(INTERVAL)


def start_pump(now, why):
    st["pump"], st["pump_until"], st["last_water"] = True, now + min(st["pump_sec"], MAX_PUMP), now
    hw.set_pump(True); note(f"Pompa nyala ({why})")


def set_fan(on, why=""):
    st["fan"] = on; hw.set_fan(on)
    note("Kipas " + ("nyala" if on else "mati") + (f" ({why})" if why else ""))


@app.route("/")
def index():
    return render_template("index.html", simulate=SIMULATE, fan=ENABLE_FAN)


@app.route("/api/status")
def status():
    with lock:
        return jsonify({**st["data"], **{k: st[k] for k in ("mode", "soil_min", "temp_max", "pump_sec", "pump", "fan")},
                        "log": list(st["log"]), "fan_enabled": ENABLE_FAN, "simulate": SIMULATE, "history": list(history)})


@app.route("/api/control", methods=["POST"])
def control():
    j = request.get_json(force=True)
    labels = {"soil_min": ("Batas siram tanah", "%"), "temp_max": ("Batas suhu kipas", "°C"), "pump_sec": ("Lama siram", " detik")}
    with lock:
        for k, (name, unit) in labels.items():
            if k in j:
                try:
                    v = max(0, min(100 if k == "soil_min" else 60, float(j[k])))
                except (TypeError, ValueError):
                    continue
                if v != st[k]: note(f"{name} diubah ke {v:g}{unit}")
                st[k] = v
        if j.get("mode") in ("auto", "manual") and j["mode"] != st["mode"]:
            st["mode"] = j["mode"]; note("Mode " + ("otomatis" if st["mode"] == "auto" else "manual"))
        if j.get("pump_now") and not st["pump"]: start_pump(time.time(), "manual")
        if j.get("pump_stop") and st["pump"]:
            st["pump"], st["pump_until"] = False, 0; hw.set_pump(False); note("Pompa dihentikan manual")
        if "fan" in j and ENABLE_FAN and st["mode"] == "manual": set_fan(bool(j["fan"]), "manual")
    return jsonify(ok=True)


if __name__ == "__main__":
    note("Sistem dimulai (" + ("simulasi" if SIMULATE else "sensor asli") + ")")
    threading.Thread(target=loop, daemon=True).start()
    app.run(host="0.0.0.0", port=5000)
