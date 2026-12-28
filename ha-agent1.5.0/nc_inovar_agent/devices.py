"""The list of devices of a home. The same file is used by HA Manager and by the agent, so both show the same."""
from datetime import datetime, timedelta, timezone

UNAV = ("unavailable",)
SKIP_PLATFORMS = {"hassio", "hacs", "marketplace", "mobile_app", "backup", "sun", "met", "homeassistant", "person", "zone", "input_boolean", "input_button", "input_select", "input_text", "automation", "script", "scene", "template", "group", "systemmonitor", "cloud", "google_translate", "analytics", "radio_browser", "shopping_list", "todo", "rpi_power", "workday", "version", "uptime", "ping", "google", "local_calendar"}
PHYS = {"switch", "light", "cover", "lock", "climate", "fan", "binary_sensor", "sensor", "event", "button", "camera", "media_player", "siren", "valve", "vacuum", "water_heater", "humidifier", "alarm_control_panel", "remote", "select", "number"}
CLS = {"motion": ("Sensor de movimento", "Motion sensor"), "occupancy": ("Sensor de presença", "Presence sensor"), "presence": ("Sensor de presença", "Presence sensor"), "door": ("Sensor de porta", "Door sensor"), "window": ("Sensor de janela", "Window sensor"), "opening": ("Sensor de abertura", "Opening sensor"), "garage_door": ("Sensor de porta", "Door sensor"), "gas": ("Sensor de gás", "Gas sensor"), "carbon_monoxide": ("Sensor de monóxido de carbono", "Carbon monoxide sensor"), "smoke": ("Detector de fumo", "Smoke detector"), "moisture": ("Sensor de água", "Water sensor"), "vibration": ("Sensor de vibração", "Vibration sensor")}
DOM = [("lock", "Fechadura", "Lock"), ("cover", "Motor de estores", "Blind motor"), ("climate", "Climatização", "Climate"), ("light", "Iluminação", "Light"), ("switch", "Interruptor", "Switch"), ("fan", "Ventoinha", "Fan"), ("camera", "Câmara", "Camera"), ("siren", "Sirene", "Siren"), ("media_player", "Multimédia", "Media player"), ("remote", "Comando", "Remote"), ("event", "Botão", "Button"), ("vacuum", "Aspirador", "Vacuum"), ("alarm_control_panel", "Alarme", "Alarm")]


def P(pt, en):
    return {"pt": pt, "en": en}


def ts(v):
    if not v:
        return None
    return datetime.fromisoformat(v) if isinstance(v, str) else datetime.fromtimestamp(v, timezone.utc)


def iso(d):
    return d.isoformat() if d else None


def dev_type(ents, st):
    for e in ents:
        if e["entity_id"].startswith("binary_sensor.") and not e.get("entity_category"):
            c = (st.get(e["entity_id"]) or {}).get("attributes", {}).get("device_class")
            if c in CLS:
                return P(*CLS[c])
    doms = {e["entity_id"].split(".")[0] for e in ents if not e.get("entity_category")}
    for d, pt, en in DOM:
        if d in doms:
            return P(pt, en)
    for e in ents:
        c = (st.get(e["entity_id"]) or {}).get("attributes", {}).get("device_class")
        if c == "temperature":
            return P("Sensor de temperatura", "Temperature sensor")
        if c == "illuminance":
            return P("Sensor de luz", "Light sensor")
        if c == "humidity":
            return P("Sensor de humidade", "Humidity sensor")
        if c in ("power", "energy"):
            return P("Medidor de energia", "Energy meter")
    return P("Equipamento", "Device")


def battery(ents, st):
    vals = []
    for e in ents:
        s = st.get(e["entity_id"])
        if s and s["attributes"].get("device_class") == "battery":
            if e["entity_id"].startswith("sensor."):
                try:
                    vals.append(max(0, min(100, round(float(s["state"])))))
                except ValueError:
                    pass
            elif s["state"] == "on":
                vals.append(5)
    return min(vals) if vals else None


def zigbee_of(d):
    """Zigbee address of a Zigbee2MQTT device, "bridge" for the bridge itself, or None."""
    for x in d.get("identifiers") or []:
        if len(x) == 2 and x[0] == "mqtt" and str(x[1]).startswith("zigbee2mqtt_"):
            v = str(x[1])[12:]
            return "bridge" if v.startswith("bridge") else v if v.startswith("0x") else None
    return None


