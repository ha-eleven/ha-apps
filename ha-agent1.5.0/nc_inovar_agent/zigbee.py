"""Reads Zigbee2MQTT through Home Assistant: who is online, when each device was last heard, and asks a device to answer.

Only three things are ever published: "<base>/<device>/get", and once a day at most the "online" message that Home
Assistant itself sends when it starts, so that Zigbee2MQTT repeats what it knows (including the last contact)."""
import asyncio
import json
import logging
import time
from datetime import datetime

log = logging.getLogger("agente")
FIRST = ("state", "brightness", "position", "occupancy", "local_temperature", "power")


def when(v):
    """last_seen as Zigbee2MQTT writes it: ISO 8601 or milliseconds."""
    try:
        t = v / 1000 if isinstance(v, (int, float)) and not isinstance(v, bool) else datetime.fromisoformat(str(v)).timestamp()
        return t if t > 1e9 else None
    except (ValueError, OverflowError, OSError):
        return None


def askable(exposes):
    """Properties this device lets us read (access bit 4)."""
    out = []
    for x in exposes or []:
        if x.get("features") and x.get("type") != "composite":
            out += askable(x["features"])
        elif x.get("property") and int(x.get("access") or 0) & 4:
            out.append(x["property"])
    return out


class Zigbee:
    def __init__(self, ha, changed, load, store):
        self.ha, self.changed, self.load, self.store = ha, changed, load, store
        self.bases: dict = {}   # base topic -> {"up","seen","avail","status","subs"}
        self.devs: dict = {}    # ieee -> {"base","name","bat","ask","a","t"}
        self.names: dict = {}   # (base, name) -> ieee
        self.calls: dict = {}   # ieee -> future waiting for a sign of life
        self.known = load("seen.json", {"t": {}, "ask": 0})
        self.on = False
        self.start = self.saved = 0.0
        self.tasks: set = set()

    def later(self, co):
        t = asyncio.create_task(co)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def begin(self):
        """After each start of Home Assistant. Fails quietly in a home without MQTT."""
        self.on, self.start = False, time.time()
        for b in self.bases.values():
            b["subs"] = set()
        await self.sub("+/bridge/state", self.state)
        await self.sub("+/bridge/info", self.info)
        await self.sub("+/bridge/devices", self.list)
        self.on = True

    async def sub(self, topic, fn):
        def got(m):
            try:
                fn(m["topic"], m["payload"], bool(m.get("retain")))
            except (ValueError, KeyError, TypeError, AttributeError):
                pass  # one strange message must not stop the others
        await self.ha.subscribe(got, "mqtt/subscribe", topic=topic)

    def base(self, topic):
        return self.bases.setdefault(topic.split("/", 1)[0], {"up": None, "seen": None, "avail": None, "status": None, "said": 0.0, "subs": set()})

    def state(self, topic, p, retained):
        b = self.base(topic)
        if not retained:
            b["said"] = time.time()  # what follows in the next seconds is repeated, not new
        was, b["up"] = b["up"], (json.loads(p)["state"] if p.startswith("{") else p) == "online"
        if was is not None and was != b["up"]:
            self.changed()

    def info(self, topic, p, _):
        c, b = json.loads(p)["config"], self.base(topic)
        b["seen"] = (c.get("advanced") or {}).get("last_seen", "disable") != "disable"
        av = c.get("availability")
        b["avail"] = bool(av.get("enabled", True) if isinstance(av, dict) else av)
        s = str((c.get("homeassistant") or {}).get("status_topic") or "") if isinstance(c.get("homeassistant"), dict) else ""
        b["status"] = s if s and not any(x in s for x in "+#") and not s.startswith(topic.split("/", 1)[0] + "/") else None

    def list(self, topic, p, _):
        name, b, now = topic.split("/", 1)[0], self.base(topic), {}
        for x in json.loads(p):
            if x.get("type") == "Coordinator" or x.get("disabled"):
                continue
            i, old = str(x["ieee_address"]), self.devs.get(str(x["ieee_address"]), {})
            can = askable((x.get("definition") or {}).get("exposes"))
            now[i] = {"base": name, "name": str(x["friendly_name"]), "bat": x.get("power_source") == "Battery", "ask": next((f for f in FIRST if f in can), can[0] if can else None), "a": old.get("a"), "t": old.get("t") or self.known["t"].get(i)}
        self.devs = {**{k: v for k, v in self.devs.items() if v["base"] != name}, **now}
        self.names = {(d["base"], d["name"]): i for i, d in self.devs.items()}
        depth = {d["name"].count("/") for d in now.values()}
        self.later(self.follow(name, b, depth))

    async def follow(self, name, b, depth):
        for n in sorted(depth):
            t = f"{name}/" + "/".join("+" * (n + 1))
            for topic, fn in ((t + "/availability", self.avail), (t, self.heard)):
                if topic not in b["subs"]:
                    b["subs"].add(topic)
                    try:
                        await self.sub(topic, fn)
                    except Exception as e:  # noqa: BLE001
                        b["subs"].discard(topic)
                        log.info("Zigbee2MQTT: %s", e)
        await asyncio.sleep(3)
        self.changed()
        await asyncio.sleep(60)  # after a start of Home Assistant, Zigbee2MQTT repeats everything by itself
        await self.recall(b)

    async def recall(self, b):
        """Sleeping devices say nothing for hours. Ask Zigbee2MQTT once to repeat what it knows about them."""
        if not b["seen"] or not b["status"] or time.time() - self.known.get("ask", 0) < 86400:
            return
        if any(d["t"] is None for d in self.devs.values()):
            self.known["ask"] = time.time()
            self.save(True)
            await self.publish(b["status"], "online")

    async def publish(self, topic, payload):
        try:
            await self.ha.service("mqtt", "publish", {"topic": topic, "payload": payload, "qos": 0, "retain": False}, wait=15)
            return True
        except Exception as e:  # noqa: BLE001
            log.info("Zigbee2MQTT: %s", e)
            return False

    def avail(self, topic, p, retained):
        b, n = topic[: -len("/availability")].split("/", 1)
        i = self.names.get((b, n))
        if not i:
            return
        d, was = self.devs[i], self.devs[i]["a"]
        d["a"] = None if not p else (json.loads(p)["state"] if p.startswith("{") else p) == "online"
        if was != d["a"]:
            if d["a"] and not retained:
                self.sign(i)
            self.changed()

    def heard(self, topic, p, _):
        i = self.names.get(tuple(topic.split("/", 1)))
        if not i or not p.startswith("{"):
            return
        d, t = self.devs[i], when(json.loads(p).get("last_seen"))
        if t:
            new = not d["t"] or t > d["t"] + 0.5
            if new:
                first, d["t"] = d["t"] is None, t
                self.known["t"][i] = round(t)
                self.save()
                if first:
                    self.changed()
                if time.time() - t < 600:
                    self.sign(i)
        elif time.time() - self.bases[d["base"]]["said"] > 10:
            self.sign(i)

    def sign(self, i):
        f = self.calls.get(i)
        if f and not f.done():
            f.set_result(True)

    def save(self, force=False):
        """At most twice an hour: these homes run from small memory cards."""
        if force or time.time() - self.saved > 1800:
            self.saved = time.time()
            self.known["t"] = {k: v for k, v in self.known["t"].items() if k in self.devs} or self.known["t"]
            self.store("seen.json", self.known)

    async def ask(self, i, wait=12):
        """Does this device answer now?"""
        d = self.devs[i]
        f = self.calls[i] = asyncio.get_running_loop().create_future()
        try:
            if not await self.publish(f"{d['base']}/{d['name']}/get", json.dumps({d["ask"]: ""})):
                return False
            await asyncio.wait_for(f, wait)
            return True
        except TimeoutError:
            return False
        finally:
            if self.calls.get(i) is f:
                self.calls.pop(i)

    def view(self):
        """What the device list needs. None in a home without Zigbee2MQTT."""
        if not self.devs:
            return None
        return {"devs": {i: {"a": d["a"], "t": d["t"] and round(d["t"]), "b": d["bat"], "up": self.bases[d["base"]]["up"] is not False} for i, d in self.devs.items()}, "seen": all(b["seen"] is not False for b in self.bases.values()), "avail": all(b["avail"] is not False for b in self.bases.values())}
