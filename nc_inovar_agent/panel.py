"""The page the home sees in the Home Assistant side bar. Plain HTML, no scripts."""
import html
import time

T = {
    "pt": {"none": "Não há pedidos", "none2": "Quando a NC Inovar precisar de entrar na sua casa, o pedido aparece aqui.", "ask": "A NC Inovar pede acesso", "by": "Pedido por {}.", "test": "Pedido de teste", "test2": "Toque em Aceitar para confirmar que recebe os nossos pedidos. Nada é aberto.",
           "ai": "Vai ser usado um assistente de IA (Claude).", "ai_full": "Pode alterar o sistema. É feita uma cópia de segurança antes.", "ai_read": "Só pode ver, não altera nada.", "ai_data": "Dados da sua casa são enviados para esse serviço.", "for": "Durante", "yes": "Aceitar", "no": "Recusar", "exp": "O pedido expira às {}.",
           "open": "Sessão aberta", "until": "Termina às {}.", "stop": "Terminar agora", "pre": "Pré-autorização", "pre2": "Aceita pedidos sem perguntar, dentro destes limites. Pode desligar a qualquer momento.", "pre_on": "Activa até {}, sessões até {}.", "pre_ai": "Inclui assistente de IA.", "days": "Válida por", "max": "Sessão até", "day": "dia", "dayz": "dias", "inc": "Incluir assistente de IA", "on": "Activar", "off": "Desligar",
           "only": "Só pode responder: {}.", "nobody": "A NC Inovar ainda não registou quem pode responder nesta casa.", "ok": "Ligado à NC Inovar", "ko": "Sem ligação à NC Inovar", "nocode": "Falta o código de ligação. Abra a configuração desta app, cole a linha criada no HA Manager e reinicie a app.", "conn": "Ligação ao HA Manager",
           "steps": ["NetBird ligado neste servidor", "O HA Manager responde", "O certificado é o esperado", "O código foi aceite"],
           "fix": ["A app NetBird não está ligada. Abra-a, confirme a chave de registo e inicie-a.", "O NetBird está ligado, mas o HA Manager não responde. Falta a regra “nc-clientes para nc-painel, 8450”, este servidor não está no grupo nc-clientes, ou o VPS está desligado.", "O certificado não corresponde ao código. O código é de outra instalação, ou alguém está no meio da ligação. Não continue sem perceber porquê.", "O código já foi usado, expirou ou está incompleto. Crie outro no HA Manager, cole-o na configuração e reinicie a app."]},
    "en": {"none": "No requests", "none2": "When NC Inovar needs to enter your home, the request appears here.", "ask": "NC Inovar requests access", "by": "Requested by {}.", "test": "Test request", "test2": "Tap Accept to confirm you receive our requests. Nothing is opened.",
           "ai": "An AI assistant (Claude) will be used.", "ai_full": "It can change the system. A backup is made first.", "ai_read": "It can only look, not change anything.", "ai_data": "Data from your home is sent to that service.", "for": "For", "yes": "Accept", "no": "Decline", "exp": "The request expires at {}.",
           "open": "Session open", "until": "Ends at {}.", "stop": "End now", "pre": "Pre-authorisation", "pre2": "Accepts requests without asking, within these limits. You can turn it off at any time.", "pre_on": "On until {}, sessions up to {}.", "pre_ai": "Includes AI assistant.", "days": "Valid for", "max": "Session up to", "day": "day", "dayz": "days", "inc": "Include AI assistant", "on": "Turn on", "off": "Turn off",
           "only": "Only {} may answer.", "nobody": "NC Inovar has not registered who may answer in this home yet.", "ok": "Connected to NC Inovar", "ko": "Not connected to NC Inovar", "nocode": "The connection code is missing. Open this app’s configuration, paste the line created in HA Manager and restart the app.", "conn": "Connection to HA Manager",
           "steps": ["NetBird connected on this server", "HA Manager responds", "The certificate is the expected one", "The code was accepted"],
           "fix": ["The NetBird app is not connected. Open it, check the setup key and start it.", "NetBird is connected, but HA Manager does not respond. The rule “nc-clientes to nc-painel, 8450” is missing, this server is not in the nc-clientes group, or the VPS is off.", "The certificate does not match the code. The code is from another installation, or someone is in the middle of the connection. Do not continue without knowing why.", "The code was already used, has expired or is incomplete. Create another in HA Manager, paste it in the configuration and restart the app."]}}
DUR = [15, 30, 60, 120, 240, 480, 720, 1440]
CSS = """:root{color-scheme:light dark;--bg:#ecf0f1;--sf:#fff;--ink:#13191c;--mut:#526069;--ln:#d5dcdf;--or:#ef8322;--ok:#0a6b2e;--cr:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#0f1518;--sf:#192125;--ink:#eef2f3;--mut:#a3b1b8;--ln:#2e3b41;--ok:#5fd08a;--cr:#ff8f86}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif;padding:22px 16px}main{max-width:560px;margin:0 auto}h1{font-size:20px;margin:0 0 16px}h2{font-size:18px;margin:0 0 8px;line-height:1.3}p{margin:0 0 10px;overflow-wrap:anywhere}
.c{background:var(--sf);border:1px solid var(--ln);border-radius:12px;padding:18px 20px;margin-bottom:14px}.m{color:var(--mut);font-size:14.5px}form{margin-top:14px}.r{display:flex;gap:10px;margin-top:14px;flex-wrap:wrap}label{display:block;font-weight:600;font-size:14.5px;flex:1;min-width:130px}label.k{display:flex;gap:10px;align-items:center;margin-top:14px}
select{display:block;width:100%;margin-top:5px;font:inherit;min-height:44px;padding:8px 10px;border-radius:7px;border:1px solid var(--ln);background:var(--sf);color:var(--ink)}input[type=checkbox]{width:20px;height:20px;accent-color:var(--or)}
button{flex:1;min-height:48px;border-radius:7px;border:1px solid var(--ln);background:transparent;color:inherit;font:600 16px system-ui;cursor:pointer}button.p{background:var(--or);border-color:var(--or);color:#13191c}button.d{border-color:var(--cr);color:var(--cr)}:focus-visible{outline:3px solid var(--or);outline-offset:2px}
ol{list-style:none;margin:0 0 10px;padding:0}li{padding:4px 0}li.y{color:var(--ok)}li.x{color:var(--cr);font-weight:600}li.w{color:var(--mut)}"""


