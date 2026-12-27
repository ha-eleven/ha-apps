"""NC Inovar Agente.

Runs in the client's home and calls HA Manager, never the other way round. It is the last word on security:
HA Manager can only run what is listed here, and whatever opens the home needs a person of the home to accept it first."""
import asyncio
import base64
import fcntl
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import ssl
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
from aiohttp import web
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import catalog
import rules
from devices import devices, ts
from panel import dur, page
from zigbee import Zigbee

VERSION = "1.4.0"
E = os.environ.get
DATA = Path(E("AGENT_DATA", "/data"))
SUP = E("AGENT_SUPERVISOR", "http://supervisor")
TOKEN = E("SUPERVISOR_TOKEN", "")
HA_HOST = E("AGENT_HA_HOST", "127.0.0.1")
INGRESS = E("AGENT_INGRESS_PEER", "172.30.32.2")
NET = [ipaddress.ip_network(n) for n in E("AGENT_NETBIRD_NET", "100.64.0.0/10").split(",")]
PORT_HA = 18123
TICK = float(E("AGENT_TICK", "15"))
PAIR = re.compile(r"^NCHA1-(?P<host>(?P<ip>\d{1,3}(?:\.\d{1,3}){3}):(?P<port>\d{2,5}))-(?P<fp>[0-9a-f]{64})-(?P<code>[A-Z0-9]{16})$")
TMP = "NC Inovar (temporário)"
log = logging.getLogger("agente")
T = lambda pt, en: {"pt": pt, "en": en}  # noqa: E731
OWNER, RESIDENT = T("Dono", "Owner"), T("Morador", "Resident")
BIG = ("aiw", "inst", "del")  # only an Owner may accept these
SPENDS = (15, 30, 60, 120, 240, 480, 720, 1440)


class Failed(Exception):
    """Sent back to HA Manager as the reason."""

    def __init__(self, msg, code="refused"):
        super().__init__(msg)
        self.code = code


def load(name, default):
    try:
        return json.loads((DATA / name).read_text())
    except (OSError, ValueError):
        return default


def store(name, data):
    tmp = DATA / (name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False)
    tmp.rename(DATA / name)


def in_net(ip) -> bool:
    try:
        return any(ipaddress.ip_address(ip) in n for n in NET)
    except ValueError:
        return False


def netbird_ip() -> str | None:
    """This server's address inside NetBird."""
    if E("AGENT_NETBIRD_IP"):  # tests only
        return E("AGENT_NETBIRD_IP")
    found = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for _, name in socket.if_nameindex():
            try:
                ip = socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", name.encode()[:15]))[20:24])
            except OSError:
                continue
            if in_net(ip) and (name.startswith("wt") or not found):
                found = ip
    return found


