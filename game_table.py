"""Operaciones de mesa: dados, vida, condiciones, descansos y economía.

No depende de Flet; los cambios se guardan con la ficha del personaje.
"""
from __future__ import annotations

import copy
import random
import re
from datetime import datetime, timezone

DICE_RE = re.compile(r"^\s*(\d{1,2})d(4|6|8|10|12|20|100)([+-]\d{1,3})?\s*$", re.I)
CONDITIONS = (
    "Agarrado", "Asustado", "Aturdido", "Cegado", "Derribado", "Envenenado",
    "Ensordecido", "Hechizado", "Incapacitado", "Inconsciente",
    "Invisible", "Paralizado", "Petrificado", "Restringido",
)


def default_table():
    return {
        "conditions": [], "dice_history": [],
        "death_saves": {"success": 0, "failure": 0},
        "hit_dice_used": 0, "short_rest_benefits": 0,
        "currency": {"gem_pieces": 0, "transactions": []},
        "events": [],
    }


def table_state(character):
    if not isinstance(character, dict):
        raise TypeError("La ficha debe ser un diccionario")
    obj = character.setdefault("tabletop", {})
    if not isinstance(obj, dict):
        obj = {}
        character["tabletop"] = obj
    defaults = default_table()
    for key, value in defaults.items():
        if not isinstance(obj.get(key), type(value)):
            obj[key] = copy.deepcopy(value)
    for key in ("death_saves", "currency"):
        for field, default in defaults[key].items():
            if field not in obj[key]:
                obj[key][field] = copy.deepcopy(default)
    return obj


def roll_dice(expression, mode="normal", rng=None):
    match = DICE_RE.fullmatch(str(expression))
    if not match:
        raise ValueError("Usa 1d20+5, 2d6 o 1d8-1")
    count, sides = int(match[1]), int(match[2])
    bonus = int(match[3] or 0)
    if not 1 <= count <= 30 or abs(bonus) > 100:
        raise ValueError("Número de dados o modificador fuera de rango")
    if mode not in ("normal", "ventaja", "desventaja"):
        raise ValueError("Modo de dados no válido")
    if mode != "normal" and (count != 1 or sides != 20):
        raise ValueError("Ventaja y desventaja requieren 1d20")
    roller = rng or random.SystemRandom()
    results = [roller.randint(1, sides) for _ in range(2 if mode != "normal" else count)]
    kept = max(results) if mode == "ventaja" else min(results) if mode == "desventaja" else sum(results)
    return {"expression": str(expression).strip(), "mode": mode,
            "dice": results, "bonus": bonus, "total": kept + bonus}


def record_roll(character, expression, mode="normal", rng=None):
    entry = roll_dice(expression, mode=mode, rng=rng)
    table = table_state(character)
    table["dice_history"].insert(0, entry)
    del table["dice_history"][30:]
    return entry


def apply_damage(character, amount):
    if type(amount) is not int or amount < 0:
        raise ValueError("Daño inválido")
    temporary = max(0, int(character.get("temp_hp") or 0))
    absorbed = min(temporary, amount)
    character["temp_hp"] = temporary - absorbed
    character["current_hp"] = max(0, int(character.get("current_hp") or 0) - (amount - absorbed))
    return character["current_hp"]


def heal(character, amount):
    if type(amount) is not int or amount < 0:
        raise ValueError("Curación inválida")
    maximum = max(0, int(character.get("max_hp") or 0))
    character["current_hp"] = min(maximum, max(0, int(character.get("current_hp") or 0)) + amount)
    return character["current_hp"]


def death_save(character, kind):
    if kind not in ("success", "failure", "reset"):
        raise ValueError("Salvación inválida")
    saves = table_state(character)["death_saves"]
    if kind == "reset":
        saves["success"] = saves["failure"] = 0
    else:
        saves[kind] = min(3, max(0, int(saves.get(kind) or 0)) + 1)
    return dict(saves)


def toggle_condition(character, condition):
    if condition not in CONDITIONS:
        raise ValueError("Condición desconocida")
    conditions = table_state(character)["conditions"]
    if condition in conditions:
        conditions.remove(condition)
    else:
        conditions.append(condition)
    return list(conditions)


def spend_hit_die(character):
    table = table_state(character)
    total = max(1, int(character.get("level") or 1))
    used = int(table.get("hit_dice_used") or 0)
    if used >= total:
        raise ValueError("Sin dados de golpe disponibles")
    table["hit_dice_used"] = used + 1
    return total - table["hit_dice_used"]


def take_rest(character, kind):
    if kind not in ("short", "long"):
        raise ValueError("Descanso inválido")
    table = table_state(character)
    if kind == "short":
        if table["short_rest_benefits"] >= 2:
            raise ValueError("Ya se usaron dos beneficios de descanso corto")
        table["short_rest_benefits"] += 1
    else:
        table["short_rest_benefits"] = 0
        table["hit_dice_used"] = 0
        character["current_hp"] = max(0, int(character.get("max_hp") or 0))
        death_save(character, "reset")
    table["events"].insert(0, {"type": kind, "at": datetime.now(timezone.utc).isoformat()})
    del table["events"][30:]
    return table


def change_gems(character, delta, reason=""):
    if type(delta) is not int or delta == 0:
        raise ValueError("El importe debe ser un entero distinto de cero")
    currency = table_state(character)["currency"]
    balance = int(currency["gem_pieces"]) + delta
    if balance < 0:
        raise ValueError("Saldo insuficiente")
    currency["gem_pieces"] = balance
    currency["transactions"].insert(0, {"delta": delta, "reason": str(reason)[:100]})
    del currency["transactions"][30:]
    return balance