def dur(m, en=False):
    return f"{m} min" if m < 60 else f"{m // 60} h" if m % 60 == 0 else f"{m // 60} h {m % 60} min"


def page(lang, csrf, may, names, q, s, pre, linked, paired, diag):
    en = not lang.lower().startswith("pt")
    t, e = T["en" if en else "pt"], html.escape
    clock = lambda x: time.strftime("%H:%M" if x - time.time() < 72000 else "%d/%m %H:%M", time.localtime(x))  # noqa: E731
    hid = lambda **k: "".join(f"<input type=hidden name={a} value='{e(str(b))}'>" for a, b in {"csrf": csrf, **k}.items())  # noqa: E731
    opts = lambda v, top: "".join(f"<option value={m}{' selected' if m == v else ''}>{dur(m)}</option>" for m in sorted({*[d for d in DUR if d <= top], v}))  # noqa: E731
    only = f"<p class=m>{t['only'].format(e(', '.join(names)))}</p>" if names else f"<p class=m>{t['nobody']}</p>"
    out = []
    if q:
        if q["kind"] == "test":
            b = f"<h2>{t['test']}</h2><p>{t['test2']}</p>"
        else:
            b = f"<h2>{t['ask']}</h2><p><b>{e(q['subject'])}</b></p>" + (f"<p>{e(q['reason'])}</p>" if q["reason"] else "") + f"<p class=m>{t['by'].format(e(q['who']))}</p>"
            if q["kind"] == "claude":
                b += f"<p>{t['ai']} {t['ai_full'] if q['mode'] == 'full' else t['ai_read']} {t['ai_data']}</p>"
        if may:
            d = "" if q["kind"] == "test" else f"<label>{t['for']}<select name=min>{opts(q['minutes'], 240 if q['kind'] == 'claude' else 1440)}</select></label>"
            b += f"<form method=post action=reply>{hid(id=q['id'])}{d}<div class=r><button name=do value=no>{t['no']}</button><button class=p name=do value=ok>{t['yes']}</button></div></form>"
        else:
            b += only
        out.append(f"<section class=c>{b}<p class=m style='margin:12px 0 0'>{t['exp'].format(clock(q['exp']))}</p></section>")
    if s:
        b = f"<h2>{t['open']}</h2><p>{e(s['subject'])}</p><p class=m>{e(s['who'])}. {t['until'].format(clock(s['end']))}</p>" + (f"<p class=m>{t['ai']}</p>" if s["kind"] == "claude" else "")
        out.append(f"<section class=c>{b}" + (f"<form method=post action=reply>{hid()}<div class=r><button class=d name=do value=end>{t['stop']}</button></div></form>" if may else only) + "</section>")
    if not q and not s and paired:
        out.append(f"<section class=c><h2>{t['none']}</h2><p class=m>{t['none2']}</p>{'' if may else only}</section>")
    if may:
        if pre:
            out.append(f"<section class=c><h2>{t['pre']}</h2><p>{t['pre_on'].format(clock(pre['until']), dur(pre['max']))} {t['pre_ai'] if pre['ai'] else ''}</p><form method=post action=reply>{hid()}<div class=r><button name=do value=nopre>{t['off']}</button></div></form></section>")
        else:
            days = "".join(f"<option value={d}>{d} {t['day'] if d == 1 else t['dayz']}</option>" for d in (1, 3, 7))
            out.append(f"<section class=c><h2>{t['pre']}</h2><p class=m>{t['pre2']}</p><form method=post action=reply>{hid()}<div class=r><label>{t['days']}<select name=days>{days}</select></label><label>{t['max']}<select name=max>{opts(120, 1440)}</select></label></div><label class=k><input type=checkbox name=ai value=1>{t['inc']}</label><div class=r><button name=do value=pre>{t['on']}</button></div></form></section>")
    if not linked:
        i, bad = diag["i"], diag["bad"]
        if i < 0:
            b = f"<p>{t['nocode']}</p>"
        else:
            b = "<ol>" + "".join(f"<li class={'x' if bad == n else 'y' if n < i else 'w'}>{'✕' if bad == n else '✓' if n < i else '○'} {x}</li>" for n, x in enumerate(t["steps"])) + "</ol>" + (f"<p>{t['fix'][bad]}</p>" if bad is not None else "")
        out.append(f"<section class=c><h2>{t['conn']}</h2>{b}</section>")
    return (f"<!DOCTYPE html><html lang={'en' if en else 'pt'}><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>" + f"<meta http-equiv=refresh content={5 if not linked else 60 if may and not q and not s and not pre else 20}>"
            + f"<title>NC Inovar</title><style>{CSS}</style><main><h1>NC Inovar</h1>{''.join(out)}<p class=m>{t['ok'] if linked else t['ko']}</p></main></html>")
