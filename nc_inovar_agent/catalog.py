"""What can be installed in this home: apps, Marketplace extensions and integrations.

The lists come from this Home Assistant itself. This file only sorts them and explains the best-known ones in Portuguese."""
import re

T = lambda pt, en: {"pt": pt, "en": en}  # noqa: E731
CAT = {"rede": T("Rede e acesso", "Network and access"), "zig": T("Equipamentos sem fios", "Wireless devices"), "voz": T("Voz", "Voice"), "med": T("Música e vídeo", "Music and video"), "fer": T("Ferramentas", "Tools"), "dad": T("Dados e gráficos", "Data and charts"), "out": T("Outras", "Other"),
       "pai": T("Cartões do painel", "Dashboard cards"), "ext": T("Integrações extra", "Extra integrations"), "tem": T("Temas", "Themes"), "mod": T("Modelos", "Templates"),
       "luz": T("Iluminação", "Lighting"), "cli": T("Clima", "Climate"), "ene": T("Energia", "Energy"), "seg": T("Segurança", "Security"), "cal": T("Tempo e calendário", "Weather and calendar"), "aju": T("Ajudas", "Helpers"), "est": T("Estores e cortinas", "Blinds and curtains"),
       "ele": T("Electrodomésticos", "Appliances"), "agu": T("Água e jardim", "Water and garden"), "sen": T("Sensores", "Sensors"), "tom": T("Tomadas e interruptores", "Plugs and switches"), "veh": T("Veículos e transportes", "Vehicles and transport"), "pre": T("Presença e telemóveis", "Presence and phones"), "avi": T("Avisos e mensagens", "Notifications and messages"), "ia": T("Voz e inteligência artificial", "Voice and artificial intelligence")}
# Home Assistant's own categories -> ours
HA = {"energy": "ene", "climate": "cli", "plugs_switches": "tom", "blinds_curtains": "est", "computers_network": "rede", "media_entertainment": "med", "hubs_protocols": "zig", "security_safety": "seg", "presence_location": "pre", "lighting": "luz", "appliances_cleaning": "ele", "diy_makers": "zig", "water": "agu", "garden_plants": "agu",
      "weather_alerts": "cal", "productivity_information": "cal", "vehicles_transport": "veh", "sensors": "sen", "buttons_remotes": "tom", "messaging_notifications": "avi", "ai_voice": "ia", "helpers": "aju"}
