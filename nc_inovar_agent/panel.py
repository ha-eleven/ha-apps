"""The page the home sees in the Home Assistant side bar. Plain HTML, no scripts."""
import html
import time
from datetime import datetime

T = {
    "pt": {"none": "Ninguém está ligado à sua casa", "none2": "A NC Inovar vigia o estado do sistema. Para entrar, tem de lhe pedir primeiro.", "ask": "{} pede acesso", "ask2": "Ninguém entra sem a sua resposta.", "by": "Pedido por {}.", "test": "Pedido de teste", "test2": "Toque em Aceitar para confirmar que recebe os nossos pedidos. Nada é aberto.",
           "ai1": "Autorizar o assistente de IA (Claude)?", "ai2": "A NC Inovar quer usar um assistente de IA para criar automações na sua casa.", "ai3": ["Ele vê os equipamentos, as automações e os registos desta casa. Esses dados são enviados para o Claude, da Anthropic.", "Não vê contactos nem moradas.", "Não liga, desliga nem altera nada. As automações só são guardadas depois de a NC Inovar as confirmar e de serem aceites aqui."], "aih": "Assistente de IA (Claude)", "aion": "Autorizado por {} até {}. Pode ver os equipamentos, as automações e os registos.", "aioff": "Retirar autorização",
           "sv_new": "Guardar uma automação nova?", "sv_ch": "Alterar uma automação?", "sv2": "A NC Inovar já a confirmou. Foi escrita com um assistente de IA (Claude).", "sv_when": "Quando", "sv_does": "O que faz", "sv_say": "Explicação do Claude", "h_new": "automação nova", "h_ch": "automação alterada", "for": "Durante", "yes": "Aceitar", "no": "Recusar", "exp": "O pedido expira às {}.",
           "open": "{} está na sua casa", "until": "Termina às {}.", "stop": "Terminar agora", "pre": "Pré-autorização", "pre2": "Aceita pedidos sem perguntar, dentro destes limites. Pode desligar a qualquer momento.", "pre_on": "Activa até {}, sessões até {}.", "pre_ai": "Inclui guardar automações que a NC Inovar já confirmou. As que destrancam, desarmam ou abrem portas perguntam sempre.", "days": "Válida por", "max": "Sessão até", "day": "dia", "dayz": "dias", "on": "Activar", "off": "Desligar",
           "only": "Só pode responder: {}.", "nobody": "A NC Inovar ainda não registou quem pode responder nesta casa.", "may": "Podem aceitar pedidos: {}.",
           "ko": "Sem ligação à NC Inovar", "ko2": "A casa continua a funcionar. A ligação volta sozinha.", "wait": "A ligar à NC Inovar", "nocode": "Falta o código de ligação. Abra a configuração desta app, cole a linha criada no HA Manager e reinicie a app.", "conn": "Ligação ao HA Manager",
           "priv": "rede privada", "empty": "Ninguém ligado", "g_on": "Ligado", "g_wait": "A ligar", "g_you": "À espera de si", "g_ses": "Sessão aberta", "g_new": "Por ligar", "g_bad": ["NetBird parado", "Não responde", "Certificado diferente", "Código recusado"],
           "dev": "Equipamentos", "of": "de", "chk": "Verificar agora", "chking": "A verificar…", "chked": "Verificado às {}", "one": "Verificar {}", "all": "Ver todos ({})", "few": "Mostrar só os que não respondem", "last": "Último contacto {}", "last0": "Último contacto não indicado", "bat": "bateria {}%", "fine": "Todos os equipamentos respondem.",
           "s_ok": "Online", "s_off": "Sem resposta", "s_wake": "À espera do botão", "s_back": "Voltou a ligar", "h_wake": "Troque a pilha e prima o botão do equipamento.", "h_off": "Confirme que tem corrente. Num ponto de luz, veja se o interruptor de parede está ligado.", "h_sys": "A ligação destes equipamentos ao servidor parou.",
           "hist": "Últimas entradas na sua casa", "hist0": "Ainda ninguém entrou.", "now": "agora", "min": "há {} min", "hr": "há {} h", "dy": "há {} dias",
           "steps": ["NetBird ligado neste servidor", "O HA Manager responde", "O certificado é o esperado", "O código foi aceite"],
           "fix": ["A app NetBird não está ligada. Abra-a, confirme a chave de registo e inicie-a.", "O NetBird está ligado, mas o HA Manager não responde. Falta a regra “nc-clientes para nc-painel, 8450”, este servidor não está no grupo nc-clientes, ou o VPS está desligado.", "O certificado não corresponde ao código. O código é de outra instalação, ou alguém está no meio da ligação. Não continue sem perceber porquê.", "O código já foi usado, expirou ou está incompleto. Crie outro no HA Manager, cole-o na configuração e reinicie a app."]},
    "en": {"none": "Nobody is connected to your home", "none2": "NC Inovar monitors the system’s health. To enter, it must ask you first.", "ask": "{} requests access", "ask2": "Nobody enters without your answer.", "by": "Requested by {}.", "test": "Test request", "test2": "Tap Accept to confirm you receive our requests. Nothing is opened.",
           "ai1": "Authorise the AI assistant (Claude)?", "ai2": "NC Inovar wants to use an AI assistant to create automations in your home.", "ai3": ["It sees this home’s devices, automations and logs. That data is sent to Claude, by Anthropic.", "It does not see contacts or addresses.", "It does not switch or change anything. Automations are only saved after NC Inovar confirms them and you accept them."], "aih": "AI assistant (Claude)", "aion": "Authorised by {} until {}. It can see the devices, automations and logs.", "aioff": "Withdraw authorisation",
           "sv_new": "Save a new automation?", "sv_ch": "Change an automation?", "sv2": "NC Inovar has already confirmed it. It was written with an AI assistant (Claude).", "sv_when": "When", "sv_does": "What it does", "sv_say": "Claude’s explanation", "h_new": "new automation", "h_ch": "automation changed", "for": "For", "yes": "Accept", "no": "Decline", "exp": "The request expires at {}.",
           "open": "{} is in your home", "until": "Ends at {}.", "stop": "End now", "pre": "Pre-authorisation", "pre2": "Accepts requests without asking, within these limits. You can turn it off at any time.", "pre_on": "On until {}, sessions up to {}.", "pre_ai": "Includes saving automations that NC Inovar has already confirmed. Those that unlock, disarm or open doors always ask.", "days": "Valid for", "max": "Session up to", "day": "day", "dayz": "days", "on": "Turn on", "off": "Turn off",
           "only": "Only {} may answer.", "nobody": "NC Inovar has not registered who may answer in this home yet.", "may": "May accept requests: {}.",
           "ko": "Not connected to NC Inovar", "ko2": "The home keeps working. The connection returns by itself.", "wait": "Connecting to NC Inovar", "nocode": "The connection code is missing. Open this app’s configuration, paste the line created in HA Manager and restart the app.", "conn": "Connection to HA Manager",
           "priv": "private network", "empty": "Nobody connected", "g_on": "Connected", "g_wait": "Connecting", "g_you": "Waiting for you", "g_ses": "Session open", "g_new": "To connect", "g_bad": ["NetBird stopped", "Not responding", "Different certificate", "Code refused"],
           "dev": "Devices", "of": "of", "chk": "Check now", "chking": "Checking…", "chked": "Checked at {}", "one": "Check {}", "all": "View all ({})", "few": "Show only those not responding", "last": "Last contact {}", "last0": "Last contact not reported", "bat": "battery {}%", "fine": "Every device responds.",
           "s_ok": "Online", "s_off": "Not responding", "s_wake": "Waiting for the button", "s_back": "Reconnected", "h_wake": "Change the battery and press the device’s button.", "h_off": "Check that it has power. For a light, check that the wall switch is on.", "h_sys": "The connection of these devices to the server stopped.",
           "hist": "Latest visits to your home", "hist0": "Nobody has entered yet.", "now": "now", "min": "{} min ago", "hr": "{} h ago", "dy": "{} days ago",
           "steps": ["NetBird connected on this server", "HA Manager responds", "The certificate is the expected one", "The code was accepted"],
           "fix": ["The NetBird app is not connected. Open it, check the setup key and start it.", "NetBird is connected, but HA Manager does not respond. The rule “nc-clientes to nc-painel, 8450” is missing, this server is not in the nc-clientes group, or the VPS is off.", "The certificate does not match the code. The code is from another installation, or someone is in the middle of the connection. Do not continue without knowing why.", "The code was already used, has expired or is incomplete. Create another in HA Manager, paste it in the configuration and restart the app."]}}
