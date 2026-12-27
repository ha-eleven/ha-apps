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

import rules
from devices import devices, ts
from panel import dur, page
from zigbee import Zigbee

VERSION = "1.3.0"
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
        self.saving = asyncio.Lock()
        self.z = Zigbee(self.ha, self.z_changed, load, store)
        self.zsent: dict = {}
        self.ztell: asyncio.TimerHandle | None = None
        self.list: tuple = (0.0, [])  # devices for the page and for the checks
        self.dkeep = load("devices.json", {})
        self.chk: dict = {"run": False, "t": 0.0, "res": {}}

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
                    await ws.send_json({"client": self.st["client"], "sig": base64.b64encode(sig).decode(), "ver": VERSION, "ip": netbird_ip(), "ses": self.s and self.s["id"], "ask": self.pending and self.pending["id"], "clean": [c["id"] for c in self.st.get("clean", [])], "core": self.ha.ready.is_set() and self.ha.version})
                    r = await ws.receive_json(timeout=15)
                    if "welcome" not in r:
                        self.diag["bad"] = 3
                        raise PermissionError("identidade recusada")
                    log.info("Ligado ao HA Manager")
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
        self.st["out"] = (self.st["out"] + [item])[-60:]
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
        return {u["id"]: u["name"] for u in await self.ha.call("config/auth/list") if u["is_active"] and not u["system_generated"] and u["id"] != self.me and u["name"] and not u["name"].lower().startswith("nc inovar")}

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
        await self.push("people", {"people": [{"id": i, "name": n, "phone": bool(ph.get(i))} for i, n in el.items()], "who": self.st["who"], "pre": self.pre_now(), "ai": self.ai_now()})

    async def op_who(self, a):
        el, new = await self.eligible(), list(dict.fromkeys(str(i) for i in a["ids"]))
        if not new or any(i not in el for i in new):
            raise Failed("Escolha só pessoas da casa")
        old = self.st["who"]
        self.st["who"] = new
        if self.st.get("pre") and self.st["pre"]["uid"] not in new:
            self.st.pop("pre")
        if self.st.get("ai") and self.st["ai"]["uid"] not in new:
            self.st.pop("ai")
        self.save()
        if old and set(old) != set(new):  # the home is told when this changes
            await self.tell("Quem pode aceitar pedidos mudou", "A NC Inovar alterou as pessoas que podem aceitar pedidos: " + ", ".join(el[i] for i in new) + ".", sorted(set(old) | set(new)))
        await self.people()
        return {}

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
        return a and {k: a[k] for k in ("by", "until", "days")}

    async def tell(self, title, body, who=None, actions=None, nid="nc_inovar"):
        try:
            await self.ha.service("persistent_notification", "create", {"notification_id": nid, "title": title, "message": body})
            ph = await self.phones()
        except Failed as e:
            log.warning("Aviso não entregue: %s", e)
            return
        for i in who or self.st["who"]:
            for p in ph.get(i, []):
                try:
                    await self.ha.service("notify", p, {"title": title, "message": body, "data": {"tag": nid, "ttl": 0, "priority": "high", **({"actions": actions} if actions else {})}})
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

    # ---------- requests and sessions
    async def op_ask(self, a):
        q = {"id": str(a["id"])[:60], "kind": a["kind"], "subject": str(a["subject"])[:160], "reason": str(a.get("reason") or "")[:200], "who": str(a["who"])[:100], "role": {k: str((a.get("role") or {}).get(k) or "")[:60] for k in ("pt", "en")}, "minutes": int(a["minutes"]), "ip": str(a.get("ip") or ""), "exp": time.time() + min(max(int(a["ttl"]), 60), 7200)}
        k = q["kind"]
        if k not in ("remote", "test", "ai", "save") or k == "remote" and not 1 <= q["minutes"] <= 1440:
            raise Failed("Pedido inválido")
        if k == "remote" and (not in_net(q["ip"]) or not netbird_ip()):
            raise Failed("O pedido tem de vir de um computador ligado ao NetBird")
        if k == "save":
            await self.want(q, a)
        if self.s and not (k == "save" and self.s["kind"] == "remote"):
            if self.s["id"] == q["id"]:
                return {}
            raise Failed("Já há uma sessão aberta nesta casa")
        if not self.st["who"]:
            raise Failed("Ainda não foi escolhido quem pode aceitar pedidos nesta casa")
        w = self.pending
        if w and w["exp"] > time.time() and w["id"] != q["id"] and not (k == w["kind"] == "save" and w["aid"] == q["aid"]):
            raise Failed("Já há um pedido à espera da resposta do cliente", "busy")
        p = self.pre_now()
        if k == "save" and self.s:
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
        elif k == "save":
            t, b = ("Nova automação" if q["new"] else "Alterar uma automação"), f"“{q['subject']}”: {'; '.join(q['tell']['pt'])}. {by}."[:600]
        elif k == "test":
            t, b = "Pedido de teste da NC Inovar", "Toque em Aceitar para confirmar que recebe os nossos pedidos. Nada é aberto."
        else:
            t, b = "A NC Inovar pede acesso", f"{q['subject']}. {q['reason']}".strip(" .") + f". {by}, {dur(q['minutes'])}."
        self.pending = q
        await self.tell(t, b, actions=[{"action": f"NCI_OK_{q['id']}", "title": "Aceitar", "authenticationRequired": True}, {"action": f"NCI_NO_{q['id']}", "title": "Recusar", "destructive": True}])
        return {}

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
        """NC Inovar gives the permission back. Only the home can grant it."""
        if self.st.pop("ai", None):
            self.save()
            await self.people()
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
                    self.st["hist"] = ([{"who": x["who"], "role": x["role"], "subject": x["subject"], "kind": "save", "new": x["new"], "t": time.time(), "end": time.time()}] + self.st.get("hist", []))[:10]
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
        if uid not in self.st["who"]:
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
                self.st["ai"] = {"by": name, "uid": uid, "until": time.time() + d * 86400, "days": d}
                self.save()
                await self.event("ai", id=q["id"], who=name, on=True, days=d)
                await self.people()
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
            self.st["ses"] = {**{k: q[k] for k in ("id", "kind", "subject", "who", "role", "ip")}, "start": now, "end": now + minutes * 60, "minutes": minutes, "by": name}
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
            self.st["hist"] = ([{"who": s["who"], "role": s.get("role"), "subject": s["subject"], "kind": s["kind"], "t": s["start"], "end": time.time()}] + self.st.get("hist", []))[:10]
            self.save()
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
        except Failed:
            return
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

    async def web(self):
        @web.middleware
        async def ingress_only(req, handler):
            if req.remote != INGRESS:
                raise web.HTTPForbidden()
            return await handler(req)

        async def show(req):
            uid = req.headers.get("X-Remote-User-Id", "")
            names = {}
            try:
                names = await self.eligible()
            except Failed:
                pass
            devs = None
            if self.st.get("client") and self.ha.ready.is_set():
                try:
                    devs = await asyncio.wait_for(self.devs(4 if self.chk["run"] else 20), 8)
                except (Failed, TimeoutError):
                    pass
            body = page(req.headers.get("Accept-Language", "pt"), self.csrf, uid in self.st["who"], [names[i] for i in self.st["who"] if i in names], self.pending, self.s, self.pre_now(), self.ai_now(), bool(self.ws), bool(self.st.get("client")), self.diag,
                        self.home(), netbird_ip(), devs, self.chk, self.st.get("hist", []), "todos" in req.query, VERSION, self.z.view())
            return web.Response(text=body, content_type="text/html", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"})

        async def reply(req):
            f = await req.post()
            uid = req.headers.get("X-Remote-User-Id", "")
            act = f.get("do")
            if not secrets.compare_digest(str(f.get("csrf", "")), self.csrf) or not uid or uid not in self.st["who"] and act != "chk":
                raise web.HTTPForbidden(text="Esta conta não pode responder.")
            if act == "chk":  # only asks the devices how they are: anyone who uses this Home Assistant may do it
                try:
                    if time.time() - self.chk["t"] > 5:
                        await self.op_check({"ids": [str(f["dev"])] if f.get("dev") else None})
                except Failed:
                    pass
                raise web.HTTPSeeOther("./?todos=1" if f.get("todos") else "./")
            name = (await self.eligible()).get(uid)
            if not name:
                raise web.HTTPForbidden()
            if act in ("ok", "no"):
                await self.answer(uid, act == "ok", str(f.get("id")), str(f.get("min") or "").isdigit() and int(f["min"]) or None)
            elif act == "end":
                await self.finish(T(f"pelo cliente ({name})", f"by the client ({name})"))
            elif act == "pre":
                d, m = int(f.get("days", 1)), int(f.get("max", 60))
                if d not in (1, 3, 7) or m not in (15, 30, 60, 120, 240, 480, 720, 1440):
                    raise web.HTTPBadRequest()
                self.st["pre"] = {"by": name, "uid": uid, "days": d, "until": time.time() + d * 86400, "max": m, "save": True}
                self.save()
                await self.event("pre", who=name, on=True, days=d)
                await self.people()
            elif act == "nopre":
                self.st.pop("pre", None)
                self.save()
                await self.event("pre", who=name, on=False)
                await self.people()
            elif act == "noai":
                if self.st.pop("ai", None):
                    self.save()
                    await self.event("ai", who=name, on=False)
                await self.people()
            raise web.HTTPSeeOther("./")

        app = web.Application(middlewares=[ingress_only])
        app.add_routes([web.get("/", show), web.post("/reply", reply)])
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