# ---------------------------------------------------------------- Home Assistant
class HomeAssistant:
    """Supervisor API, Core API and one Core WebSocket, all through Supervisor."""

    def __init__(self):
        self.http: aiohttp.ClientSession | None = None
        self.ws, self.n, self.waiting, self.topics, self.version, self.name = None, 0, {}, {}, "", ""
        self.ready = asyncio.Event()

    async def sup(self, method, path, body=None, timeout=60):
        try:
            async with self.http.request(method, SUP + path, json=body, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                d = await r.json(content_type=None) if "json" in r.headers.get("content-type", "") else {}
                if r.status >= 400 or d.get("result") == "error":
                    raise Failed(str(d.get("message") or f"Supervisor: {r.status}")[:300], str(r.status))
                return d.get("data", d)
        except (aiohttp.ClientError, OSError, TimeoutError) as e:
            raise Failed("O Supervisor não respondeu", "timeout" if isinstance(e, TimeoutError) else "disconnected") from e

    async def core(self, method, path, body=None, timeout=60):
        try:
            async with self.http.request(method, f"{SUP}/core{path}", json=body, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                text = await r.text()
        except (aiohttp.ClientError, OSError, TimeoutError) as e:
            raise Failed("O Home Assistant não respondeu", "timeout" if isinstance(e, TimeoutError) else "disconnected") from e
        try:
            d = json.loads(text) if text else None
        except ValueError:
            d = None
        if r.status >= 300:
            raise Failed(str((d or {}).get("message") if isinstance(d, dict) else text)[:400] or f"Home Assistant: {r.status}", str(r.status))
        return d

    async def call(self, kind, wait=30, **kw):
        if not self.ready.is_set():
            raise Failed("O Home Assistant não está a responder", "disconnected")
        self.n += 1
        n, fut = self.n, asyncio.get_running_loop().create_future()
        self.waiting[n] = fut
        try:
            await self.ws.send_json({"id": n, "type": kind, **kw})
            return await asyncio.wait_for(fut, wait)
        except TimeoutError as e:
            raise Failed(f"{kind}: sem resposta", "timeout") from e
        except (ConnectionError, aiohttp.ClientError) as e:
            raise Failed("O Home Assistant não respondeu", "disconnected") from e
        finally:
            self.waiting.pop(n, None)

    async def service(self, domain, service, data=None, target=None, wait=60):
        return await self.call("call_service", wait, domain=domain, service=service, service_data=data or {}, **({"target": target} if target else {}))

    async def subscribe(self, handler, kind, **kw):
        self.topics[self.n + 1] = handler
        await self.call(kind, **kw)

    async def run(self, on_change):
        """Keep the WebSocket open for ever. on_change(True) after each start, on_change(False) when it stops."""
        while True:
            try:
                async with self.http.ws_connect(SUP + "/core/websocket", heartbeat=30, max_msg_size=64 * 1024 * 1024) as ws:
                    self.ws, self.n, self.topics = ws, 0, {}
                    await ws.receive_json(timeout=15)
                    await ws.send_json({"type": "auth", "access_token": TOKEN})
                    r = await ws.receive_json(timeout=15)
                    if r.get("type") != "auth_ok":
                        raise ValueError("auth")
                    self.version = r.get("ha_version", "")
                    self.ready.set()
                    setup = asyncio.create_task(on_change(True))
                    try:
                        async for m in ws:
                            if m.type != aiohttp.WSMsgType.TEXT:
                                continue
                            d = json.loads(m.data)
                            for x in d if isinstance(d, list) else [d]:
                                f = self.waiting.get(x.get("id"))
                                if x.get("type") == "event" and x["id"] in self.topics:
                                    self.topics[x["id"]](x["event"])
                                elif x.get("type") == "result" and f and not f.done():
                                    if x.get("success"):
                                        f.set_result(x.get("result"))
                                    else:
                                        e = x.get("error") or {}
                                        f.set_exception(Failed(str(e.get("message") or "Erro")[:400], str(e.get("code") or "error")))
                    finally:
                        setup.cancel()
            except (aiohttp.ClientError, OSError, TimeoutError, ValueError, TypeError, KeyError) as e:
                log.info("Home Assistant sem resposta (%s)", type(e).__name__)
            was = self.ready.is_set()
            self.ready.clear()
            for f in list(self.waiting.values()):
                if not f.done():
                    f.set_exception(Failed("O Home Assistant reiniciou", "disconnected"))
            if was:
                await on_change(False)
            await asyncio.sleep(3)


# ---------------------------------------------------------------- doors that open for a limited time
class Door:
    """Listens on the NetBird address only, for one computer only, until a set time."""

    def __init__(self, name, port):
        self.name, self.port, self.server, self.ip, self.end, self.target, self.links = name, port, None, "", 0.0, 0, set()

    async def open(self, end, ip, target):
        await self.close()
        host = netbird_ip()
        if not host:
            raise Failed("O NetBird não está ligado neste servidor")
        self.ip, self.end, self.target = ip, end, target
        self.server = await asyncio.start_server(self._link, host, self.port)
        log.info("%s: porta %s aberta só para %s, até às %s", self.name, self.port, ip, time.strftime("%H:%M", time.localtime(end)))

    async def close(self):
        if self.server:
            self.server.close()
            self.server = None
            log.info("%s: porta %s fechada", self.name, self.port)
        self.end = 0.0
        for w in list(self.links):
            w.transport.abort()
        self.links.clear()

    async def _link(self, r, w):
        peer = (w.get_extra_info("peername") or ("",))[0]
        if not self.server or time.time() >= self.end or peer != self.ip:
            log.warning("%s: ligação recusada a %s", self.name, peer)
            w.transport.abort()
            return
        out = None
        try:
            r2, out = await asyncio.wait_for(asyncio.open_connection(HA_HOST, self.target), 10)
            self.links |= {w, out}

            async def pump(a, b):
                try:
                    while data := await a.read(65536):
                        b.write(data)
                        await b.drain()
                except (ConnectionError, OSError):
                    pass
                finally:
                    b.close()
            await asyncio.gather(pump(r, out), pump(r2, w))
        except (OSError, TimeoutError):
            pass
        finally:
            for x in (w, out):
                if x:
                    self.links.discard(x)
                    x.close()


# ---------------------------------------------------------------- what HA Manager may ask Home Assistant
READ = {"get_config", "get_services", "config_entries/get", "recorder/info", "system_log/list", "config/entity_registry/list", "config/device_registry/list", "config/area_registry/list",
        "device_automation/trigger/list", "automation/config", "search/related", "backup/info", "backup/agents/info", "backup/config/info", "validate_config", "update/release_notes", "marketplace/info", "repairs/list_issues"}
SUP_READ = {"/supervisor/info", "/host/info", "/os/info", "/core/info", "/addons"}
SUP_POST = {"/supervisor/restart", "/host/reboot"}
SERVICES = {("update", "install"), ("system_log", "clear"), ("homeassistant", "restart")}
AUTO = re.compile(r"^automation\.[a-z0-9_]{1,250}$")
AUTO_PATH = re.compile(r"^/api/config/automation/config/([\w-]{1,120})$")


class Agent:
    def __init__(self):
        self.opt = {"codigo": "", **load("options.json", {})}
        self.st = load("agent.json", {})
        self.st.setdefault("who", [])
        self.st.setdefault("out", [])
        self.ha = HomeAssistant()
        self.http = None
        self.ws = None
        self.sent: dict = {}
        self.busy: set = set()
        self.load: list = []
        self.pending: dict | None = None
        self.diag = {"i": -1, "bad": None}
        self.doors = {"remote": Door("Home Assistant", PORT_HA)}
        self.lock = asyncio.Lock()
        self.kick = asyncio.Event()
        self.csrf = secrets.token_urlsafe(24)
        self.me = None  # our own user in Home Assistant
        self.adm: set = set()
        self.names: dict = {}
        self.saving = asyncio.Lock()
        self.z = Zigbee(self.ha, self.z_changed, load, store)
        self.zsent: dict = {}
        self.ztell: asyncio.TimerHandle | None = None
        self.list: tuple = (0.0, [])  # devices for the page and for the checks
        self.dkeep = load("devices.json", {})
        self.chk: dict = {"run": False, "t": 0.0, "res": {}}
        self.talk = {"view": {"case": None, "past": [], "days": 365}, "pend": [], "seen": {}, **load("support.json", {})}
        self.did = load("did.json", [])
        self.job: dict | None = None  # installing or deleting something now
        self.last: dict | None = None  # how the last one ended
        self.lists: dict = {}  # what can be installed, kept for a few minutes
        self.slug = ""
        self.net: tuple = (0.0, True)
        self.here: dict = {}  # who has the page open
        self.wrote: dict = {}
        self.st["hist"] = [h if "x" in h else {"who": h["who"], "role": h.get("role"), "t": h["end"], "x": {k: h["subject"] + ", " + ((("automação nova", "new automation") if h.get("new") else ("automação alterada", "automation changed"))[k == "en"] if h["kind"] == "save" else dur(max(1, round((h["end"] - h["t"]) / 60)))) for k in ("pt", "en")}} for h in self.st.get("hist", [])]

    def past(self, who, role, pt, en):
        """One line on the page of the home: who did what."""
        self.st["hist"] = ([{"who": who, "role": role, "t": time.time(), "x": T(pt, en)}] + self.st["hist"])[:60]
        self.save()

    def save(self):
        store("agent.json", self.st)

    @property
    def s(self):
        return self.st.get("ses")

    def need(self, kind):
        s = self.s
        if not s or s["kind"] != kind or time.time() >= s["end"]:
            raise Failed("Precisa de uma sessão aberta e aceite pelo cliente", "session")

    # ---------- pairing and link
    async def reach(self, ip, port, fp):
        """The first three checks. Returns the authority certificate."""
        self.diag = {"i": 0, "bad": None}
        if not netbird_ip():
            self.diag["bad"] = 0
            raise ConnectionError("NetBird desligado")
        self.diag["i"] = 1
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 10)
            w.close()
        except (OSError, TimeoutError):
            self.diag["bad"] = 1
            raise
        self.diag["i"] = 2
        blind = ssl.create_default_context()
        blind.check_hostname, blind.verify_mode = False, ssl.CERT_NONE  # only to fetch the certificate, compared with the code right away
        try:
            async with self.http.get(f"https://{ip}:{port}/agent/ca.crt", ssl=blind, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=20)) as r:
                ca = await r.text()
            if not secrets.compare_digest(hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca)).hexdigest(), fp):
                raise ValueError("certificado")
            ctx = ssl.create_default_context(cadata=ca)
            async with self.http.get(f"https://{ip}:{port}/agent/ca.crt", ssl=ctx, timeout=aiohttp.ClientTimeout(total=20)):
                pass
        except (ValueError, ssl.SSLError, aiohttp.ClientSSLError):
            self.diag["bad"] = 2
            raise ValueError("certificado") from None
        except (aiohttp.ClientError, OSError, TimeoutError):
            self.diag["bad"] = 1
            raise
        self.diag["i"] = 3
        return ca, ctx

    async def pair(self):
        """Use a new code. Until it works, the previous identity stays as it was."""
        line = "".join(str(self.opt["codigo"] or "").split())
        used = hashlib.sha256(line.encode()).hexdigest()
        if not line or self.st.get("line") == used:
            return
        m = PAIR.match(line)
        if not m or not in_net(m["ip"]):
            self.diag = {"i": 3, "bad": 3}
            log.error("O código não está completo. Copie a linha inteira do HA Manager.")
            return
        while True:
            try:
                ca, ctx = await self.reach(m["ip"], int(m["port"]), m["fp"])
                key = Ed25519PrivateKey.generate()
                pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
                async with self.http.post(f"https://{m['host']}/agent/pair", json={"code": m["code"], "pub": base64.b64encode(pub).decode(), "ver": VERSION}, ssl=ctx, timeout=aiohttp.ClientTimeout(total=20)) as r:
                    if r.status in (403, 429):
                        self.diag["bad"] = 3
                        log.error("O código foi recusado: já foi usado ou passaram 15 minutos. Crie outro no HA Manager.")
                        return
                    if r.status != 200:
                        raise ConnectionError(str(r.status))
                    client = (await r.json())["client"]
                raw = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
                self.st |= {"line": used, "url": f"https://{m['host']}", "fp": m["fp"], "ca": ca, "client": client, "key": base64.b64encode(raw).decode(), "out": []}
                self.save()
                self.diag["i"] = 4
                log.info("Código aceite")
                return
            except ValueError:
                log.error("O certificado do servidor não é o esperado. A ligação foi recusada.")
                return
            except (aiohttp.ClientError, OSError, TimeoutError) as e:
                log.warning("Sem ligação ao HA Manager (%s). A tentar de novo.", ["NetBird desligado", "a porta não responde", "certificado", "código"][self.diag["bad"] or 0] if self.diag["bad"] is not None else type(e).__name__)
                await asyncio.sleep(10)

    async def link(self):
        await self.pair()
        delay = 2
        while True:
            if not self.st.get("client"):
                await asyncio.sleep(3600)
                continue
            try:
                ip, port = self.st["url"][8:].rsplit(":", 1)
                _, ctx = await self.reach(ip, int(port), self.st["fp"])
                async with self.http.ws_connect(self.st["url"].replace("https", "wss", 1) + "/agent/ws", ssl=ctx, heartbeat=30, max_msg_size=16 * 1024 * 1024, compress=15) as ws:
                    nonce = (await ws.receive_json(timeout=15))["nonce"]
                    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(self.st["key"]))
                    sig = key.sign(f"ncha-v1|{nonce}|{self.st['client']}|{self.st['fp']}".encode())
                    await ws.send_json({"client": self.st["client"], "sig": base64.b64encode(sig).decode(), "ver": VERSION, "ip": netbird_ip(), "ses": self.s and self.s["id"], "ask": self.pending and self.pending["id"], "clean": [c["id"] for c in self.st.get("clean", [])], "core": self.ha.ready.is_set() and self.ha.version, "job": self.job and self.job["jid"]})
                    r = await ws.receive_json(timeout=15)
                    if "welcome" not in r:
                        self.diag["bad"] = 3
                        raise PermissionError("identidade recusada")
                    log.info("Ligado ao HA Manager")
                    if self.st.get("srv") != r.get("srv"):
                        self.st["srv"] = r.get("srv")
                        self.save()
                    self.diag, self.ws, self.sent, delay = {"i": 4, "bad": None}, ws, {}, 2
                    self.zsent = {}
                    for item in list(self.st["out"]):
                        await self.push("evt", item)
                    await self.people()
                    async for m in ws:
                        if m.type == aiohttp.WSMsgType.TEXT:
                            self.incoming(json.loads(m.data))
            except PermissionError:
                log.error("O HA Manager já não aceita esta identidade. Crie um código novo.")
                delay = 300
            except (aiohttp.ClientError, OSError, TimeoutError, ValueError, KeyError, TypeError) as e:
                log.warning("Sem ligação ao HA Manager (%s)", type(e).__name__)
            self.ws = None
            await asyncio.sleep(delay + secrets.randbelow(3))
            delay = min(delay * 2, 30) if delay < 300 else delay

    async def push(self, kind, data):
        try:
            if self.ws and not self.ws.closed:
                await self.ws.send_str(json.dumps({"push": kind, "d": data, "now": time.time()}, ensure_ascii=False))
        except (ConnectionError, aiohttp.ClientError):
            pass

    async def event(self, kind, **d):
        """Something HA Manager must know. Kept until it confirms."""
        item = {"k": secrets.token_hex(8), "ty": kind, "t": time.time(), **d}
        self.st["out"] = (self.st["out"] + [item])[-200:]
        self.save()
        await self.push("evt", item)

    def incoming(self, m):
        if "ack" in m:
            self.st["out"] = [x for x in self.st["out"] if x["k"] != m["ack"]]
            self.save()
            return
        t = asyncio.create_task(self.do(m))
        self.busy.add(t)
        t.add_done_callback(self.busy.discard)

    async def do(self, m):
        op, a = m.get("op"), m.get("a") or {}
        fn = OPS.get(op)
        try:
            if not fn:
                log.warning("Comando desconhecido recusado: %r", str(op)[:40])
                raise Failed("Comando não permitido")
            out = {"id": m["id"], "ok": True, "r": await fn(self, a)}
            if m.get("h"):
                h = hashlib.sha1(json.dumps(out["r"], sort_keys=True, default=str).encode()).hexdigest()
                out = {"id": m["id"], "ok": True, "same": True} if h == m["h"] else {**out, "h": h}
        except Failed as e:
            out = {"id": m["id"], "ok": False, "e": str(e), "code": e.code}
        except (KeyError, TypeError, ValueError) as e:
            out = {"id": m["id"], "ok": False, "e": f"Pedido inválido ({type(e).__name__})", "code": "invalid"}
        except Exception as e:  # noqa: BLE001 - one bad command must not stop the agent
            log.exception("O comando %s falhou", op)
            out = {"id": m["id"], "ok": False, "e": f"Erro no agente ({type(e).__name__})", "code": "error"}
        try:
            if self.ws and not self.ws.closed:
                await self.ws.send_str(json.dumps(out, ensure_ascii=False, default=str))
        except (ConnectionError, aiohttp.ClientError):
            pass

    # ---------- commands: reading and maintenance
    async def op_ws(self, a):
        kind, kw, wait = str(a["type"]), a.get("kw") or {}, min(float(a.get("wait") or 30), 1900)
        if {"id", "type"} & set(kw):
            raise Failed("Comando não permitido")
        if kind in READ:
            return await self.ha.call(kind, wait, **kw)
        if kind == "backup/generate":
            if not kw.get("password") or not str(kw.get("name", "")).startswith("HA Manager "):
                raise Failed("Só são permitidas cópias encriptadas")
            return await self.ha.call(kind, wait, **kw)
        if kind == "backup/delete":
            b = next((b for b in (await self.ha.call("backup/info"))["backups"] if b["backup_id"] == kw.get("backup_id")), None)
            if not b or not b["name"].startswith("HA Manager 20"):
                raise Failed("Só são apagadas cópias feitas pelo HA Manager")
            return await self.ha.call(kind, wait, backup_id=b["backup_id"])
        if kind == "config/entity_registry/update":
            self.need("remote")
            if set(kw) != {"entity_id", "area_id"} or not AUTO.match(str(kw["entity_id"])):
                raise Failed("Comando não permitido")
            return await self.ha.call(kind, wait, **kw)
        log.warning("Comando recusado: %s", kind[:60])
        raise Failed("Comando não permitido")

    async def op_states(self, a):
        """Only what changed since the last time on this link: many homes pay for their data."""
        now = {}
        for s in await self.ha.call("get_states", 60):
            at = {k: v for k, v in s["attributes"].items() if k not in ("access_token", "entity_picture")}
            now[s["entity_id"]] = {"entity_id": s["entity_id"], "state": s["state"], "attributes": at, **{k: s.get(k) for k in ("last_changed", "last_updated", "last_reported")}}
        old = {} if a.get("full") else self.sent
        self.sent = now
        return {"set": [s for i, s in now.items() if old.get(i) != s], "del": [i for i in old if i not in now]}

    # ---------- devices: what is online, and asking them to answer
    def z_changed(self):
        """A device came or went: tell HA Manager within two seconds, once for all of them."""
        self.list = (0.0, self.list[1])
        if not self.ztell:
            self.ztell = asyncio.get_running_loop().call_later(2, self.z_tell)

    def z_tell(self):
        self.ztell = None
        self.task(self.push("dev", {}))

    def task(self, co):
        t = asyncio.create_task(co)
        self.busy.add(t)
        t.add_done_callback(self.busy.discard)
        return t

    async def op_z2m(self, a):
        """What Zigbee2MQTT says. Only the differences, like the states."""
        v = self.z.view()
        if v is None:
            return None
        old = {} if a.get("full") else self.zsent
        near = lambda x, y: y and x["a"] == y["a"] and x["b"] == y["b"] and x["up"] == y["up"] and bool(x["t"]) == bool(y["t"]) and (x["t"] or 0) - (y["t"] or 0) < 60  # noqa: E731
        new = {i: x for i, x in v["devs"].items() if not near(x, old.get(i))}
        gone = [i for i in old if i not in v["devs"]]
        self.zsent = {**{i: x for i, x in old.items() if i in v["devs"]}, **new}
        return {**v, "devs": new, "gone": gone}

    async def devs(self, age=20):
        """The same list HA Manager shows, worked out here for the page of the home."""
        if time.time() - self.list[0] < age:
            return self.list[1]
        now = datetime.now(timezone.utc)
        st, ents, devs, areas, entries = await asyncio.gather(self.ha.call("get_states", 60), *(self.ha.call(k) for k in ("config/entity_registry/list", "config/device_registry/list", "config/area_registry/list", "config_entries/get")))
        started = min((ts(s["last_changed"]) for s in st), default=now)
        out, keep = devices(st, ents, devs, areas, entries, self.dkeep, now, self.z.view(), started)
        if {i: x["since"] for i, x in keep.items()} != {i: x.get("since") for i, x in self.dkeep.items()}:
            store("devices.json", keep)
        self.dkeep, self.list = keep, (time.time(), out)
        return out

    async def op_check(self, a):
        """Ask devices to answer now. Sleeping devices cannot be asked: they speak when someone presses their button."""
        if self.chk["run"] and time.time() - self.chk["t"] < 120:
            raise Failed("Já está a decorrer uma verificação", "changed")
        ids = a.get("ids")
        ds = [d for d in await self.devs(0) if ids is None or d["id"] in ids]
        if not ds:
            raise Failed("Este equipamento já não existe", "gone")
        res, ask = {}, []
        for d in ds:
            z = self.z.devs.get(d["ieee"]) if d["ieee"] else None
            if d["sys"]:
                res[d["id"]] = "sys"
            elif z and (z["bat"] or not z["ask"]):
                res[d["id"]] = "wake" if d["s"] == "off" else "sleep"
            else:
                res[d["id"]] = "run"
                ask.append((d, z))
        self.chk = {"run": bool(ask), "t": time.time(), "res": res}
        await self.push("chk", {"res": res, "run": bool(ask), "all": ids is None})
        if ask:
            self.task(self.check(ask))
        return {"n": len(ask), "wake": sum(x == "wake" for x in res.values())}

    async def check(self, ask):
        me = self.chk

        async def one(d, z, wait):
            await asyncio.sleep(wait)
            if z:
                ok = await self.z.ask(d["ieee"])
            else:
                e = d["ents"][0]
                try:
                    await self.ha.service("homeassistant", "update_entity", {}, {"entity_id": e}, wait=15)
                except Failed:
                    pass
                ok = None
            me["res"][d["id"]] = "ok" if ok else "no" if ok is False else "read"
            if len(ask) < 40 or ok is False:
                await self.push("chk", {"res": {d["id"]: me["res"][d["id"]]}, "run": True})
        try:
            # one request every quarter of a second: a Zigbee network is slow and shared
            await asyncio.gather(*(one(d, z, n * 0.25) for n, (d, z) in enumerate(ask)))
            await asyncio.sleep(1)
            now = {d["id"]: d["s"] for d in await self.devs(0)}
            for i, x in list(me["res"].items()):
                if x == "read":
                    me["res"][i] = "ok" if now.get(i) == "ok" else "no"
        except Failed as e:
            log.info("Verificação incompleta: %s", e)
        finally:
            me["run"] = False
            await self.push("chk", {"res": me["res"], "run": False})
            log.info("Equipamentos verificados: %s responderam, %s não", list(me["res"].values()).count("ok"), list(me["res"].values()).count("no"))

    async def op_svc(self, a):
        d, s, data, target = str(a["d"]), str(a["s"]), a.get("data") or {}, a.get("target") or {}
        wait = min(float(a.get("wait") or 60), 1900)
        if (d, s) in SERVICES:
            if d == "update" and not re.fullmatch(r"update\.[a-z0-9_]+", str(target.get("entity_id", ""))):
                raise Failed("Comando não permitido")
            return await self.ha.service(d, s, data if d == "update" else {}, target if d == "update" else None, wait)
        if d == "automation" and s in ("turn_on", "turn_off", "trigger") and AUTO.match(str(target.get("entity_id", ""))):
            self.need("remote")
            return await self.ha.service(d, s, {"skip_condition": True} if s == "trigger" else {}, {"entity_id": target["entity_id"]}, wait)
        log.warning("Serviço recusado: %s.%s", d[:40], s[:40])
        raise Failed("Comando não permitido")

    async def op_sup(self, a):
        me, path = str(a["m"]).upper(), str(a["path"])
        if me == "GET" and path in SUP_READ or me == "POST" and path in SUP_POST:
            r = await self.ha.sup(me, path, None if me == "GET" else {}, min(float(a.get("wait") or 30), 1200))
            if path == "/addons":
                return {"addons": [{k: x.get(k) for k in ("slug", "name", "version", "version_latest", "state", "boot")} for x in r["addons"]]}
            return r
        raise Failed("Comando não permitido")

    async def op_rest(self, a):
        me, path = str(a["m"]).upper(), str(a["path"])
        if me == "POST" and path == "/api/config/core/check_config":
            return await self.ha.core("POST", path, timeout=120)
        if AUTO_PATH.match(path) and me in ("GET", "POST", "DELETE"):
            if me != "GET":
                self.need("remote")
            return await self.ha.core(me, path, a.get("body") if me == "POST" else None)
        raise Failed("Comando não permitido")

    async def op_ui(self, a):
        i = await self.ha.sup("GET", "/core/info")
        blind = ssl.create_default_context()
        blind.check_hostname, blind.verify_mode = False, ssl.CERT_NONE  # same machine
        try:
            async with self.http.get(f"{'https' if i.get('ssl') else 'http'}://{HA_HOST}:{i.get('port') or 8123}/manifest.json", ssl=blind, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=15)) as r:
                return r.status == 200
        except (aiohttp.ClientError, OSError, TimeoutError):
            return False

    async def op_load(self, a):
        x = self.load[-12:]
        return {"cpu": round(sum(v[0] for v in x) / len(x), 1), "ram": round(sum(v[1] for v in x) / len(x), 1)} if x else None

    async def op_backup_send(self, a):
        slug, tok, sha, n = str(a["id"]), str(a["token"]), hashlib.sha256(), 0
        if not re.fullmatch(r"[\w-]{1,80}", slug) or not re.fullmatch(r"[\w-]{20,80}", tok):
            raise Failed("Pedido inválido")
        long = aiohttp.ClientTimeout(total=None, sock_read=900, sock_connect=30)
        async with self.ha.http.get(f"{SUP}/backups/{slug}/download", timeout=long) as src:
            if src.status != 200:
                raise Failed("A cópia já não existe no servidor")

            async def body():
                nonlocal n
                async for chunk in src.content.iter_chunked(262144):
                    sha.update(chunk)
                    n += len(chunk)
                    yield chunk
            try:
                async with self.http.put(f"{self.st['url']}/agent/files/{tok}", data=body(), ssl=ssl.create_default_context(cadata=self.st["ca"]), timeout=long) as r:
                    if r.status != 200:
                        raise Failed(f"O HA Manager recusou o ficheiro ({r.status})")
            except (aiohttp.ClientError, OSError, TimeoutError) as e:
                raise Failed("A ligação caiu durante o envio da cópia", "disconnected") from e
        return {"sha256": sha.hexdigest(), "size": n}

    async def op_net(self, a):
        """Try to reach what should be closed. A refusal also means the network let us through."""
        async def through(ip, port):
            try:
                _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 4)
                w.close()
                return True
            except ConnectionRefusedError:
                return True
            except (OSError, TimeoutError):
                return False
        host = self.st["url"][8:].rsplit(":", 1)[0]
        ports = [int(p) for p in a["ports"]][:12]
        peers = [str(p) for p in a["peers"] if in_net(p) and p != netbird_ip()][:3]
        async def page():
            """The sign-in page of HA Manager must not open from a home."""
            try:
                async with self.http.get(self.st["url"] + "/", ssl=ssl.create_default_context(cadata=self.st["ca"]), allow_redirects=False, timeout=aiohttp.ClientTimeout(total=10)) as q:
                    return q.status != 403
            except (aiohttp.ClientError, OSError, TimeoutError):
                return False
        login = await page()
        r = await asyncio.gather(*(through(host, p) for p in ports), *(through(p, q) for p in peers for q in (8123, PORT_HA)))
        return {"open": [p for p, x in zip(ports, r) if x], "peers": any(r[len(ports):]), "tried": len(peers), "login": login}

    # ---------- people of the home
    async def eligible(self):
        """Real people with an active account. Never us, a temporary account or an NC Inovar account."""
        us = [u for u in await self.ha.call("config/auth/list") if u["is_active"] and not u["system_generated"] and u["id"] != self.me and u["name"] and not u["name"].lower().startswith("nc inovar")]
        self.adm = {u["id"] for u in us if "system-admin" in u["group_ids"]}
        self.names = {u["id"]: u["name"] for u in us}
        if not self.owners():
            # first time, or the only Owner lost the account: who already accepts requests and administers this Home Assistant, or its first user
            who = [i for i in self.st["who"] if i in self.adm] or [u["id"] for u in us if u.get("is_owner") and u["id"] in self.adm] or sorted(self.adm)[:1]
            if who:
                self.st["own"] = who
                self.save()
        return self.names

    def owners(self):
        """An Owner needs an administrator account in Home Assistant, now and not only when chosen."""
        return [i for i in self.st.get("own", []) if i in self.adm]

    def may(self):
        """Who accepts requests: whoever was chosen, and every Owner once somebody was chosen."""
        return list(dict.fromkeys(self.st["who"] + (self.owners() if self.st["who"] else [])))

    def role(self, uid):
        return OWNER if uid in self.owners() else RESIDENT

    async def phones(self):
        """user id -> notify services of the phones linked to that person."""
        svc = set((await self.ha.call("get_services")).get("notify", {}))
        dev = {d["id"]: d for d in await self.ha.call("config/device_registry/list")}
        ent = {e["entity_id"]: e.get("device_id") for e in await self.ha.call("config/entity_registry/list") if e["entity_id"].startswith("device_tracker.")}
        out, people = {}, await self.ha.call("person/list")
        for p in people.get("storage", []) + people.get("config", []):
            for t in p.get("device_trackers") or []:
                d = dev.get(ent.get(t)) or {}
                name = "mobile_app_" + re.sub(r"[^a-z0-9]+", "_", (d.get("name") or t.split(".", 1)[1]).lower()).strip("_")
                hit = name if name in svc else "mobile_app_" + t.split(".", 1)[1]
                if hit in svc and p.get("user_id"):
                    out.setdefault(p["user_id"], []).append(hit)
        return out

    async def people(self):
        try:
            el, ph = await self.eligible(), await self.phones()
        except Failed:
            return
        gone = [i for i in self.st["who"] if i not in el]
        if gone:
            self.st["who"] = [i for i in self.st["who"] if i in el]
            self.save()
        await self.push("people", {"people": [{"id": i, "name": n, "phone": bool(ph.get(i)), "adm": i in self.adm} for i, n in el.items()], "who": self.may(), "own": self.owners(), "pre": self.pre_now(), "ai": self.ai_now()})

    async def op_who(self, a):
        """Roles chosen in HA Manager. The people of the home are told."""
        el, new = await self.eligible(), list(dict.fromkeys(str(i) for i in a["ids"]))
        own = list(dict.fromkeys(str(i) for i in a["own"])) if a.get("own") else [i for i in self.owners() if i in new] or self.owners()
        if not new or any(i not in el for i in new + own):
            raise Failed("Escolha só pessoas da casa")
        if any(i not in self.adm for i in own):
            raise Failed("Um Dono precisa de uma conta de administrador no Home Assistant")
        if not own:
            raise Failed("Tem de ficar pelo menos um Dono")
        old, was = self.may(), self.owners()
        await self.roles(own, new)
        if old and (set(old) != set(self.may()) or set(was) != set(own)):
            await self.tell("Quem pode aceitar pedidos mudou", "A NC Inovar alterou os papéis nesta casa. Donos: " + ", ".join(el[i] for i in own) + ". Podem aceitar pedidos: " + ", ".join(el[i] for i in self.may()) + ".", sorted(set(old) | set(self.may())))
        await self.people()
        return {}

    async def roles(self, own, who):
        self.st["own"], self.st["who"] = own, list(dict.fromkeys([*own, *who]))
        if self.st.get("pre") and self.st["pre"]["uid"] not in self.may():
            self.st.pop("pre")
        ai = self.st.get("ai")
        if ai and ai["uid"] not in self.may():
            self.st.pop("ai")
        elif ai and ai.get("w") and ai["w"]["uid"] not in own:
            ai.pop("w")
        self.save()

    def pre_now(self):
        p = self.st.get("pre")
        if p and p["until"] <= time.time():
            self.st.pop("pre")
            self.save()
            p = None
        return p and {**{k: p[k] for k in ("by", "until", "max", "days")}, "save": bool(p.get("save"))}

    def ai_now(self):
        """Did somebody of the home agree that an AI assistant may read it? HA Manager follows what is written here."""
        a = self.st.get("ai")
        if a and a["until"] <= time.time():
            self.st.pop("ai")
            self.save()
            a = None
        w = a and a.get("w")
        if w and w["until"] <= time.time():
            a.pop("w")
            self.save()
            w = None
        return a and {**{k: a[k] for k in ("by", "until", "days")}, "w": w and {k: w[k] for k in ("by", "until", "days")}}

    def write(self):
        """Is Claude allowed to act in this home, right now?"""
        a = self.ai_now()
        if not a or not a["w"]:
            raise Failed("O Dono desta casa não autorizou o Claude a escrever", "read")

    async def tell(self, title, body, who=None, actions=None, nid="nc_inovar"):
        try:
            await self.ha.service("persistent_notification", "create", {"notification_id": nid, "title": title, "message": body})
            ph = await self.phones()
        except Failed as e:
            log.warning("Aviso não entregue: %s", e)
            return
        await self.phone(ph, who or self.may(), title, body, actions, nid)

    async def phone(self, ph, who, title, body, actions=None, nid="nc_inovar", url=None):
        for i in who:
            for p in ph.get(i, []):
                try:
                    await self.ha.service("notify", p, {"title": title, "message": body, "data": {"tag": nid, "ttl": 0, "priority": "high", **({"actions": actions} if actions else {}), **({"url": url, "clickAction": url} if url else {})}})
                except Failed as e:
                    log.warning("Aviso não entregue a %s: %s", p, e)

    async def op_mk_accept(self, _):
        """The Marketplace only updates for a user who accepted its warning. The administrator read it in HA Manager."""
        if not (await self.ha.call("marketplace/info"))["warning_accepted"]:
            await self.ha.call("marketplace/warning/accept")
            log.info("Aviso do Marketplace aceite pelo administrador do HA Manager")
        return {}

    async def op_told(self, a):
        """Fixed texts only: HA Manager cannot write whatever it likes on the client's screen."""
        if a["what"] == "backup":
            await self.ha.service("persistent_notification", "create", {"notification_id": "nc_inovar_copia", "title": "Cópia de segurança feita pela NC Inovar", "message": f"{str(a['why'])[:200]}. A cópia encriptada e a chave ficaram guardadas no servidor da NC Inovar."})
        return {}

    async def hush(self):
        try:
            await self.ha.service("persistent_notification", "dismiss", {"notification_id": "nc_inovar"})
        except Failed:
            pass

    # ---------- talking to NC Inovar. HA Manager keeps the cases; here is a copy, to read them without a connection
    async def op_support(self, a):
        cut = lambda m: {"id": str(m["id"])[:40], "k": m["k"] if m["k"] in ("c", "n", "e") else "e", "by": str(m.get("by") or "")[:100], "uid": m.get("uid") and str(m["uid"])[:40], "t": float(m["t"]), "rd": bool(m.get("rd")), "x": {i: str(m["x"][i])[:2000] for i in ("pt", "en")} if isinstance(m["x"], dict) else str(m["x"])[:2000]}  # noqa: E731
        v, c = a["view"], a["view"].get("case")
        self.talk["view"] = {"days": int(v["days"]), "case": c and {"n": int(c["n"]), "st": str(c["st"])[:10], "by": c.get("by") and str(c["by"])[:100], "ms": [cut(m) for m in c["ms"][-300:]]},
                             "past": [{"n": int(x["n"]), "t": float(x["t"]), "s": str(x["s"])[:200], "r": {i: str(x["r"][i])[:1000] for i in ("pt", "en")}, "rec": bool(x.get("rec")), "ms": [cut(m) for m in x["ms"][-300:]]} for x in v["past"][:60]]}
        have = {m["id"] for x in [self.talk["view"]["case"], *self.talk["view"]["past"]] if x for m in x["ms"]}
        self.talk["pend"] = [m for m in self.talk["pend"] if m["id"] not in have]
        store("support.json", self.talk)
        y = a.get("say")
        if y:
            now = time.time()
            who = {m["uid"] for m in (self.talk["view"]["case"] or (self.talk["view"]["past"] or [{"ms": []}])[0])["ms"] if m.get("uid")} or set(self.may())
            who = [i for i in who if now - self.here.get(i, 0) > 8]  # not those reading the page at this moment
            try:
                await self.phone(await self.phones(), who, f"NC Inovar: {str(y['by'])[:60]}", str(y["x"])[:300], None, "nc_inovar_chat", f"/{self.slug or ''}")
            except Failed:
                pass
        return {}

    async def say(self, uid, name, text):
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", str(text)).strip()[:1000]
        q = self.wrote[uid] = [t for t in self.wrote.get(uid, []) if time.time() - t < 60]
        if not text or len(self.talk["pend"]) >= 60:
            raise Failed("Escreva uma mensagem" if not text else "Há demasiadas mensagens à espera da ligação")
        if len(q) >= 15:
            raise Failed("Está a enviar mensagens muito depressa. Espere um minuto.")
        q.append(time.time())
        m = {"id": secrets.token_hex(12), "uid": uid, "by": name, "x": text, "t": time.time()}
        self.talk["pend"].append(m)
        store("support.json", self.talk)
        await self.event("msg", id=m["id"], uid=uid, who=name, x=text)

    # ---------- what can be installed, and installing and deleting
    async def op_cfg(self, a):
        """What NC Inovar recommends, shown first."""
        self.st["rec"] = {k: [str(i)[:120] for i in (a["rec"].get(k) or [])[:60]] for k in ("apps", "mkt", "int")}
        self.save()
        return {}

    async def kept(self, k, age, make):
        t, v = self.lists.get(k, (0, None))
        if v is None or time.time() - t > age:
            v = await make()
            self.lists[k] = (time.time(), v)
        return v

    async def items(self, ty):
        if ty == "apps":
            return await self.kept("apps", 240, self.app_items)
        if ty == "mkt":
            return await self.kept("mkt", 180, self.mkt_items)
        if ty == "int":
            return await self.kept("int", 60, self.int_items)
        raise Failed("Pedido inválido")

    async def on_int(self):
        """Config entries and number of devices, by integration."""
        ent, dev = {}, {}
        for e in await self.ha.call("config_entries/get"):
            if e["source"] not in ("system", "ignore"):
                ent.setdefault(e["domain"], []).append(e["entry_id"])
        dom = {i: d for d, l in ent.items() for i in l}
        for d in await self.ha.call("config/device_registry/list"):
            if d.get("entry_type") != "service":
                for k in {dom[i] for i in d["config_entries"] if i in dom}:
                    dev[k] = dev.get(k, 0) + 1
        return ent, dev

    async def app_items(self):
        have = (await self.ha.sup("GET", "/addons"))["addons"]
        out = catalog.apps(await self.ha.sup("GET", "/store", timeout=120), have)
        _, dev = await self.on_int()
        state = {x["slug"]: x.get("state") for x in have}
        for x in out:
            k = catalog.key(x["n"])
            x["on"] = state.get(x["id"]) == "started"
            x["lock"] = x["in"] and (x["id"] == self.slug or x["id"].endswith("nc_inovar_agent") or "netbird" in k)
            n = dev.get("mqtt", 0) if "mosquitto" in k or "zigbee2mqtt" in k else 0
            if x["in"] and n:
                x["dep"] = T(f"Os {n} equipamentos ligados por ela deixam de funcionar no Home Assistant.", f"The {n} devices connected through it stop working in Home Assistant.")
        return out

    async def mkt_items(self):
        if "marketplace" not in (await self.ha.call("get_config"))["components"]:
            return None
        out = catalog.market(await self.ha.call("marketplace/repositories/list", 60))
        ent, dev = await self.on_int()
        for x in out:
            if not x["in"]:
                continue
            if x["cat"] == "ext" and x["dom"] in ent:
                n = dev.get(x["dom"], 0)
                x["dep"] = T(f"Esta integração está em uso. {f'Os {n} equipamentos dela deixam' if n else 'O que ela faz deixa'} de funcionar.", f"This integration is in use. {f'Its {n} devices stop' if n else 'What it does stops'} working.")
            elif x["cat"] == "pai":
                x["dep"] = T("Os cartões do painel que a usam aparecem com erro.", "The dashboard cards that use it show an error.")
        return out

    async def int_items(self):
        ent, dev = await self.on_int()
        out = catalog.integrations(await self.ha.call("integration/descriptions"), ent, dev)
        for x in out:
            if x["in"]:
                if x["id"] == "mobile_app":
                    x["dep"] = T("Os telemóveis deixam de receber avisos e pedidos.", "Phones stop receiving notifications and requests.")
                elif x["nd"]:
                    x["dep"] = T(f"{x['nd']} equipamentos desta integração deixam de aparecer no Home Assistant." if x["nd"] > 1 else "O equipamento desta integração deixa de aparecer no Home Assistant.", f"{x['nd']} devices of this integration disappear from Home Assistant." if x["nd"] > 1 else "The device of this integration disappears from Home Assistant.")
        return out

    async def one(self, ty, i):
        x = next((x for x in await self.items(ty) or [] if x["id"] == i), None)
        if not x:
            raise Failed("Já não existe na lista desta casa. Actualize a lista.", "gone")
        return x

    def fits(self, k, x):
        if k == "inst" and (x["in"] or not x["ok"]):
            raise Failed(f"“{x['n']}” já está instalado" if x["in"] else f"“{x['n']}” não funciona neste servidor", "changed")
        if k == "del" and (not x["in"] or x.get("lock")):
            raise Failed(f"“{x['n']}” já não está instalado" if not x["in"] else f"“{x['n']}” está protegida: é a ligação à NC Inovar", "changed")

    async def op_cat(self, a):  # also used by the page of the home
        """One page of what can be installed in this home."""
        ty = str(a["ty"])
        if a.get("reload"):
            self.lists.pop(ty, None)
            if ty == "apps":
                try:
                    await self.ha.sup("POST", "/store/reload", {}, 300)
                except Failed as e:
                    log.info("A lista de apps não foi actualizada: %s", e)
        x = await self.items(ty)
        rec = (self.st.get("rec") or {}).get(ty, [])
        if x and a.get("src"):
            x = [i for i in x if i["src"] == a["src"]]
        d = {"none": True} if x is None else catalog.pick(x, ty, rec, str(a.get("find") or "")[:60], str(a.get("cat") or ""), "any" if a.get("src") and str(a.get("st") or "all") == "all" else str(a.get("st") or "all"), max(0, int(a.get("off") or 0)), min(max(int(a.get("lim") or 12), 1), 100))
        return {**d, "job": self.job, "last": self.last, "rst": self.st.get("rst") or []}

    async def op_job(self, a):
        """Install or delete from HA Manager. Only in a session that a person of the home accepted for this visit."""
        self.need("remote")
        if self.s.get("auto"):
            raise Failed("Esta sessão foi pré-autorizada. Instalar e apagar precisa de uma sessão aceite por uma pessoa, ou do pedido ao Dono.", "session")
        x = await self.one(str(a["ty"]), str(a["it"]))
        self.fits(str(a["k"]), x)
        if a["ty"] == "int" and a["k"] == "inst":
            raise Failed("As integrações juntam-se na página do Home Assistant")
        self.begin({"jid": str(a["jid"])[:60], "k": str(a["k"]), "ty": str(a["ty"]), "it": x["id"], "n": x["n"], "who": str(a["who"])[:100], "role": {k: str((a.get("role") or {}).get(k) or "")[:60] for k in ("pt", "en")}, "by": self.s["by"], "home": False})
        return {}

    STEPS = {("inst", "apps"): 3, ("inst", "mkt"): 2, ("del", "apps"): 3, ("del", "mkt"): 3, ("del", "int"): 3}

    def begin(self, j):
        if self.job:
            raise Failed(f"Espere que “{self.job['n']}” acabe", "busy")
        self.job = {**j, "i": 0, "of": self.STEPS[(j["k"], j["ty"])]}
        self.last = None
        self.task(self.run_job(self.job))

    async def step(self, i):
        self.job["i"] = i
        await self.push("job", self.job)

    async def run_job(self, j):
        ok, err, warn = True, None, None
        log.info("%s “%s”, pedido por %s", "A instalar" if j["k"] == "inst" else "A apagar", j["n"], j["who"])
        try:
            await self.step(0)
            if j["k"] == "inst":
                warn = await (self.inst_app if j["ty"] == "apps" else self.inst_mkt)(j)
            else:
                await self.spare(j)
                await self.step(1)
                await self.drop(j)
                await self.step(2)
                for _ in range(30):
                    if self.ha.ready.is_set() and (await self.ha.call("get_config")).get("state") == "RUNNING":
                        break
                    await asyncio.sleep(2)
        except Failed as e:
            ok, err = False, str(e)[:300]
        except Exception as e:  # noqa: BLE001
            log.exception("O trabalho falhou")
            ok, err = False, f"Erro no agente ({type(e).__name__})"
        self.job, self.lists = None, {}
        self.last = {**j, "ok": ok, "err": err, "warn": warn, "t": time.time()}
        if ok:
            v = {"inst": ("Instalou", "Installed"), "del": ("Apagou", "Deleted")}[j["k"]]
            self.past(j["who"], j["role"], f"{v[0]} {j['n']}", f"{v[1]} {j['n']}")
        else:
            log.warning("“%s”: %s", j["n"], err)
        await self.event("app", job=self.last)
        await self.push("job", {})

    async def spare(self, j):
        """A copy before deleting: the settings of Home Assistant and, for an app, its data. Stays in this server."""
        name = f"NC Inovar, antes de apagar {j['n']}"[:90]
        try:
            pw = (await self.ha.call("backup/config/info"))["config"]["create_backup"].get("password")
        except Failed:
            pw = None
        try:
            await self.ha.sup("POST", "/backups/new/partial", {"name": name, "homeassistant": True, "homeassistant_exclude_database": True, **({"addons": [j["it"]]} if j["ty"] == "apps" else {}), **({"password": pw} if pw else {})}, 3600)
            mine = sorted((b for b in (await self.ha.sup("GET", "/backups"))["backups"] if str(b.get("name", "")).startswith("NC Inovar, antes de apagar ")), key=lambda b: str(b.get("date")), reverse=True)
            for b in mine[5:]:
                await self.ha.sup("DELETE", f"/backups/{b['slug']}")
        except Failed as e:
            raise Failed(f"A cópia de segurança falhou, por isso nada foi apagado. {e}") from e

    async def inst_app(self, j):
        await self.ha.sup("POST", f"/store/addons/{j['it']}/install", {}, 3600)
        await self.step(1)
        try:
            await self.ha.sup("POST", f"/addons/{j['it']}/start", {}, 600)
        except Failed as e:
            log.info("%s não arrancou: %s", j["n"], e)
        await self.step(2)
        for _ in range(20):
            if (await self.ha.sup("GET", f"/addons/{j['it']}/info")).get("state") == "started":
                return None
            await asyncio.sleep(1.5)
        return T("Ficou instalada, mas ainda não arrancou. Falta configurá-la no Home Assistant.", "It is installed, but it has not started yet. It still has to be set up in Home Assistant.")

    async def inst_mkt(self, j):
        if not (await self.ha.call("marketplace/info"))["warning_accepted"]:
            await self.ha.call("marketplace/warning/accept")
        await self.ha.call("marketplace/repository/install", 900, repository=j["it"])
        self.lists = {}
        await self.step(1)
        x = await self.one("mkt", j["it"])
        if not x["in"]:
            raise Failed("O Marketplace não confirmou a instalação")
        if x["rs"]:
            self.st["rst"] = [*[n for n in self.st.get("rst") or [] if n != j["n"]], j["n"]]
            self.save()
        return None

    async def drop(self, j):
        if j["ty"] == "apps":
            await self.ha.sup("POST", f"/addons/{j['it']}/uninstall", {}, 900)
            return
        dom = j["it"] if j["ty"] == "int" else (await self.one("mkt", j["it"])).get("dom")
        for e in (await self.on_int())[0].get(dom, []) if dom else []:
            await self.ha.core("DELETE", f"/api/config/config_entries/entry/{e}", timeout=120)
        if j["ty"] == "mkt":
            await self.ha.call("marketplace/repository/uninstall", 300, repository=j["it"])

    async def restart(self, who, role):
        c = await self.ha.core("POST", "/api/config/core/check_config", timeout=120)
        if c.get("result") != "valid":
            raise Failed("A configuração tem erros e o Home Assistant não voltaria a arrancar. Fale com a NC Inovar.")
        self.past(who, role, "Reiniciou o Home Assistant", "Restarted Home Assistant")
        await self.event("rst", who=who)
        self.task(self.ha.service("homeassistant", "restart", wait=60))

    # ---------- requests and sessions
    async def op_ask(self, a):
        q = {"id": str(a["id"])[:60], "kind": a["kind"], "subject": str(a["subject"])[:160], "reason": str(a.get("reason") or "")[:200], "who": str(a["who"])[:100], "role": {k: str((a.get("role") or {}).get(k) or "")[:60] for k in ("pt", "en")}, "minutes": int(a["minutes"]), "ip": str(a.get("ip") or ""), "exp": time.time() + min(max(int(a["ttl"]), 60), 7200)}
        k = q["kind"]
        if k not in ("remote", "test", "ai", "save", *BIG) or k == "remote" and not 1 <= q["minutes"] <= 1440:
            raise Failed("Pedido inválido")
        if k == "remote" and (not in_net(q["ip"]) or not netbird_ip()):
            raise Failed("O pedido tem de vir de um computador ligado ao NetBird")
        if k == "save":
            await self.want(q, a)
        if k in ("inst", "del"):
            await self.item(q, a)
        if self.s and k in ("remote", "test"):
            if self.s["id"] == q["id"]:
                return {}
            raise Failed("Já há uma sessão aberta nesta casa")
        if not self.st["who"] or k in BIG and not self.owners():
            raise Failed("Ainda não foi escolhido quem pode aceitar pedidos nesta casa")
        if k == "aiw" and not self.ai_now():
            raise Failed("O cliente tem de autorizar primeiro a leitura")
        w = self.pending
        if w and w["exp"] > time.time() and w["id"] != q["id"] and not (k == w["kind"] == "save" and w["aid"] == q["aid"]):
            raise Failed("Já há um pedido à espera da resposta do cliente", "busy")
        p = self.pre_now()
        if k == "save" and self.s and self.s["kind"] == "remote" and not (self.s.get("auto") and any(f["hard"] for f in q["facts"])):
            await self.take(q, self.s["by"], True)
            return {}
        if k == "save" and p and p["save"] and self.ai_now() and not any(f["hard"] for f in q["facts"]):
            await self.take(q, p["by"], True)
            return {}
        if k == "remote" and p:
            await self.start(q, min(q["minutes"], p["max"]), p["by"], True)
            return {}
        by = f"Pedido por {q['who']}{', ' + q['role']['pt'] if q['role']['pt'] else ''}"
        if k == "ai":
            q["days"] = min(max(int(a["days"]), 1), 90)
            t, b = "Autorizar o assistente de IA (Claude)?", f"A NC Inovar quer usar um assistente de IA para criar automações na sua casa. Ele vê equipamentos, automações e registos. Não vê contactos nem altera nada sozinho. {by}, {q['days']} dias."
        elif k == "aiw":
            q["days"] = min(max(int(a["days"]), 1), 30)
            t, b = "Autorizar o Claude a controlar a casa?", f"Passa a ligar equipamentos e a guardar automações sem perguntar. Nunca destranca, desarma, instala ou apaga. Só um Dono pode aceitar. {by}, {q['days']} dias."
        elif k in ("inst", "del"):
            t, b = f"{'Instalar' if k == 'inst' else 'Apagar'} “{q['subject']}”?", f"{(q['x'] or {}).get('pt') or ''}. {(q['dep'] or {}).get('pt') or ''} Só um Dono pode aceitar. {by}.".strip(" .") + "."
        elif k == "save":
            t, b = ("Nova automação" if q["new"] else "Alterar uma automação"), f"“{q['subject']}”: {'; '.join(q['tell']['pt'])}. {by}."[:600]
        elif k == "test":
            t, b = "Pedido de teste da NC Inovar", "Toque em Aceitar para confirmar que recebe os nossos pedidos. Nada é aberto."
        else:
            t, b = "A NC Inovar pede acesso", f"{q['subject']}. {q['reason']}".strip(" .") + f". {by}, {dur(q['minutes'])}."
        self.pending = q
        # what stops part of the home, or gives control to Claude, is accepted on the page, where everything is explained
        act = [{"action": f"NCI_OK_{q['id']}", "title": "Aceitar", "authenticationRequired": True}, {"action": f"NCI_NO_{q['id']}", "title": "Recusar", "destructive": True}]
        await self.tell(t, b + (" Abra a página NC Inovar para responder." if k in BIG else ""), self.owners() if k in BIG else None, act[k in BIG:])
        return {}

    async def item(self, q, a):
        """An app, extension or integration that NC Inovar asks to install or delete. What is shown comes from the list of this home."""
        x = await self.one(str(a["ty"]), str(a["it"]))
        self.fits(q["kind"], x)
        q |= {"ty": str(a["ty"]), "it": x["id"], "subject": x["n"], "x": x["x"], "src": x["src"], "dep": x.get("dep") if q["kind"] == "del" else None}

    async def want(self, q, a):
        """An automation that somebody at NC Inovar already confirmed. What is shown to the client is worked out here, from the automation itself."""
        q |= {"aid": str(a["aid"]), "new": bool(a["new"]), "cfg": a["cfg"], "before": a.get("before"), "area": a.get("area") and str(a["area"])[:80], "when": {k: str((a.get("when") or {}).get(k) or "")[:300] for k in ("pt", "en")}, "say": str(a.get("say") or "")[:600]}
        if not re.fullmatch(r"[\w-]{1,120}", q["aid"]):
            raise Failed("Pedido inválido")
        try:
            facts = rules.check(q["cfg"])
        except rules.Refused as e:
            raise Failed(str(e)) from e
        q["subject"] = q["cfg"]["alias"].strip()
        st = {s["entity_id"]: s["attributes"] for s in await self.ha.call("get_states", 60)}
        if miss := [e for f in facts for e in f["e"] if e not in st]:
            raise Failed(f"Este equipamento não existe nesta casa: {miss[0]}", "gone")
        q["facts"] = rules.soft_cover(facts, {e: x.get("device_class") for e, x in st.items() if e.startswith("cover.")})
        nm = lambda e: str(st[e].get("friendly_name") or e)  # noqa: E731
        q["tell"] = {"pt": rules.tell(facts, nm), "en": rules.tell(facts, nm, True)}

    async def op_ai_off(self, a):
        """NC Inovar gives the permission back, all of it or only the writing. Only the home can grant it."""
        if a.get("w"):
            if (self.st.get("ai") or {}).pop("w", None):
                self.save()
                await self.people()
        elif self.st.pop("ai", None):
            self.save()
            await self.people()
        return {}

    # ---------- Claude acting at once, in a home whose Owner allowed it
    def note(self, **k):
        d = {"id": secrets.token_hex(8), "t": time.time(), **k}
        self.did = ([d] + self.did)[:100]
        store("did.json", self.did)
        return d

    async def op_act(self, a):
        """Turn something on or off now. The rules are checked here too, and the state before is kept to be able to go back."""
        self.write()
        d, s, es, data = str(a["d"]), str(a["s"]), [str(e) for e in a["e"]], a.get("data") or {}
        st = {x["entity_id"]: x for x in await self.ha.call("get_states", 60)}
        try:
            f = rules.direct(d, s, es, data, {i: x["attributes"] for i, x in st.items()})
        except rules.Refused as e:
            log.warning("Ordem do Claude recusada: %s", e)
            raise Failed(str(e), "hard") from e
        nm = lambda e: str(st[e]["attributes"].get("friendly_name") or e)  # noqa: E731
        was = {e: st[e]["state"] for e in es}
        await self.ha.service(d, s, data, {"entity_id": es}, 30)
        x = {k: rules.tell([f], nm, k == "en")[0] for k in ("pt", "en")}
        back = {e: v for e, v in was.items() if v in ("on", "off") and d in ("light", "switch", "input_boolean", "fan", "automation", "humidifier")}
        n = self.note(k="dev", x={k: v[:1].upper() + v[1:] for k, v in x.items()}, back=back if len(back) == len(es) else None)
        await asyncio.sleep(0.6)
        now = {x["entity_id"]: x["state"] for x in await self.ha.call("get_states", 60)}
        return {"id": n["id"], "x": n["x"], "undo": bool(n["back"]), "now": {e: now.get(e) for e in es}}

    async def op_aisave(self, a):
        """An automation written by Claude, saved without asking each time. What could open the home always needs a person."""
        self.write()
        q = {"id": "", "who": str(a["who"])[:100], "role": None}
        await self.want(q, a)
        st = {x["entity_id"]: x["attributes"] for x in await self.ha.call("get_states", 60)}
        if rules.opens(q["facts"], st):
            raise Failed("Esta automação pode abrir a casa ou mexer no alarme. Tem de ser confirmada por uma pessoa.", "hard")
        async with self.saving:
            ent = await self.save_one(q)
        n = self.note(k="auto", x=T(f"{'Guardou a automação' if q['new'] else 'Alterou a automação'} “{q['subject']}”", f"{'Saved the automation' if q['new'] else 'Changed the automation'} “{q['subject']}”"), aid=q["aid"], before=q["before"], after=q["cfg"])
        return {"id": n["id"], "ent": ent, "x": n["x"], "undo": True}

    async def op_undo(self, a):
        """Put back what was there before Claude. It can only go back, so it needs no session."""
        d = next((d for d in self.did if d["id"] == a["id"]), None)
        if not d or d.get("un") or not (d.get("back") or d["k"] == "auto"):
            raise Failed("Isto já não se pode desfazer", "gone")
        if d["k"] == "dev":
            for v in ("on", "off"):
                if es := [e for e, x in d["back"].items() if x == v]:
                    await self.ha.service("homeassistant", "turn_" + v, {}, {"entity_id": es}, 30)
        else:
            path = f"/api/config/automation/config/{d['aid']}"
            try:
                cur = await self.ha.core("GET", path)
            except Failed as e:
                if e.code != "404":
                    raise
                cur = None
            bare = lambda c: {k: v for k, v in (c or {}).items() if k != "id"}  # noqa: E731
            if cur is None or bare(cur) != bare(d["after"]):
                raise Failed("Esta automação foi alterada depois. Reponha-a no separador Automações.", "changed")
            if d["before"] is None:
                await self.ha.core("DELETE", path)
            else:
                await self.ha.core("POST", path, bare(d["before"]))
        d["un"] = str(a.get("by") or "")[:100] or True
        store("did.json", self.did)
        return {}

    async def take(self, q, name, auto):
        """Accepted: written down first, so that a restart in the middle does not lose it."""
        self.st.setdefault("todo", []).append({**{k: q[k] for k in ("id", "aid", "new", "cfg", "before", "area", "subject", "who", "role")}, "by": name, "auto": auto, "t": time.time()})
        self.save()
        await self.event("taken", id=q["id"], who=name, auto=auto)
        self.task(self.save_all())

    async def save_all(self):
        async with self.saving:
            for x in list(self.st.get("todo", [])):
                try:
                    ent = await self.save_one(x)
                    ok = {"ok": True, "ent": ent}
                except Failed as e:
                    if e.code in ("disconnected", "timeout") and time.time() - x["t"] < 1200:
                        return  # Home Assistant is restarting: tried again on the next turn
                    log.warning("A automação não foi guardada: %s", e)
                    ok = {"ok": False, "err": str(e)[:300], "code": e.code}
                self.st["todo"].remove(x)
                if ok["ok"]:
                    self.past(x["who"], x["role"], f"{x['subject']}, automação {'nova' if x['new'] else 'alterada'}", f"{x['subject']}, {'new automation' if x['new'] else 'automation changed'}")
                self.save()
                await self.event("saved", id=x["id"], who=x["by"], auto=x["auto"], **ok)
                if ok["ok"]:
                    log.info("Automação guardada: %s", x["subject"])
                    await self.tell("Automação guardada" if x["new"] else "Automação alterada", f"“{x['subject']}” já está activa. Pedida por {x['who']}, {'pré-autorizada' if x['auto'] else 'aceite'} por {x['by']}.")

    async def save_one(self, x):
        path = f"/api/config/automation/config/{x['aid']}"
        try:
            cur = await self.ha.core("GET", path)
        except Failed as e:
            if e.code != "404":
                raise
            cur = None
        same = lambda c, d: c is not None and d is not None and {k: v for k, v in c.items() if k != "id"} == {k: v for k, v in d.items() if k != "id"}  # noqa: E731
        if not same(cur, x["cfg"]):
            if x["new"] and cur is not None or not x["new"] and not same(cur, x["before"]):
                raise Failed("Esta automação foi alterada na casa depois da proposta. Peça uma versão nova ao Claude." if cur else "Esta automação já não existe na casa.", "changed")
            r = await self.ha.call("validate_config", triggers=x["cfg"]["triggers"], conditions=x["cfg"].get("conditions", []), actions=x["cfg"]["actions"])
            if bad := [v["error"] for v in r.values() if not v["valid"]]:
                raise Failed("O Home Assistant não aceitou a automação: " + str(bad[0])[:240], "invalid")
            await self.ha.core("POST", path, {k: v for k, v in x["cfg"].items() if k != "id"})
        ent = None
        for _ in range(30):
            ent = next((s for s in await self.ha.call("get_states", 60) if s["entity_id"].startswith("automation.") and str(s["attributes"].get("id")) == x["aid"]), None)
            if ent and ent["state"] != "unavailable":
                break
            await asyncio.sleep(0.4)
        if not ent or ent["state"] == "unavailable":
            if x["before"]:
                await self.ha.core("POST", path, {k: v for k, v in x["before"].items() if k != "id"})
            else:
                await self.ha.core("DELETE", path)
            raise Failed("A automação não arrancou. Ficou tudo como estava.", "invalid")
        if x["new"] and x.get("area"):
            try:
                await self.ha.call("config/entity_registry/update", entity_id=ent["entity_id"], area_id=x["area"])
            except Failed:
                pass
        return ent["entity_id"]

    async def op_cancel(self, a):
        if self.pending and self.pending["id"] == a["id"]:
            self.pending = None
            await self.hush()
        return {}

    async def answer(self, uid, ok, qid=None, minutes=None):
        """uid comes from Home Assistant, never from the page. Returns False if this person may not decide."""
        q = self.pending
        await self.eligible()
        if uid not in (self.owners() if q and q["kind"] in BIG else self.may()):
            log.warning("Resposta ignorada: não veio de uma pessoa autorizada")
            return False
        if not q or qid and q["id"] != qid or q["exp"] < time.time():
            return True
        name = (await self.eligible()).get(uid)
        if not name:
            return False
        self.pending = None
        if q["kind"] == "test":
            await self.hush()
            await self.event("tested" if ok else "declined", id=q["id"], who=name)
        elif ok:
            if q["kind"] == "remote":
                await self.start(q, min(max(int(minutes or q["minutes"]), 1), 1440), name, False)
                return True
            await self.hush()
            if q["kind"] == "ai":
                d = min(max(int(minutes or q["days"]), 1), q["days"])
                self.st["ai"] = {"by": name, "uid": uid, "until": time.time() + d * 86400, "days": d, **({"w": w} if (w := (self.st.get("ai") or {}).get("w")) else {})}
                self.past(name, self.role(uid), f"Autorizou o Claude a ler, {d} dias", f"Authorised Claude to read, {d} days")
                await self.event("ai", id=q["id"], who=name, on=True, days=d)
                await self.people()
            elif q["kind"] == "aiw":
                ai = self.ai_now()
                if not ai:
                    await self.event("declined", id=q["id"], who=name)
                    return True
                d = min(max(int(minutes or q["days"]), 1), q["days"])
                self.st["ai"]["w"] = {"by": name, "uid": uid, "until": min(time.time() + d * 86400, ai["until"]), "days": d}
                self.past(name, self.role(uid), f"Autorizou o Claude a ler e escrever, {d} dias", f"Authorised Claude to read and write, {d} days")
                await self.event("aiw", id=q["id"], who=name, on=True, days=d)
                await self.people()
            elif q["kind"] in ("inst", "del"):
                await self.event("taken", id=q["id"], who=name, auto=False)
                self.begin({"jid": q["id"], "k": q["kind"], "ty": q["ty"], "it": q["it"], "n": q["subject"], "who": q["who"], "role": q["role"], "by": name, "home": False})
            else:
                await self.take(q, name, False)
        else:
            await self.hush()
            await self.event("declined", id=q["id"], who=name)
        return True

    async def start(self, q, minutes, name, auto):
        async with self.lock:
            if self.s:
                return
            now = time.time()
            self.st["ses"] = {**{k: q[k] for k in ("id", "kind", "subject", "who", "role", "ip")}, "auto": auto, "start": now, "end": now + minutes * 60, "minutes": minutes, "by": name}
            self.save()
            log.info("Sessão aceite por %s, %s", name, dur(minutes))
            await self.event("active", id=q["id"], who=name, auto=auto, minutes=minutes, start=now, end=now + minutes * 60)
        self.kick.set()
        self.task(self.open_remote())

    async def tell_open(self):
        s = self.s
        if s:
            await self.tell("Sessão da NC Inovar aberta", f"{s['subject']}. Termina às {time.strftime('%H:%M', time.localtime(s['end']))}. Pode terminá-la antes na página NC Inovar.")

    async def open_remote(self):
        s = self.s
        try:
            user, pw = "nc-" + secrets.token_hex(4), secrets.token_urlsafe(15)
            u = (await self.ha.call("config/auth/create", name=TMP, group_ids=["system-admin"], local_only=False))["user"]
            s["tmp"] = u["id"]
            self.save()
            await self.ha.call("config/auth_provider/homeassistant/create", user_id=u["id"], username=user, password=pw)
            i = await self.ha.sup("GET", "/core/info")
            await self.doors["remote"].open(s["end"], s["ip"], int(i.get("port") or 8123))
            s["port"], s["ssl"] = int(i.get("port") or 8123), bool(i.get("ssl"))
            self.save()
            await self.event("ready", id=s["id"], user=user, pw=pw, url=f"{'https' if s['ssl'] else 'http'}://{netbird_ip()}:{PORT_HA}")
            await self.tell_open()
        except (Failed, OSError) as e:
            log.error("A sessão não abriu: %s", e)
            await self.finish(T(f"por um erro: {e}", f"because of an error: {e}"))

    async def finish(self, why):
        """Close first, then clean. What cannot be cleaned now is tried again until it works."""
        async with self.lock:
            s = self.s
            if not s:
                return
            for d in self.doors.values():
                await d.close()
            self.st.pop("ses")
            self.st.setdefault("clean", []).append({"id": s["id"], "tmp": s.get("tmp"), "mcp": s["kind"] == "claude", "full": s.get("mode") == "full"})
            m = dur(max(1, round((time.time() - s["start"]) / 60)))
            self.past(s["who"], s.get("role"), f"{s['subject']}, {m}", f"{s['subject']}, {m}")
            log.info("Sessão terminada %s", why["pt"])
            await self.event("ended", id=s["id"], why=why)
        await self.clean()
        await self.tell("Sessão da NC Inovar terminada", f"{s['subject']}. O acesso foi fechado.")

    async def op_end(self, a):
        if self.s and self.s["id"] == a["id"]:
            await self.finish({k: str(a["why"][k])[:200] for k in ("pt", "en")})
        return {}

    async def clean(self):
        for c in list(self.st.get("clean", [])):
            try:
                if c.get("tmp"):
                    try:
                        await self.ha.call("config/auth/delete", user_id=c["tmp"])
                    except Failed as e:
                        if e.code != "not_found":
                            raise
                if c["mcp"]:  # left by version 1.2.0
                    await self.mcp_stop()
                    if c["full"]:
                        await self.review(c["id"])
            except Failed as e:
                log.warning("Limpeza por terminar, tento de novo: %s", e)
                return
            self.st["clean"].remove(c)
            self.save()
            await self.event("clean", id=c["id"])

    # ---------- left by version 1.2.0, which could start HA-MCP for a session
    async def mcp_app(self):
        for x in (await self.ha.sup("GET", "/addons"))["addons"]:
            if x["slug"].endswith("ha_mcp") or x.get("name") == "Home Assistant MCP Server":
                return x
        return None

    async def mcp_stop(self):
        x = await self.mcp_app()
        if x and x.get("state") == "started":
            await self.ha.sup("POST", f"/addons/{x['slug']}/stop", {}, 120)

    # ---------- what Claude changed in a session of version 1.2.0
    async def all_autos(self):
        out = {}
        for x in await self.ha.call("get_states", 60):
            i = x["attributes"].get("id")
            if x["entity_id"].startswith("automation.") and i and x["state"] != "unavailable":
                try:
                    out[str(i)] = await self.ha.core("GET", f"/api/config/automation/config/{i}")
                except Failed as e:
                    if e.code != "404":  # kept in another YAML file: cannot be changed from outside
                        raise
        return out

    async def review(self, sid):
        base = load("base.json", None)
        if base is None:
            return
        now = await self.all_autos()
        it = [{"aid": i, "k": "ch" if i in base and i in now else "new" if i in now else "del", "name": (now.get(i) or base.get(i)).get("alias") or i, "before": base.get(i), "after": now.get(i)} for i in {**base, **now} if base.get(i) != now.get(i)]
        store("review.json", {"id": sid, "items": it})
        (DATA / "base.json").unlink(missing_ok=True)
        await self.event("review", id=sid, items=it)

    async def op_review(self, a):
        """Keep a change, or put back exactly what was there before the session. Needs no session: it can only go back."""
        r = load("review.json", {"items": []})
        x = next((x for x in r["items"] if x["aid"] == a["aid"]), None)
        if not x:
            raise Failed("Esta alteração já foi tratada", "gone")
        if not a["keep"]:
            path = f"/api/config/automation/config/{x['aid']}"
            try:
                cur = await self.ha.core("GET", path)
            except Failed as e:
                if e.code != "404":
                    raise
                cur = None
            if cur != x["after"]:
                raise Failed("Esta automação foi alterada depois da sessão. Reponha-a no separador Automações.", "changed")
            if x["before"] is None:
                await self.ha.core("DELETE", path)
            else:
                await self.ha.core("POST", path, {k: v for k, v in x["before"].items() if k != "id"})
        r["items"].remove(x)
        store("review.json", r)
        return {}

    # ---------- always watching
    async def on_core(self, up):
        await self.push("core", {"up": up, "ver": self.ha.version})
        if not up:
            self.load, self.z.on = [], False
            return
        try:
            self.me = (await self.ha.call("auth/current_user"))["id"]
            self.ha.name = (await self.ha.call("get_config")).get("location_name") or ""
            self.slug = self.slug or str((await self.ha.sup("GET", "/addons/self/info")).get("slug") or "")
        except Failed:
            return
        self.lists = {}
        if self.st.pop("rst", None):
            self.save()
        try:
            await self.ha.subscribe(lambda e: self.load.append((e["cpu_percent"], e["memory_used_percent"])) or self.load.__delitem__(slice(0, -12)), "hardware/subscribe_system_status")
        except Failed:
            pass

        def phone(ev):
            act = str((ev.get("data") or {}).get("action", ""))
            if act.startswith(("NCI_OK_", "NCI_NO_")):
                t = asyncio.create_task(self.answer((ev.get("context") or {}).get("user_id"), act[4] == "O", act[7:]))
                self.busy.add(t)
                t.add_done_callback(self.busy.discard)
        await self.ha.subscribe(phone, "subscribe_events", event_type="mobile_app_notification_action")
        await self.people()
        self.kick.set()
        await self.mqtt()

    async def mqtt(self):
        """Tried again until Home Assistant has MQTT ready. A home without it simply has no Zigbee2MQTT."""
        try:
            await self.z.begin()
            log.info("A ler o estado dos equipamentos no Zigbee2MQTT")
        except Failed:
            pass

    async def guard(self):
        """Time limits, reminders and leftovers. Works even when HA Manager is unreachable."""
        s = self.s
        if s:  # the app restarted during a session: open the door again until the agreed time
            try:
                if s["kind"] == "remote" and s.get("port") and time.time() < s["end"]:
                    await self.doors["remote"].open(s["end"], s["ip"], s["port"])
                else:
                    await self.finish(T("porque o agente reiniciou", "because the agent restarted"))
            except (Failed, OSError) as e:
                log.warning("A porta não voltou a abrir: %s", e)
        n = 0
        while True:
            try:
                await self.turn(n)
            except Failed as e:
                log.info("Verificação incompleta: %s", e)
            except Exception:  # noqa: BLE001
                log.exception("Verificação falhou")
            n += 1
            s = self.s
            left = min(TICK, max(0.2, s["end"] - time.time())) if s else TICK
            try:
                await asyncio.wait_for(self.kick.wait(), left)
            except TimeoutError:
                pass
            self.kick.clear()

    async def turn(self, n):
        s, now = self.s, time.time()
        if s and now >= s["end"]:
            await self.finish(T("porque o tempo acabou", "because time ran out"))
        elif s and s["minutes"] >= 480 and not s.get("rem") and s["end"] - now < 3600:
            s["rem"] = True
            self.save()
            await self.tell("Falta uma hora", f"A sessão da NC Inovar termina às {time.strftime('%H:%M', time.localtime(s['end']))}.")
            await self.event("reminded", id=s["id"])
        if self.pending and self.pending["exp"] < now:
            q, self.pending = self.pending, None
            await self.hush()
            await self.event("expired", id=q["id"])
        if self.st.get("pre") and not self.pre_now() or self.st.get("ai") and not self.ai_now():
            await self.people()
        if not self.ha.ready.is_set():
            return
        if self.st.get("clean"):
            await self.clean()
        if self.st.get("todo") and not self.saving.locked():
            self.task(self.save_all())
        if n % 8 == 7 and not self.z.on:
            await self.mqtt()
        if n % 4 == 0:
            await self.people()
            keep = (self.s or {}).get("tmp")
            for u in await self.ha.call("config/auth/list"):
                if u["name"] == TMP and u["id"] != keep and not self.lock.locked() and not (self.s and self.s["kind"] == "remote" and not keep):
                    await self.ha.call("config/auth/delete", user_id=u["id"])
                    log.warning("Conta temporária esquecida apagada")

    # ---------- the page of the home
    def home(self):
        return str(self.ha.name or "")

    async def view(self, uid):
        """Everything the page shows to this person."""
        try:
            await self.eligible()
        except Failed:
            pass
        own, may = uid in self.owners(), uid in self.may()
        q, s, v = self.pending, self.s, self.talk["view"]
        if q and q["exp"] < time.time():
            q = None
        have = {m["id"] for m in (v["case"] or {"ms": []})["ms"]}
        out = {i["id"] for i in self.st["out"] if i["ty"] == "msg"}
        ms = (v["case"] or {"ms": []})["ms"] + [{**m, "k": "c", "rd": False, "wt": m["id"] in out} for m in self.talk["pend"] if m["id"] not in have]
        seen = self.talk["seen"].get(uid, 0)
        req = q and {**{k: q.get(k) for k in ("id", "kind", "subject", "reason", "who", "role", "minutes", "days", "exp", "new", "when", "say", "tell", "x", "dep", "src", "ty")}, "can": own if q["kind"] in BIG else may, "names": [self.names[i] for i in (self.owners() if q["kind"] in BIG else self.may()) if i in self.names]}
        ses = s and {"kind": s["kind"], "who": s["who"], "role": s.get("role"), "subject": s["subject"], "end": s["end"]}
        return {"me": {"id": uid, "n": self.names.get(uid, ""), "own": own, "may": may}, "home": self.home(), "ip": netbird_ip(), "ver": VERSION, "on": bool(self.ws), "paired": bool(self.st.get("client")), "diag": self.diag, "ready": self.ha.ready.is_set(), "req": req, "ses": ses, "pre": self.pre_now(), "ai": self.ai_now(),
                "did": [{"x": d["x"], "t": d["t"], "un": bool(d.get("un"))} for d in self.did[:5]], "hist": self.st["hist"][:5], "clr": self.st.get("clr"), "job": self.job, "last": self.last if own and self.last and time.time() - self.last["t"] < 600 else None, "rst": self.st.get("rst") or [],
                "chat": {"on": bool(self.st.get("srv")), "case": v["case"] and {k: v["case"][k] for k in ("n", "st", "by")}, "ms": ms, "past": v["past"], "days": v["days"], "new": sum(m["k"] == "n" and m["t"] > seen for m in ms), "seen": seen},
                "people": [{"id": i, "n": n, "adm": i in self.adm, "own": i in self.owners(), "ok": i in self.may()} for i, n in sorted(self.names.items(), key=lambda x: x[1].lower())] if own else None, "may": [self.names[i] for i in self.may() if i in self.names]}

    async def page_act(self, do, a, uid, name):
        """What a person of the home does on the page. The name and the role never come from the page."""
        own, role = uid in self.owners(), self.role(uid)
        if do in ("inst", "del", "rst", "role", "clr") and not own:
            raise Failed("Só um Dono pode fazer isto.")
        if do in ("ok", "no"):
            if not await self.answer(uid, do == "ok", str(a.get("id")), int(a["n"]) if a.get("n") else None):
                raise Failed("Esta conta não pode responder.")
            return
        if do in ("end", "pre", "nopre", "noai", "air") and uid not in self.may():
            raise Failed("Esta conta não pode fazer isto.")
        if do == "end":
            await self.finish(T(f"pelo cliente ({name})", f"by the client ({name})"))
        elif do == "pre":
            d, m = int(a["days"]), int(a["max"])
            if d not in (1, 3, 7) or m not in SPENDS:
                raise Failed("Pedido inválido")
            self.st["pre"] = {"by": name, "uid": uid, "days": d, "until": time.time() + d * 86400, "max": m, "save": True}
            self.save()
            await self.event("pre", who=name, on=True, days=d)
            await self.people()
        elif do == "nopre":
            self.st.pop("pre", None)
            self.save()
            await self.event("pre", who=name, on=False)
            await self.people()
        elif do == "noai":
            if self.st.pop("ai", None):
                self.past(name, role, "Retirou a autorização do Claude", "Withdrew Claude’s authorisation")
                await self.event("ai", who=name, on=False)
            await self.people()
        elif do == "air":
            if (self.st.get("ai") or {}).pop("w", None):
                self.past(name, role, "O Claude voltou a só ler", "Claude is back to reading only")
                await self.event("aiw", who=name, on=False)
            await self.people()
        elif do == "msg":
            if not self.st.get("srv"):
                raise Failed("O suporte ainda não está activo nesta casa.")
            await self.say(uid, name, a["x"])
        elif do == "seen":
            t = min(float(a["t"]), time.time() + 60)
            if t > self.talk["seen"].get(uid, 0):
                self.talk["seen"][uid] = t
                store("support.json", self.talk)
                await self.push("seen", {"t": t})
        elif do == "solved":
            c = self.talk["view"]["case"]
            if not c or c["n"] != int(a["n"]):
                raise Failed("Este caso já está fechado.")
            if not self.ws:
                raise Failed("Sem ligação à NC Inovar. Tente daqui a pouco.")
            await self.event("solved", n=c["n"], who=name, uid=uid)
        elif do == "reopen":
            x = next((x for x in self.talk["view"]["past"][:1] if x["n"] == int(a["n"]) and x["rec"]), None)
            if not x or self.talk["view"]["case"]:
                raise Failed("Este caso já não pode ser reaberto. Escreva uma mensagem nova.")
            if not self.ws:
                raise Failed("Sem ligação à NC Inovar. Tente daqui a pouco.")
            await self.event("reopen", n=x["n"], who=name, uid=uid)
        elif do == "clr":
            self.st["hist"], self.st["clr"] = [], {"by": name, "t": time.time()}
            self.save()
            await self.event("clr", who=name)
        elif do == "role":
            i, el = str(a["uid"]), await self.eligible()
            if i not in el:
                raise Failed("Esta pessoa já não existe.")
            o, w = [x for x in self.owners() if x != i], [x for x in self.may() if x != i]
            if a.get("own"):
                if i not in self.adm:
                    raise Failed("Um Dono precisa de uma conta de administrador no Home Assistant.")
                o.append(i)
            elif not o:
                raise Failed("Tem de ficar pelo menos um Dono.")
            if a.get("ok") or a.get("own"):
                w.append(i)
            was = (i in self.owners(), i in self.may())
            await self.roles(o, w)
            if was != (i in self.owners(), i in self.may()):
                await self.event("role", who=name, n=el[i], own=i in self.owners(), ok=i in self.may())
            await self.people()
        elif do in ("inst", "del"):
            ty = str(a["ty"])
            x = await self.one(ty, str(a["it"]))
            self.fits(do, x)
            if ty == "int" and do == "inst":
                raise Failed("As integrações juntam-se na página do Home Assistant.")
            if x.get("dep") and do == "del" and not a.get("sure"):
                raise Failed("Confirme que percebe o que deixa de funcionar.")
            self.begin({"jid": secrets.token_hex(8), "k": do, "ty": ty, "it": x["id"], "n": x["n"], "who": name, "role": role, "by": name, "home": True})
        elif do == "rst":
            await self.restart(name, role)
        else:
            raise Failed("Pedido inválido")

    async def web(self):
        @web.middleware
        async def ingress_only(req, handler):
            if req.remote != INGRESS:
                raise web.HTTPForbidden()
            return await handler(req)

        def person(req):
            """Home Assistant says who this is. The page cannot."""
            return req.headers.get("X-Remote-User-Id", "")

        async def show(req):
            nonce = secrets.token_urlsafe(16)
            return web.Response(text=page(req.headers.get("Accept-Language", "pt"), self.csrf, nonce), content_type="text/html", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; connect-src 'self'; img-src data:; form-action 'none'; base-uri 'none'"})

        async def state(req):
            uid = person(req)
            self.here[uid] = time.time()
            v = await self.view(uid)
            h = hashlib.sha1(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:16]
            if req.query.get("h") == h:
                return web.Response(status=204, headers={"Cache-Control": "no-store"})
            return web.json_response({**v, "h": h, "now": time.time()}, dumps=lambda x: json.dumps(x, ensure_ascii=False, default=str), headers={"Cache-Control": "no-store"})

        async def cat(req):
            await self.eligible()
            if person(req) not in self.owners():
                raise web.HTTPForbidden()
            try:
                return web.json_response(await self.op_cat({k: req.query.get(k) for k in ("ty", "find", "cat", "st", "off", "lim", "reload")}), headers={"Cache-Control": "no-store"})
            except (Failed, ValueError, KeyError) as e:
                return web.json_response({"e": str(e)}, status=409)

        async def act(req):
            uid = person(req)
            if not uid or not secrets.compare_digest(req.headers.get("X-NC", ""), self.csrf):
                raise web.HTTPForbidden()
            try:
                a = await req.json()
                name = (await self.eligible()).get(uid)
                if not name:
                    raise Failed("Esta conta só pode ver.")
                r = await self.page_act(str(a.get("do")), a, uid, name)
                return web.json_response({"ok": True, **(r or {})})
            except Failed as e:
                return web.json_response({"e": str(e)}, status=409)
            except (KeyError, TypeError, ValueError):
                return web.json_response({"e": "Pedido inválido"}, status=400)

        app = web.Application(middlewares=[ingress_only], client_max_size=20000)
        app.add_routes([web.get("/", show), web.get("/api/state", state), web.get("/api/cat", cat), web.post("/api/do", act)])
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        port = int(E("AGENT_WEB_PORT") or 0)
        while not port:
            try:
                port = int((await self.ha.sup("GET", "/addons/self/info")).get("ingress_port") or 0)
            except Failed:
                pass
            if not port:
                await asyncio.sleep(5)
        await web.TCPSite(runner, "0.0.0.0", port).start()

    async def main(self):
        log.info("NC Inovar Agente %s", VERSION)
        async with aiohttp.ClientSession(headers={"Authorization": f"Bearer {TOKEN}"}) as sup, aiohttp.ClientSession() as self.http:
            self.ha.http = sup
            await asyncio.gather(self.web(), self.link(), self.ha.run(self.on_core), self.guard())


OPS = {n[3:]: getattr(Agent, n) for n in dir(Agent) if n.startswith("op_")}

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S", stream=sys.stdout)
    asyncio.run(Agent().main())