AID = [1, 7, 30, 90]
DUR = [15, 30, 60, 120, 240, 480, 720, 1440]
# icons: Lucide, ISC licence
IC = {"house": '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
      "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
      "server": '<rect width="20" height="8" x="2" y="2" rx="2" ry="2"/><rect width="20" height="8" x="2" y="14" rx="2" ry="2"/><line x1="6" x2="6.01" y1="6" y2="6"/><line x1="6" x2="6.01" y1="18" y2="18"/>',
      "refresh": '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
      "check": '<path d="M20 6 9 17l-5-5"/>', "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
      "off": '<path d="M12 20h.01"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/><path d="M5 12.859a10 10 0 0 1 5.17-2.69"/><path d="M19 12.859a10 10 0 0 0-2.007-1.523"/><path d="M2 8.82a15 15 0 0 1 4.177-2.643"/><path d="M22 8.82a15 15 0 0 0-11.288-3.764"/><path d="m2 2 20 20"/>',
      "hand": '<path d="M18 11V6a2 2 0 0 0-2-2 2 2 0 0 0-2 2"/><path d="M14 10V4a2 2 0 0 0-2-2 2 2 0 0 0-2 2v2"/><path d="M10 10.5V6a2 2 0 0 0-2-2 2 2 0 0 0-2 2v8"/><path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15"/>'}