MKT = {"plugin": "pai", "integration": "ext", "theme": "tem", "template": "mod"}
OFFICIAL = {"core", "5c53de3b", "d5369777"}  # Home Assistant, ESPHome and Music Assistant
KNOWN = {
    "apps": {
        "fileeditor": ("fer", "Editar os ficheiros de configuração no navegador", "Edit the configuration files in the browser"),
        "terminalssh": ("fer", "Linha de comandos do servidor", "Command line of the server"),
        "sambashare": ("rede", "Abrir as pastas do Home Assistant no computador", "Open Home Assistant folders on a computer"),
        "mosquittobroker": ("zig", "Mensagens entre o Zigbee2MQTT e o Home Assistant", "Messages between Zigbee2MQTT and Home Assistant"),
        "zigbee2mqtt": ("zig", "Ligar equipamentos Zigbee", "Connect Zigbee devices"),
        "esphomedevicebuilder": ("zig", "Criar equipamentos com ESP32", "Build devices with ESP32"),
        "zwavejs": ("zig", "Ligar equipamentos Z-Wave", "Connect Z-Wave devices"),
        "openthreadborderrouter": ("zig", "Ligar equipamentos Thread", "Connect Thread devices"),
        "deconz": ("zig", "Zigbee com adaptadores ConBee", "Zigbee with ConBee adapters"),
        "musicassistant": ("med", "Música em todas as colunas da casa", "Music on every speaker in the home"),
        "vlc": ("med", "Tocar som nas colunas ligadas ao servidor", "Play sound on speakers wired to the server"),
        "cecscanner": ("med", "Encontrar equipamentos ligados por HDMI", "Find devices connected by HDMI"),
        "plexmediaserver": ("med", "Filmes e séries guardados em casa", "Films and series stored at home"),
        "jellyfin": ("med", "Filmes, séries e música guardados em casa", "Films, series and music stored at home"),
        "piper": ("voz", "Texto para voz, sem internet", "Text to speech, without internet"),
        "whisper": ("voz", "Voz para texto, sem internet", "Speech to text, without internet"),
        "openwakeword": ("voz", "Palavra para chamar o assistente", "Wake word for the assistant"),
        "speechtophrase": ("voz", "Comandos de voz rápidos", "Fast voice commands"),
        "assistmicrophone": ("voz", "Usar um microfone ligado ao servidor", "Use a microphone wired to the server"),
        "duckdns": ("rede", "Endereço na internet com certificado", "Internet address with a certificate"),
        "letsencrypt": ("rede", "Certificados HTTPS", "HTTPS certificates"),
        "nginxhomeassistantsslproxy": ("rede", "HTTPS à frente do Home Assistant", "HTTPS in front of Home Assistant"),
        "nginxproxymanager": ("rede", "Gerir vários endereços e certificados", "Manage several addresses and certificates"),
        "adguardhome": ("rede", "Bloquear anúncios em toda a rede", "Block adverts on the whole network"),
        "tailscale": ("rede", "Rede privada entre equipamentos", "Private network between devices"),
        "wireguard": ("rede", "Ligação privada à casa", "Private connection to the home"),
        "cloudflared": ("rede", "Acesso por um túnel da Cloudflare", "Access through a Cloudflare tunnel"),
        "unifinetworkapplication": ("rede", "Gerir equipamentos de rede UniFi", "Manage UniFi network devices"),
        "mariadb": ("dad", "Base de dados para o histórico", "Database for the history"),
        "grafana": ("dad", "Gráficos avançados", "Advanced charts"),
        "influxdb": ("dad", "Guardar histórico de longa duração", "Store long-term history"),
        "sqliteweb": ("dad", "Ver a base de dados no navegador", "View the database in the browser"),
        "glances": ("dad", "Ver a carga do servidor", "View the server load"),
        "nodered": ("fer", "Automações desenhadas com blocos", "Automations drawn with blocks"),
        "studiocodeserver": ("fer", "Editor de código completo", "Full code editor"),
        "appdaemon": ("fer", "Automações escritas em Python", "Automations written in Python"),
        "gitpull": ("fer", "Trazer a configuração de um repositório", "Bring the configuration from a repository"),
        "uptimekuma": ("fer", "Vigiar se os serviços respondem", "Watch whether services respond"),
        "vaultwarden": ("fer", "Cofre de palavras-passe", "Password vault"),
        "frigate": ("fer", "Reconhecer pessoas nas câmaras. Precisa de um servidor mais potente", "Recognise people on cameras. Needs a more powerful server"),
    },
    "mkt": {
        "mushroom": ("pai", "Cartões simples e arredondados", "Simple, rounded cards"),
        "bubblecard": ("pai", "Cartões para painéis no telemóvel", "Cards for phone dashboards"),
        "buttoncard": ("pai", "Botões à medida para o painel", "Custom buttons for the dashboard"),
        "apexchartscard": ("pai", "Gráficos avançados", "Advanced charts"),
        "minigraphcard": ("pai", "Gráficos pequenos e claros", "Small, clear charts"),
        "layoutcard": ("pai", "Organizar o painel em colunas", "Arrange the dashboard in columns"),
        "cardmod": ("pai", "Mudar o aspecto de qualquer cartão", "Change the look of any card"),
        "autoentities": ("pai", "Listas que se actualizam sozinhas", "Lists that update themselves"),
        "batterystatecard": ("pai", "Estado das baterias num cartão", "Battery levels on one card"),
        "powerflowcardplus": ("pai", "Ver para onde vai a energia", "See where energy goes"),
        "schedulercard": ("pai", "Mudar horários no painel", "Change schedules on the dashboard"),
        "simplethermostat": ("pai", "Cartão de temperatura compacto", "Compact temperature card"),
        "swipenavigation": ("pai", "Mudar de página com o dedo", "Swipe between pages"),
        "browsermod": ("ext", "Controlar os ecrãs onde o painel está aberto", "Control the screens showing the dashboard"),
        "schedulercomponent": ("ext", "Horários editáveis pelo cliente", "Schedules the client can edit"),
        "alarmo": ("ext", "Sistema de alarme com códigos", "Alarm system with codes"),
        "powercalc": ("ext", "Estimar o consumo de cada equipamento", "Estimate each device’s consumption"),
        "adaptivelighting": ("ext", "A luz acompanha a hora do dia", "Light follows the time of day"),
        "localtuya": ("ext", "Controlar equipamentos Tuya sem a nuvem", "Control Tuya devices without the cloud"),
        "watchman": ("ext", "Encontrar automações com equipamentos em falta", "Find automations with missing devices"),
        "spook": ("ext", "Ferramentas extra para técnicos", "Extra tools for technicians"),
        "washdata": ("ext", "Avisar quando a máquina de lavar termina", "Tell you when the washing machine finishes"),
        "googletheme": ("tem", "Tema claro e escuro", "Light and dark theme"),
        "iosthemes": ("tem", "Temas com fundos desfocados", "Themes with blurred backgrounds"),
        "catppuccin": ("tem", "Tema de cores suaves", "Soft colour theme"),
    },
    "int": {
        "mqtt": ("zig", "Equipamentos que falam por MQTT", "Devices that talk over MQTT"),
        "tuya": ("zig", "Equipamentos da app Smart Life. Pede a conta do cliente", "Devices from the Smart Life app. Asks for the client’s account"),
        "esphome": ("zig", "Equipamentos feitos com ESP32", "Devices built with ESP32"),
        "shelly": ("zig", "Interruptores e medidores Wi-Fi", "Wi-Fi switches and meters"),
        "bthome": ("zig", "Sensores Bluetooth", "Bluetooth sensors"),
        "philipshue": ("luz", "Pede para carregar no botão da ponte", "Asks for the button on the bridge"),
        "lifx": ("luz", "Lâmpadas Wi-Fi", "Wi-Fi bulbs"),
        "wled": ("luz", "Fitas de luz", "Light strips"),
        "yeelight": ("luz", "Lâmpadas e candeeiros", "Bulbs and lamps"),
        "googlecast": ("med", "Chromecast e colunas Google", "Chromecast and Google speakers"),
        "sonos": ("med", "Colunas na rede da casa", "Speakers on the home network"),
        "appletv": ("med", "Pede um código que aparece na televisão", "Asks for a code shown on the TV"),
        "samsungsmarttv": ("med", "Pede autorização na televisão", "Asks for permission on the TV"),
        "lgwebostv": ("med", "Pede autorização na televisão", "Asks for permission on the TV"),
        "spotify": ("med", "Pede a conta do cliente", "Asks for the client’s account"),
        "androidtvremote": ("med", "Comando para Android TV", "Remote for Android TV"),
        "meteorologiskinstituttmetno": ("cal", "Previsão do tempo", "Weather forecast"),
        "openweathermap": ("cal", "Previsão do tempo com chave própria", "Weather forecast with your own key"),
        "googlecalendar": ("cal", "Pede para entrar na conta Google", "Asks to sign in to a Google account"),
        "holiday": ("cal", "Feriados do país", "Public holidays"),
        "smartthings": ("cli", "Electrodomésticos Samsung", "Samsung appliances"),
        "lgthinq": ("cli", "Electrodomésticos LG", "LG appliances"),
        "daikinac": ("cli", "Ar condicionado Daikin", "Daikin air conditioning"),
        "mitsubishimelcloud": ("cli", "Ar condicionado Mitsubishi", "Mitsubishi air conditioning"),
        "solaredge": ("cli", "Produção de painéis solares", "Solar panel production"),
        "fronius": ("cli", "Inversores solares", "Solar inverters"),
        "onvif": ("seg", "Câmaras de várias marcas", "Cameras from many brands"),
        "ring": ("seg", "Campainhas e câmaras", "Doorbells and cameras"),
        "reolink": ("seg", "Câmaras na rede da casa", "Cameras on the home network"),
        "nuki": ("seg", "Fechaduras inteligentes", "Smart locks"),
        "unifiprotect": ("seg", "Câmaras UniFi", "UniFi cameras"),
        "mobileapp": ("aju", "Telemóveis que recebem avisos", "Phones that receive notifications"),
        "telegrambot": ("aju", "Enviar avisos por Telegram", "Send alerts by Telegram"),
        "pingicmp": ("rede", "Ver se um equipamento de rede responde", "Check whether a network device responds"),
        "speedtestnet": ("rede", "Medir a velocidade da internet", "Measure internet speed"),
        "upnpigd": ("rede", "Dados do router", "Router data"),
    },
}


