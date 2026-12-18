"""Reglas configurables y administración conservadora de objetos mágicos.

Se basan en data/rules.json. No se automatizan efectos que requieren decisiones
del director de juego (p. ej. una propiedad compleja de arma).
"""
from __future__ import annotations

RARITY = {"Common": (1, 1), "Uncommon": (2, 1), "Rare": (4, 5),
          "Very Rare": (6, 11), "Legendary": (8, 17)}
CAMPAIGN_DEFAULTS = {
    "crystalpunk_rests": True,
    "crystalpunk_magic_item_slots": True,
    "edge_die": False,
    "resurrection_optional": False,
    "blaze_of_glory": False,
}
WEAPON_SPECIAL = ("arcanic", "defender", "pierce", "burst", "erupt", "cleave")


def campaign_rules(config):
    src = config.get("rules") if isinstance(config, dict) else None
    src = src if isinstance(src, dict) else {}
    out = dict(CAMPAIGN_DEFAULTS)
    for key in out:
        if key in src and type(src[key]) is bool:
            out[key] = src[key]
    return out


def update_campaign_rule(config, key, enabled):
    if key not in CAMPAIGN_DEFAULTS:
        raise ValueError("Regla no reconocida")
    if type(enabled) is not bool:
        raise ValueError("La regla debe activarse o desactivarse")
    rules = config.setdefault("rules", {})
    rules[key] = enabled
    return campaign_rules(config)


def magic_capacity(level, bonus=0):
    if type(level) is not int or not 1 <= level <= 20:
        raise ValueError("Nivel fuera de rango")
    if type(bonus) is not int or not 0 <= bonus <= 10:
        raise ValueError("Bonificación inválida")
    return 2 + level + bonus


def slots_required(rarity, attunement=False):
    if rarity not in RARITY:
        raise ValueError("Rareza no reconocida")
    if type(attunement) is not bool:
        raise ValueError("Sintonización inválida")
    return RARITY[rarity][0] + int(attunement)


def magic_summary(items, level):
    if not isinstance(items, list):
        raise ValueError("Lista de objetos inválida")
    used = 0
    warnings = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            warnings.append(f"Objeto {i+1}: datos inválidos")
            continue
        if not item.get("awakened", True):
            continue
        rarity = item.get("rarity")
        if rarity not in RARITY:
            warnings.append(f"{item.get('name', i)}: rareza desconocida")
            continue
        cost, min_level = RARITY[rarity]
        if level < min_level:
            warnings.append(f"{item.get('name', i)}: requiere nivel {min_level}")
        attune = bool(item.get("attunement", False))
        used += cost + int(attune)
        if item.get("slots") not in (None, cost + int(attune)):
            warnings.append(f"{item.get('name', i)}: coste antiguo no coincide")
    maximum = magic_capacity(level)
    if used > maximum:
        warnings.append(f"Se excedió la capacidad por {used-maximum} espacios")
    return {"used": used, "available": maximum, "remaining": maximum-used, "warnings": warnings}


def add_magic_item(character, *, name, rarity, attunement=False, awakened=True, max_charges=None):
    if not isinstance(character, dict):
        raise ValueError("Ficha inválida")
    name = str(name or "").strip()
    if not 1 <= len(name) <= 100:
        raise ValueError("Nombre de objeto inválido")
    level = character.get("level")
    if type(level) is not int:
        raise ValueError("Nivel inválido")
    slots = slots_required(rarity, attunement)
    if awakened and level < RARITY[rarity][1]:
        raise ValueError(f"Requiere nivel {RARITY[rarity][1]}")
    if max_charges is not None and (type(max_charges) is not int or not 1 <= max_charges <= 100):
        raise ValueError("Cargas: entero entre 1 y 100")
    items = character.setdefault("magic_items", [])
    if awakened and magic_summary(items, level)["used"] + slots > magic_capacity(level):
        raise ValueError("No quedan espacios mágicos suficientes")
    obj = {"name": name, "rarity": rarity, "attunement": bool(attunement),
           "slots": slots, "awakened": bool(awakened),
           "max_charges": max_charges, "charges": max_charges}
    items.append(obj)
    return obj


def awaken_magic_item(character, index):
    items = character.get("magic_items", [])
    if type(index) is not int or not 0 <= index < len(items):
        raise IndexError("Objeto no encontrado")
    item = items[index]
    if item.get("awakened", True):
        return item
    rarity = item.get("rarity")
    level = character.get("level")
    cost = slots_required(rarity, bool(item.get("attunement")))
    if level < RARITY[rarity][1]:
        raise ValueError("El personaje no alcanza el nivel requerido")
    if magic_summary(items, level)["used"] + cost > magic_capacity(level):
        raise ValueError("No quedan espacios mágicos")
    item["awakened"] = True
    item["slots"] = cost
    return item


def set_magic_item_charges(character, index, delta):
    items = character.get("magic_items", [])
    if type(index) is not int or not 0 <= index < len(items):
        raise IndexError("Objeto no encontrado")
    item = items[index]
    maximum = item.get("max_charges")
    if type(maximum) is not int or not 1 <= maximum <= 100:
        raise ValueError("El objeto no tiene cargas configuradas")
    if type(delta) is not int or delta == 0:
        raise ValueError("Indica una variación de cargas")
    previous = item.get("charges")
    previous = maximum if previous is None else previous
    if type(previous) is not int or not 0 <= previous <= maximum:
        raise ValueError("Cargas guardadas inválidas")
    item["charges"] = max(0, min(maximum, previous + delta))
    return item["charges"]


def recharge_magic_items(character, *, long_rest_completed=False, ritual_confirmed=False):
    if not long_rest_completed or not ritual_confirmed:
        raise ValueError("Requiere descanso largo y ritual especial confirmados")
    count = 0
    for item in character.get("magic_items", []):
        maximum = item.get("max_charges")
        if type(maximum) is int and maximum > 0:
            item["charges"] = maximum
            count += 1
    return count


def special_weapon_properties(weapon):
    props = weapon.get("properties", []) if isinstance(weapon, dict) else []
    return sorted({term for p in props if isinstance(p, str) for term in WEAPON_SPECIAL
                   if re_contains_property(p, term)})


def re_contains_property(text, property_name):
    import re
    return bool(re.search(r"(?<![a-z])" + re.escape(property_name) + r"(?![a-z])", text.lower()))