CSS = """:root{color-scheme:light dark;--bg:#eef1f2;--sf:#fff;--ink:#13191c;--mut:#526069;--ic:#74828b;--ln:#d9e0e3;--ln2:#c3cdd2;--or:#ed8323;--ok:#0a8f3c;--okt:#0a6b2e;--oks:#e2f4e8;--wa:#e0a400;--wat:#795600;--was:#fdf3d3;--cr:#d23a3b;--crt:#a82425;--crs:#fce6e5}
@media(prefers-color-scheme:dark){:root{--bg:#10171a;--sf:#182125;--ink:#eef2f3;--mut:#a9b6bc;--ic:#84939a;--ln:#2a373d;--ln2:#3b4a51;--ok:#22b357;--okt:#6fd694;--oks:#14331f;--wa:#f0b51f;--wat:#f5cc62;--was:#3a2f10;--cr:#ea5a5a;--crt:#f79a98;--crs:#411f20}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15.5px/1.5 system-ui,"Segoe UI",Roboto,sans-serif;padding:26px 24px 60px}main{max-width:1080px;margin:0 auto;display:grid;gap:20px}main>*{min-width:0}h1{font-size:25px;line-height:1.25;margin:0}h2{font-size:17px;margin:0;line-height:1.3}p{margin:0;overflow-wrap:anywhere}form{margin:0}
.c{background:var(--sf);border:1px solid var(--ln);border-radius:10px;padding:18px;display:grid;gap:12px;align-content:start}.q{border:2px solid var(--or)}.m{color:var(--mut);font-size:14px}.hh{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.hh>div{flex:1;min-width:240px}.hh p{color:var(--mut);margin-top:4px}
.two{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:20px;align-items:start}.two>div{display:grid;gap:20px;min-width:0}.h{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.h>:first-child{flex:1}
label{display:block;font-weight:600;font-size:14px}label.k{display:flex;gap:10px;align-items:center}select{display:block;width:100%;margin-top:5px;font:inherit;min-height:44px;padding:8px 10px;border-radius:7px;border:1px solid var(--ln2);background:var(--sf);color:var(--ink)}input[type=checkbox]{width:20px;height:20px;accent-color:var(--or);margin:0;flex:none}
button{min-height:44px;padding:8px 18px;border-radius:7px;border:1px solid var(--ln2);background:var(--sf);color:inherit;font:600 15px system-ui,"Segoe UI",Roboto,sans-serif;cursor:pointer;display:inline-flex;gap:8px;align-items:center;justify-content:center}button.p{background:var(--or);border-color:var(--or);color:#17120c}button.d{border-color:var(--cr);color:var(--crt)}button.s{min-height:38px;padding:6px 13px;font-size:14px}button.i{width:40px;min-height:40px;padding:0;border-color:transparent;background:none;color:var(--mut)}button[disabled]{opacity:.5;cursor:default}:focus-visible{outline:3px solid var(--or);outline-offset:2px}
.fx{display:grid;grid-template-columns:auto minmax(0,1fr);gap:6px 16px;margin:0}.fx dt{color:var(--mut)}.fx dd{margin:0;font-weight:600;overflow-wrap:anywhere}.bl{list-style:disc;padding-left:20px;display:grid;gap:4px}
.a{display:grid;grid-template-columns:minmax(140px,220px) minmax(120px,auto) minmax(120px,auto);gap:10px;align-items:end;justify-content:start}.g{display:grid;grid-template-columns:1fr 1fr;gap:12px}.l a{color:inherit;font-weight:600;font-size:14px;text-decoration-color:var(--or);text-decoration-thickness:2px;text-underline-offset:4px}
svg{width:18px;height:18px;flex:none;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}.t{display:inline-flex;gap:6px;align-items:center;font-weight:600;font-size:13px;padding:3px 9px;border-radius:5px;white-space:nowrap}.t svg{width:15px;height:15px}.t.ok{background:var(--oks);color:var(--okt)}.t.wa{background:var(--was);color:var(--wat)}.t.cr{background:var(--crs);color:var(--crt)}
ul,ol{list-style:none;margin:0;padding:0}.dv{margin:0 -18px}.dv li{display:flex;gap:10px;align-items:flex-start;padding:12px 14px 12px 18px;border-top:1px solid var(--ln)}.dv li>div{flex:1;min-width:0}.dv .t{margin-top:2px}.dv form{margin-top:-6px}.st li{padding:4px 0}.st .y{color:var(--okt)}.st .n{color:var(--crt);font-weight:600}.st .w{color:var(--mut)}
details summary{cursor:pointer;font-weight:600;font-size:14.5px;min-height:32px}details form{display:grid;gap:14px;margin-top:10px}
.lk{display:grid;grid-template-columns:minmax(0,1fr) minmax(70px,.8fr) minmax(0,1fr) minmax(70px,.8fr) minmax(0,1fr);align-items:center}.nd{display:grid;justify-items:center;text-align:center;gap:2px;padding:14px 10px;border:1.5px solid var(--ln2);border-radius:10px;min-height:112px;align-content:center;min-width:0;overflow-wrap:anywhere}.nd svg{width:26px;height:26px;margin-bottom:4px;color:var(--ic)}.nd small{color:var(--mut);font-size:13px;line-height:1.35}.nd small b{display:block;color:var(--ink)}.nd.on{border-color:var(--ok)}.nd.on svg{color:var(--ok)}
.sg{--c:var(--ok);display:grid;gap:7px;text-align:center;font-size:13px;font-weight:600;color:var(--okt);padding-top:22px}.sg>span{min-height:20px;padding:0 4px;line-height:1.25}.sg.wait{--c:var(--wa);color:var(--wat)}.sg.off{--c:var(--cr);color:var(--crt)}.sg.idle{--c:var(--ln2);color:var(--mut)}
.ln{position:relative;height:2px;margin-right:9px;background:var(--c)}.ln::after{content:"";position:absolute;right:-8px;top:-5px;border:6px solid transparent;border-left:9px solid var(--c);border-right:0}.wait .ln,.idle .ln{background:repeating-linear-gradient(90deg,var(--c) 0 6px,transparent 6px 12px)}.off .ln{background:linear-gradient(90deg,var(--c) 0 32%,transparent 32% 68%,var(--c) 68%)}
.ln i{position:absolute;top:-3px;width:8px;height:8px;border-radius:50%;background:var(--c);margin-left:-4px;animation:f 2.4s linear infinite}.ln i:nth-child(1){left:20%}.ln i:nth-child(2){left:50%;animation-delay:-.8s}.ln i:nth-child(3){left:80%;animation-delay:-1.6s}.wait .ln i{animation-duration:3.6s}@keyframes f{from{left:0}to{left:100%}}.br{position:absolute;left:50%;top:-12px;margin-left:-13px;width:26px;height:26px;border-radius:50%;background:var(--crs);color:var(--crt);display:grid;place-items:center}.br svg{width:15px;height:15px}
.sp svg{animation:r 1.4s linear infinite}@keyframes r{to{transform:rotate(360deg)}}
@media(max-width:860px){.two{grid-template-columns:minmax(0,1fr)}}
@media(max-width:640px){body{padding:18px 14px 40px}main,.two,.two>div{gap:14px}h1{font-size:21px}.c{padding:14px}.dv{margin:0 -14px}.dv li{padding-left:14px;flex-wrap:wrap}.dv li>div{flex:1 1 100%}.dv li form{margin:-8px 0 -6px auto}.a{grid-template-columns:1fr 1fr}.a label{grid-column:1/-1}.hh form,.hh button{width:100%}
.lk{grid-template-columns:1fr}.nd{grid-template-columns:26px minmax(0,1fr);column-gap:14px;justify-items:start;text-align:left;padding:11px 14px;min-height:0;row-gap:0}.nd svg{grid-row:1/span 2;align-self:center;margin:0}.nd b,.nd small{grid-column:2}.sg{grid-template-columns:27px 1fr;align-items:center;padding:0;text-align:left;gap:0}.sg>span{padding-left:14px}.ln{width:2px;height:34px;margin:0 0 8px;justify-self:end}.ln::after{right:-5px;top:auto;bottom:-8px;border:6px solid transparent;border-top:9px solid var(--c);border-bottom:0}.wait .ln,.idle .ln{background:repeating-linear-gradient(var(--c) 0 6px,transparent 6px 12px)}.off .ln{background:linear-gradient(var(--c) 0 32%,transparent 32% 68%,var(--c) 68%)}.ln i{left:1px!important;animation-name:v}.br{left:1px;top:4px}@keyframes v{from{top:0}to{top:100%}}}
@media(prefers-reduced-motion:reduce){.ln i,.sp svg{animation:none}}"""