def key(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def known(ty, name):
    return KNOWN[ty].get(key(name))


def text(s, n=220):
    return re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]+", " ", str(s or "")).strip()[:n]


def apps(store, have):
    """store: Supervisor's /store. have: installed apps from /addons."""
    repos = {r["slug"]: r for r in store.get("repositories", [])}
    out, seen = [], set()
    mine = {x["slug"]: x for x in have}
    for x in store.get("addons", []):
        i = mine.get(x["slug"])
        seen.add(x["slug"])
        if not i and x.get("stage") == "deprecated":
            continue
        k = known("apps", x["name"])
        out.append({"id": x["slug"], "k": x["slug"], "n": text(x["name"], 80), "cat": k[0] if k else "out", "x": T(k[1], k[2]) if k else T(*(text(x.get("description")),) * 2), "src": "o" if x.get("repository") in OFFICIAL else "c", "by": text((repos.get(x.get("repository")) or {}).get("name"), 60),
                    "v": (i or x).get("version") or x.get("version_latest"), "in": bool(i), "ok": x.get("available", True) is not False, "exp": x.get("stage") == "experimental"})
    for s, i in mine.items():
        if s not in seen:
            k = known("apps", i["name"])
            out.append({"id": s, "k": s, "n": text(i["name"], 80), "cat": k[0] if k else "out", "x": T(k[1], k[2]) if k else T(*(text(i.get("description")),) * 2), "src": "c", "by": "", "v": i.get("version"), "in": True, "ok": True, "exp": False})
    return out


