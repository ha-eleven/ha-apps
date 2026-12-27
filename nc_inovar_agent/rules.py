"""What an automation proposed by an AI assistant may contain.

The same file runs in HA Manager and in the agent of each home. The two check separately: a proposal that breaks a
rule is refused here, and would be refused again in the home. Only actions on this list exist; anything unknown is refused."""
import json

ON = {"turn_on", "turn_off", "toggle"}
OK = {
    "light": ON, "switch": ON, "input_boolean": ON, "siren": ON, "remote": ON,
    "fan": ON | {"set_percentage", "increase_speed", "decrease_speed", "set_preset_mode", "oscillate", "set_direction"},
    "cover": {"open_cover", "close_cover", "stop_cover", "toggle", "set_cover_position", "open_cover_tilt", "close_cover_tilt", "stop_cover_tilt", "toggle_cover_tilt", "set_cover_tilt_position"},
    "valve": {"open_valve", "close_valve", "stop_valve", "toggle", "set_valve_position"},
    "climate": ON | {"set_temperature", "set_hvac_mode", "set_preset_mode", "set_fan_mode", "set_humidity", "set_swing_mode"},
    "humidifier": ON | {"set_humidity", "set_mode"}, "water_heater": {"turn_on", "turn_off", "set_temperature", "set_operation_mode", "set_away_mode"},
    "media_player": ON | {"media_play", "media_pause", "media_stop", "media_play_pause", "media_next_track", "media_previous_track", "volume_set", "volume_up", "volume_down", "volume_mute", "select_source", "select_sound_mode"},
    "vacuum": {"start", "pause", "stop", "return_to_base", "locate"}, "lawn_mower": {"start_mowing", "pause", "dock"},
    "lock": {"lock", "unlock", "open"}, "alarm_control_panel": {"alarm_arm_home", "alarm_arm_away", "alarm_arm_night", "alarm_arm_vacation", "alarm_disarm"},
    "input_number": {"set_value", "increment", "decrement"}, "input_select": {"select_option", "select_next", "select_previous", "select_first", "select_last"},
    "input_text": {"set_value"}, "input_datetime": {"set_datetime"}, "input_button": {"press"}, "counter": {"increment", "decrement", "reset", "set_value"}, "timer": {"start", "pause", "cancel", "finish", "change"},
    "number": {"set_value"}, "select": {"select_option", "select_next", "select_previous", "select_first", "select_last"}, "button": {"press"},
    "scene": {"turn_on"}, "script": {"turn_on"}, "automation": {"turn_on", "turn_off"}, "homeassistant": ON | {"update_entity"},
    "persistent_notification": {"create", "dismiss"}, "tts": {"speak"},
}
NO_TARGET = {"persistent_notification", "notify"}
# These open the home or run something the list above cannot see. The client is always asked, even with pre-authorisation.
HARD = {("lock", "unlock"), ("lock", "open"), ("alarm_control_panel", "alarm_disarm"), ("script", "turn_on"), ("automation", "turn_off"), ("cover", "open_cover"), ("cover", "toggle"), ("cover", "set_cover_position"), ("homeassistant", "turn_on"), ("homeassistant", "toggle")}
TOP = {"id", "alias", "description", "triggers", "conditions", "actions", "mode", "max", "max_exceeded", "variables"}
VERB = {"turn_on": ("liga", "turns on"), "turn_off": ("desliga", "turns off"), "toggle": ("troca o estado de", "toggles"), "open_cover": ("abre", "opens"), "close_cover": ("fecha", "closes"), "stop_cover": ("pára", "stops"), "set_cover_position": ("muda a posição de", "changes the position of"),
        "open_valve": ("abre", "opens"), "close_valve": ("fecha", "closes"), "unlock": ("destranca", "unlocks"), "lock": ("tranca", "locks"), "open": ("abre", "opens"), "alarm_disarm": ("desarma", "disarms"), "set_temperature": ("muda a temperatura de", "changes the temperature of"),
        "set_hvac_mode": ("muda o modo de", "changes the mode of"), "set_value": ("muda o valor de", "changes the value of"), "press": ("carrega em", "presses"), "speak": ("fala em", "speaks on"), "start": ("inicia", "starts"), "media_play": ("toca", "plays"), "media_pause": ("pausa", "pauses"), "update_entity": ("lê de novo", "reads again")}


class Refused(ValueError):
    pass


def many(v):
    return v if isinstance(v, list) else [] if v is None else [v]


def check(cfg):
    """Raises Refused, or returns every action in order: [{"d": domain, "s": service, "e": [entities], "m": message, "hard": bool}]."""
    if not isinstance(cfg, dict):
        raise Refused("A automação não está num formato válido.")
    if len(json.dumps(cfg, ensure_ascii=False)) > 32000:
        raise Refused("A automação é demasiado grande.")
    if "use_blueprint" in cfg:
        raise Refused("As automações feitas com modelos (blueprints) só podem ser alteradas no Home Assistant.")
    extra = set(cfg) - TOP
    if extra:
        raise Refused(f"Campos não permitidos: {', '.join(sorted(map(str, extra)))[:200]}")
    for k in ("triggers", "actions"):
        if not isinstance(cfg.get(k), list) or not cfg[k]:
            raise Refused(f"Falta a lista “{k}”.")
    if not isinstance(cfg.get("conditions", []), list):
        raise Refused("“conditions” tem de ser uma lista.")
    if not isinstance(cfg.get("alias"), str) or not 1 <= len(cfg["alias"].strip()) <= 120:
        raise Refused("Escreva um nome (alias) com menos de 120 letras.")
    if cfg.get("mode", "single") not in ("single", "restart", "queued", "parallel"):
        raise Refused("Modo inválido.")
    _triggers(cfg["triggers"])
    out = []
    _steps(cfg["actions"], out, 0)
    if not any(x["d"] for x in out):
        raise Refused("A automação não faz nada: junte pelo menos uma acção.")
    if len(out) > 60:
        raise Refused("A automação tem demasiadas acções.")
    return out