def dur(m, en=False):
    return f"{m} min" if m < 60 else f"{m // 60} h" if m % 60 == 0 else f"{m // 60} h {m % 60} min"


def ic(n):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{IC[n]}</svg>'


def page(lang, csrf, may, names, q, s, pre, ai, linked, paired, diag, home="", ip="", devs=None, chk=None, hist=(), full=False, ver="", z=None):
    en = not lang.lower().startswith("pt")
    t, e, g = T["en" if en else "pt"], html.escape, "en" if en else "pt"
    clock = lambda x: time.strftime("%H:%M" if x - time.time() < 72000 else "%d/%m %H:%M", time.localtime(x))  # noqa: E731
    hid = lambda **k: "".join(f"<input type=hidden name={a} value='{e(str(b), True)}'>" for a, b in {"csrf": csrf, **k}.items())  # noqa: E731
    opts = lambda v, top: "".join(f"<option value={m}{' selected' if m == v else ''}>{dur(m)}</option>" for m in sorted({*[d for d in DUR if d <= top], v}))  # noqa: E731
    only = f"<p class=m>{t['only'].format(e(', '.join(names)))}</p>" if names else f"<p class=m>{t['nobody']}</p>"
    chk = chk or {"run": False, "t": 0, "res": {}}
    run = chk["run"] and time.time() - chk["t"] < 120

    def ago(x):
        m = max(0, round((time.time() - x) / 60))
        return t["now"] if m < 1 else t["min"].format(m) if m < 60 else t["hr"].format(round(m / 60)) if m < 36 * 60 else t["dy"].format(round(m / 1440))

    def person(x):
        role = (x.get("role") or {}).get(g) or ""
        return e(x["who"]), e(role)

    # ---- title
    x = s or q
    who, role = person(x) if x else ("", "")
    if s:
        h1, h2 = t["open"].format(who), f"{e(s['subject'])}. {t['until'].format(clock(s['end']))}"
    elif q:
        h1, h2 = (t["test"], t["test2"]) if q["kind"] == "test" else (t["ai1"], t["ai2"]) if q["kind"] == "ai" else (t["sv_new"] if q["new"] else t["sv_ch"], t["sv2"]) if q["kind"] == "save" else (t["ask"].format(who), t["ask2"])
    elif linked:
        h1, h2 = t["none"], t["none2"]
    else:
        h1, h2 = (t["ko"], t["ko2"]) if diag["bad"] is not None else (t["wait"], "") if diag["i"] >= 0 else (t["ko"], "")
    stop = f"<form method=post action=reply>{hid()}<button class=d name=do value=end>{t['stop']}</button></form>" if s and may else ""
    out = [f"<header class=hh><div><h1>{h1}</h1>{f'<p>{h2}</p>' if h2 else ''}</div>{stop}</header>"]
    if s and not may:
        out[0] = out[0].replace("</header>", f"{only}</header>")

    # ---- request
    if q:
        b = ""
        if q["kind"] == "ai":
            b = "<ul class=bl>" + "".join(f"<li>{v}</li>" for v in t["ai3"]) + "</ul>"
        elif q["kind"] == "save":
            rows = [(t["sv_when"], e(q["when"][g]))] if q["when"][g] else []
            if not rows and q["say"]:
                rows = [(t["sv_say"], e(q["say"]))]
            rows.append((t["sv_does"], "<br>".join(e(v[:1].upper() + v[1:]) for v in q["tell"][g])))
            b = f"<h2>{e(q['subject'])}</h2><dl class=fx>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>"
        elif q["kind"] != "test":
            b = f"<div><h2>{e(q['subject'])}</h2>" + (f"<p>{e(q['reason'])}</p>" if q["reason"] else "") + "</div>"
        b += f"<p class=m>{t['by'].format(who + (', ' + role if role else ''))} {t['exp'].format(clock(q['exp']))}</p>"
        if may:
            d = ""
            if q["kind"] == "remote":
                d = f"<label>{t['for']}<select name=min>{opts(q['minutes'], 1440)}</select></label>"
            elif q["kind"] == "ai":
                d = f"<label>{t['for']}<select name=min>" + "".join(f"<option value={n}{' selected' if n == q['days'] else ''}>{n} {t['day'] if n == 1 else t['dayz']}</option>" for n in sorted({*[n for n in AID if n <= q["days"]], q["days"]})) + "</select></label>"
            b += f"<form method=post action=reply class=a>{hid(id=q['id'])}{d}<button name=do value=no>{t['no']}</button><button class=p name=do value=ok>{t['yes']}</button></form>"
        else:
            b += only
        out.append(f"<section class='c q'>{b}</section>")

    # ---- connection graphic: this home, NetBird, HA Manager and who is there
    bad = diag["bad"] if not linked else None
    if linked:
        a, b = ("on", t["g_on"]), ("on", t["g_ses"]) if s else ("wait", t["g_you"]) if q else ("on", t["g_on"])
    elif diag["i"] < 0:
        a = b = ("idle", t["g_new"])
    elif bad == 0:
        a, b = ("off", t["g_bad"][0]), ("idle", " ")
    elif bad is not None:
        a, b = ("on", t["g_on"]), ("off", t["g_bad"][bad])
    else:
        a, b = ("on" if diag["i"] > 0 else "wait", t["g_on"] if diag["i"] > 0 else t["g_wait"]), ("wait", t["g_wait"])
    here = f"<b>{who}</b>{role}" if x and linked else t["empty"]
    nodes = [("house", "Home Assistant", e(home), "on"), ("shield", "NetBird", t["priv"] + (f"<br>{e(ip)}" if ip else ""), a[0]), ("server", "HA Manager", here, b[0])]
    line = lambda k: f"<div class='sg {k[0]}'><div class=ln>{'<i></i><i></i><i></i>' if k[0] == 'on' else '<i></i>' if k[0] == 'wait' else ''}{f'<span class=br>{ic(chr(120))}</span>' if k[0] == 'off' else ''}</div><span>{k[1]}</span></div>"  # noqa: E731
    box = lambda n: f"<div class='nd {'on' if n[3] == 'on' else ''}'>{ic(n[0])}<b>{n[1]}</b><small>{n[2]}</small></div>"  # noqa: E731
    alt = e(f"Home Assistant, {a[1]}, NetBird, {b[1]}, HA Manager".replace("  ", " "), True)
    out.append(f"<section class=c><div class=lk role=group aria-label='{alt}'>{box(nodes[0])}{line(a)}{box(nodes[1])}{line(b)}{box(nodes[2])}</div></section>")
    if not linked:
        i = diag["i"]
        if i < 0:
            b = f"<p>{t['nocode']}</p>"
        else:
            b = "<ol class=st>" + "".join(f"<li class={'n' if bad == n else 'y' if n < i else 'w'}>{'✕' if bad == n else '✓' if n < i else '○'} {v}</li>" for n, v in enumerate(t["steps"])) + "</ol>" + (f"<p>{t['fix'][bad]}</p>" if bad is not None else "")
        out.append(f"<section class=c><h2>{t['conn']}</h2>{b}</section>")

    # ---- devices
    left, right = [], []
    if devs:
        show = devs if full else [d for d in devs if d["s"] == "off" or d["back"] or chk["res"].get(d["id"]) == "no"]
        keep = {"todos": 1} if full else {}

        def one(d):
            r, off = chk["res"].get(d["id"]), d["s"] == "off"
            k = ("wa sp", "refresh", t["chking"]) if run and r == "run" else ("wa", "hand", t["s_wake"]) if off and r == "wake" else ("cr", "off", t["s_off"]) if off else ("ok", "check", t["s_back"] if d["back"] else t["s_ok"])
            lt = datetime.fromisoformat(d["last"]).timestamp() if d["last"] else None
            m = (t["last"].format(ago(lt)) if lt else t["last0"]) + ("" if off or d["bat"] is None else ", " + t["bat"].format(d["bat"])) + "."
            if off:
                m += " " + (t["h_sys"] if d["sys"] else t["h_wake"] if d["sleepy"] else t["h_off"])
            nm = e(d["name"])
            return f"<li><div><b>{nm}</b><p class=m>{m}</p></div><span class='t {k[0]}'>{ic(k[1])}{k[2]}</span><form method=post action=reply>{hid(dev=d['id'], **keep)}<button class=i name=do value=chk title='{e(t['one'].format(d['name']), True)}' aria-label='{e(t['one'].format(d['name']), True)}'{' disabled' if run else ''}>{ic('refresh')}</button></form></li>"
        n = sum(d["s"] == "ok" for d in devs)
        b = f"<div class=h><h2>{t['dev']}</h2></div><div class=h><p><b>{n} {t['of']} {len(devs)}</b> online" + (f". <span class=m>{t['chked'].format(clock(chk['t']))}</span>" if chk["t"] and not run else "") + f"</p><form method=post action=reply>{hid(**keep)}<button class='s{' sp' if run else ''}' name=do value=chk{' disabled' if run else ''}>{ic('refresh')}{t['chking'] if run else t['chk']}</button></form></div>"
        b += f"<ul class=dv>{''.join(one(d) for d in sorted(show, key=lambda d: d['s'] != 'off'))}</ul>" if show else f"<p class=m>{t['fine']}</p>"
        b += f"<p class=l><a href='{'./' if full else './?todos=1'}'>{t['few'] if full else t['all'].format(len(devs))}</a></p>"
        left.append(f"<section class=c>{b}</section>")

    # ---- AI assistant, pre-authorisation, visits
    if ai:
        off = f"<form method=post action=reply>{hid()}<button name=do value=noai>{t['aioff']}</button></form>" if may else ""
        right.append(f"<section class=c><h2>{t['aih']}</h2><p>{t['aion'].format(e(ai['by']), time.strftime('%d/%m/%Y', time.localtime(ai['until'])))}</p>{off}</section>")
    if may:
        if pre:
            right.append(f"<section class=c><h2>{t['pre']}</h2><p>{t['pre_on'].format(clock(pre['until']), dur(pre['max']))} {t['pre_ai'] if pre['save'] else ''}</p><form method=post action=reply>{hid()}<button name=do value=nopre>{t['off']}</button></form></section>")
        else:
            days = "".join(f"<option value={d}>{d} {t['day'] if d == 1 else t['dayz']}</option>" for d in (1, 3, 7))
            right.append(f"<section class=c><h2>{t['pre']}</h2><p class=m>{t['pre2']} {t['pre_ai']}</p><details><summary>{t['on']}</summary><form method=post action=reply>{hid()}<div class=g><label>{t['days']}<select name=days>{days}</select></label><label>{t['max']}<select name=max>{opts(120, 1440)}</select></label></div><div><button class=p name=do value=pre>{t['on']}</button></div></form></details></section>")
    if paired:
        v = "".join(f"<li><div><b>{person(h)[0]}</b>{', ' + person(h)[1] if person(h)[1] else ''}<p class=m>{e(h['subject'])}, {(t['h_new'] if h.get('new') else t['h_ch']) if h['kind'] == 'save' else dur(max(1, round((h['end'] - h['t']) / 60)))}</p></div><span class=m>{ago(h['end'])}</span></li>" for h in list(hist)[:4])
        right.append(f"<section class=c><h2>{t['hist']}</h2>" + (f"<ul class=dv>{v}</ul>" if v else f"<p class=m>{t['hist0']}</p>") + "</section>")
    right.append(f"<p class=m>NC Inovar Agente {e(ver)}. {t['may'].format(e(', '.join(names))) if names else t['nobody'] if paired else ''}</p>")
    out.append(f"<div class=two><div>{''.join(left)}</div><div>{''.join(right)}</div></div>" if left else "".join(right))
    again = 3 if run else 5 if not linked else 60 if may and not q and not s and not pre else 20
    return (f"<!DOCTYPE html><html lang={'en' if en else 'pt'}><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><meta http-equiv=refresh content={again}>"
            + f"<title>NC Inovar</title><style>{CSS}</style><main>{''.join(out)}</main></html>")