def market(repos):
    out = []
    for x in repos:
        if x.get("hide") and not x["installed"] or x["category"] not in MKT:
            continue
        k = known("mkt", x["name"])
        out.append({"id": str(x["id"]), "k": x["full_name"], "n": text(x["name"], 80), "cat": MKT[x["category"]], "x": T(k[1], k[2]) if k else T(*(text(x.get("description")),) * 2), "src": "c", "by": x["full_name"], "v": x.get("installed_version") if x["installed"] else x.get("available_version"), "in": bool(x["installed"]),
                    "ok": x["installed"] or x.get("can_install", True) is not False, "rs": x["category"] == "integration", "dom": x.get("domain") if x["category"] == "integration" else None, "stars": x.get("stars") or 0})
    return out


def flat(desc):
    """integration/descriptions -> domain: {name, categories, iot_class}. Only what can be added from the screen."""
    out, title = {}, {"mobile_app": "Mobile App", "ibeacon": "iBeacon Tracker", "upnp": "UPnP/IGD"}
    for part, custom in ((desc["core"], False), (desc["custom"], True)):
        for dom, x in part["integration"].items():
            for d, y in (x.get("integrations") or {dom: x}).items():
                if y.get("integration_type") != "virtual":
                    out[d] = {"n": y.get("name") or x.get("name") or title.get(d) or d.replace("_", " ").capitalize(), "cats": y.get("categories") or [], "iot": y.get("iot_class") or "", "flow": bool(y.get("config_flow")), "one": bool(y.get("single_config_entry")), "custom": custom}
    return out


def integrations(desc, entries, ndev):
    """entries: config entries by domain. ndev: devices by domain."""
    out = []
    for d, x in flat(desc).items():
        n = len(entries.get(d, []))
        if not n and not x["flow"]:
            continue
        k = known("int", x["n"])
        cloud = x["iot"].startswith("cloud")
        out.append({"id": d, "k": d, "n": text(x["n"], 80), "cat": next((HA[c.split(".")[0]] for c in x["cats"] if c.split(".")[0] in HA), "out"), "x": T(k[1], k[2]) if k else T("Precisa de internet", "Needs the internet") if cloud else T("Funciona na rede da casa", "Works on the home’s network") if x["iot"].startswith("local") else None,
                    "src": "c" if x["custom"] else "o", "by": "", "v": None, "in": n > 0, "ok": True, "ac": cloud, "one": x["one"], "nd": ndev.get(d, 0), "ne": n})
    return out


def pick(items, ty, rec, find="", cat="", st="all", off=0, lim=12):
    """One page of the list. Without filters: what the home has, what NC Inovar recommends, and the rest."""
    f = find.strip().lower()
    order = lambda a: (-a.get("stars", 0), a["n"].lower()) if ty == "mkt" else a["n"].lower()  # noqa: E731
    items = sorted(items, key=order)
    out = {"n": len(items), "cats": sorted({a["cat"] for a in items}, key=lambda c: (c == "out", CAT[c]["pt"]))}
    out["cats"] = [[c, CAT[c]] for c in out["cats"]]
    if f or cat or st != "all":
        hit = [a for a in items if (not f or f in (a["n"] + " " + " ".join((a["x"] or {}).values()) + " " + (a["by"] or "")).lower()) and (not cat or a["cat"] == cat) and (st in ("all", "any") or (st == "in") == a["in"])]
        if f:
            hit.sort(key=lambda a: (not a["n"].lower().startswith(f), f not in a["n"].lower()))
        return {**out, "total": len(hit), "hits": hit[off:off + lim]}
    ins = sorted((a for a in items if a["in"]), key=lambda a: a["n"].lower())
    want = [k for k in rec if any(a["k"] == k for a in items)]
    top = [next(a for a in items if a["k"] == k) for k in want]
    top = [a for a in top if not a["in"]]
    rest = [a for a in items if not a["in"] and a not in top]
    return {**out, "ins": ins, "rec": top, "total": len(rest), "rest": rest[off:off + lim]}