def _triggers(ts):
    for t in many(ts):
        if not isinstance(t, dict):
            raise Refused("Início inválido.")
        k = str(t.get("trigger") or t.get("platform") or "")
        if k == "webhook":
            raise Refused("Não é permitido iniciar por webhook: abre uma entrada na casa.")
        if not k and "triggers" not in t:
            raise Refused("Início inválido.")
        if "triggers" in t:
            _triggers(t["triggers"])


def _steps(xs, out, depth):
    if depth > 8:
        raise Refused("A automação tem demasiados níveis.")
    for x in many(xs):
        if isinstance(x, str):  # a condition written as a template
            continue
        if not isinstance(x, dict):
            raise Refused("Acção inválida.")
        if "action" in x or "service" in x or "service_template" in x or "perform_action" in x:
            _call(x, out)
        elif "choose" in x:
            for c in many(x["choose"]):
                if not isinstance(c, dict):
                    raise Refused("Acção inválida.")
                _steps(c.get("sequence"), out, depth + 1)
            _steps(x.get("default"), out, depth + 1)
        elif "if" in x:
            _steps(x.get("then"), out, depth + 1)
            _steps(x.get("else"), out, depth + 1)
        elif "repeat" in x:
            if not isinstance(x["repeat"], dict):
                raise Refused("Acção inválida.")
            _steps(x["repeat"].get("sequence"), out, depth + 1)
        elif "parallel" in x:
            _steps(x["parallel"], out, depth + 1)
        elif "sequence" in x:
            _steps(x["sequence"], out, depth + 1)
        elif "wait_for_trigger" in x:
            _triggers(x["wait_for_trigger"])
        elif "event" in x or "device_id" in x or "scene" in x or not ({"delay", "wait_template", "condition", "stop", "variables", "and", "or", "not"} & set(x)):
            raise Refused("Acção não permitida: " + ", ".join(sorted(map(str, x)))[:120] + ". Use “action” com “target: entity_id”.")


def _call(x, out):
    name = x.get("action", x.get("service"))
    if not isinstance(name, str) or name.count(".") != 1 or "{" in name:
        raise Refused("O nome da acção não é válido.")
    if set(x) - {"action", "service", "target", "data", "metadata", "alias", "enabled", "continue_on_error", "response_variable"}:
        raise Refused(f"Campos não permitidos em {name}.")
    d, s = name.split(".")
    data, target = x.get("data") or {}, x.get("target") or {}
    if not isinstance(data, dict) or not isinstance(target, dict):
        raise Refused(f"Dados inválidos em {name}.")
    phone = d == "notify" and (s.startswith("mobile_app_") or s == "send_message")
    if not phone and s not in OK.get(d, ()):
        raise Refused(f"Acção não permitida: {name}")
    if set(target) - {"entity_id"} or {"entity_id", "device_id", "area_id", "label_id", "floor_id"} & set(data):
        raise Refused(f"Em {name}, escolha os equipamentos um a um em “target: entity_id”.")
    es = many(target.get("entity_id"))
    if any(not isinstance(e, str) or "{" in e or "." not in e or e in ("all", "none") for e in es):
        raise Refused(f"Equipamento inválido em {name}.")
    if not es and not (d in NO_TARGET and s != "send_message"):
        raise Refused(f"Falta o equipamento em {name}.")
    if d == "tts":
        es = [e for e in many(data.get("media_player_entity_id")) if isinstance(e, str)] or es
    if d not in ("homeassistant", "notify", "tts") and any(e.split(".")[0] not in (d, "group") for e in es):
        raise Refused(f"{name} não serve para este equipamento.")
    out.append({"d": d, "s": s, "e": es, "m": str(data.get("message") or "")[:300], "hard": (d, s) in HARD or d == "homeassistant" and any(e.split(".")[0] in ("lock", "cover", "alarm_control_panel", "script") for e in es)})


def soft_cover(facts, cls):
    """Blinds are ordinary. Garage doors, gates and doors open the home. cls: entity -> device class."""
    return [{**f, "hard": any(cls.get(e) in ("garage", "gate", "door", None) for e in f["e"])} if f["d"] == "cover" and f["hard"] else f for f in facts]


def tell(facts, name, en=False):
    """The actions in plain words, from the automation itself and not from what somebody says about it."""
    out = []
    for f in facts:
        if f["d"] == "notify" or f["d"] == "persistent_notification":
            if f["s"] == "dismiss":
                t = "retira um aviso" if not en else "removes a notice"
            else:
                to = ", ".join(name(e) for e in f["e"]) or ("Home Assistant" if f["d"][0] == "p" else f["s"][11:].replace("_", " "))
                t = f"envia um aviso para {to}: “{f['m']}”" if not en else f"sends a notice to {to}: “{f['m']}”"
        else:
            v = VERB.get(f["s"])
            t = f"{v[en] if v else f['d'] + '.' + f['s'] + (' em' if not en else ' on')} {', '.join(name(e) for e in f['e'])}"
        if t not in out:
            out.append(t)
    return out