def devices(states, ents, devs, areas, entries, prev, now, z=None, started=None):
    """prev: {device_id: {"since","bat","last","back"}} kept between readings. z: what Zigbee2MQTT says (see the agent).
    Returns (list, new prev)."""
    st = {s["entity_id"]: s for s in states}
    an = {a["area_id"]: a["name"] for a in areas}
    zd = (z or {}).get("devs") or {}
    by = {}
    for e in ents:
        if e.get("device_id") and not e.get("disabled_by"):
            by.setdefault(e["device_id"], []).append(e)
    dom_state = {x["entry_id"]: x for x in entries}
    out, keep = [], {}
    for d in devs:
        es = by.get(d["id"], [])
        if d.get("entry_type") == "service" or d.get("disabled_by") or not es:
            continue
        plats = {e["platform"] for e in es}
        if plats <= SKIP_PLATFORMS:
            continue
        phys = [e for e in es if e["entity_id"].split(".")[0] in PHYS and e["entity_id"] in st]
        ieee = zigbee_of(d)
        if not phys or ieee == "bridge":
            continue
        q = zd.get(ieee)
        main = [e for e in phys if not e.get("entity_category")] or phys
        off = all(st[e["entity_id"]]["state"] in UNAV for e in main)
        dead = bool(q) and not q["up"]  # Zigbee2MQTT itself stopped
        said = q["a"] if q and not dead else None
        if said is not None:
            off = not said
        off = off or dead
        last = max((ts(st[e["entity_id"]].get("last_reported") or st[e["entity_id"]]["last_updated"]) for e in phys if st[e["entity_id"]]["state"] not in ("unavailable", "unknown")), default=None)
        p = prev.get(d["id"], {})
        if q:
            # after a start of Home Assistant every value looks new, so only Zigbee2MQTT knows the last contact
            repeated = off or last is None or started is None or last < started + timedelta(minutes=2)
            if q.get("t"):
                last = ts(q["t"])
            elif repeated:
                last = ts(p["last"]) if p.get("z") and p.get("last") else None
        elif last is None and p.get("last"):
            last = ts(p["last"])
        bat = battery(es, st)
        if bat is None and p.get("bat") is not None:
            bat = p["bat"]  # keep the last known value while the device is silent
        since = None
        if off:
            seen = iso(last) if q and said is False and last else None
            since = seen or p.get("since") or (iso(min(ts(st[e["entity_id"]]["last_changed"]) for e in main)) if said is None else iso(now))
        back = p.get("back")
        if not off and p.get("since") and now - ts(p["since"]) > timedelta(minutes=10):
            back = {"t": iso(now), "off": p["since"]}
        elif off or back and now - ts(back["t"]) > timedelta(minutes=10):
            back = None
        keep[d["id"]] = {"since": since, "bat": bat, "last": iso(last), **({"z": 1} if q else {}), **({"back": back} if back else {})}
        plat = sorted(plats - SKIP_PLATFORMS)[0]
        net = "Zigbee" if ieee or plat == "zha" else "MQTT" if plat == "mqtt" else plat
        entry = dom_state.get(d.get("primary_config_entry") or (d["config_entries"] or [None])[0], {})
        out.append({"id": d["id"], "name": d.get("name_by_user") or d.get("name") or "?", "area": an.get(d.get("area_id") or next((e["area_id"] for e in main if e.get("area_id")), None), ""), "ty": dev_type(es, st), "bat": bat, "net": net, "s": "off" if off else "ok", "since": since, "last": iso(last), "sys": dead or bool(entry) and entry.get("state") != "loaded", "ents": [e["entity_id"] for e in es],
                    "seen": bool(q and q.get("t")), "src": "z2m" if said is not None else "ha", "ieee": ieee if q else None, "sleepy": q["b"] if q else bat is not None, "back": back})
    # many devices of the same connection down at once: the cause is the connection, not each device.
    # When Zigbee2MQTT works and says which ones are silent, they are silent one by one.
    for net in {x["net"] for x in out}:
        g = [x for x in out if x["net"] == net and x["src"] == "ha"]
        down = [x for x in g if x["s"] == "off"]
        if len(down) >= 3 and len(down) >= 0.6 * len(g):
            for x in down:
                x["sys"] = True
    return sorted(out, key=lambda x: x["name"].lower()), keep
