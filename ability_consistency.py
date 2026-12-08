"""Operaciones seguras con los bonificadores RACIALES FIJOS de Crystalpunk.

Los campos históricos de v42/v44 son atributos finales; nunca se asume que
incluyen bonos de raza sin una marca de aplicación. No modifica el estado.
"""
from __future__ import annotations

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")


def empty_bonuses():
    return dict.fromkeys(ABILITIES, 0)


def fixed_bonuses(entity):
    result = empty_bonuses()
    if isinstance(entity, dict):
        asi = entity.get("asi") or {}
        if isinstance(asi, dict):
            for key in ABILITIES:
                amount = asi.get(key)
                if type(amount) is int:
                    result[key] = amount
    return result


def selected_bonuses(races, race_name, subrace_name=None):
    """Devuelve None cuando la raza/variante marcada no existe en el catálogo."""
    race = next((r for r in races if r.get("name") == race_name), None)
    if race is None:
        return None
    subrace = None
    if subrace_name and str(subrace_name) not in ("None", "null"):
        subrace = next((s for s in race.get("subraces", []) if s.get("name") == subrace_name), None)
        if subrace is None:
            return None
    base = fixed_bonuses(race)
    extra = fixed_bonuses(subrace)
    return {key: base[key] + extra[key] for key in ABILITIES}


def bonuses_for_applied_key(races, applied_key, snapshot=None):
    """Primero usa el bono guardado; las fichas anteriores se infieren del catálogo."""
    if not applied_key:
        return empty_bonuses()
    if (isinstance(snapshot, dict) and snapshot.get("key") == applied_key
            and isinstance(snapshot.get("bonuses"), dict)):
        bonuses = snapshot["bonuses"]
        if all(type(bonuses.get(k)) is int for k in ABILITIES):
            return {k: bonuses[k] for k in ABILITIES}
    if not isinstance(applied_key, str) or not applied_key.endswith("|ASI"):
        return None
    name_and_subrace = applied_key[:-4].split("|", 1)
    if len(name_and_subrace) != 2:
        return None
    race, subrace = name_and_subrace
    return selected_bonuses(races, race, subrace)


def replace_fixed_bonuses(scores, previous, current):
    """Sustituye un bono por otro sin tocar ajustes manuales no rastreados."""
    if previous is None or current is None:
        raise ValueError("La raza anterior o actual no se reconoce; no se modificaron los atributos.")
    result = {}
    for key in ABILITIES:
        score = scores.get(key)
        if type(score) is not int:
            raise ValueError(f"Puntaje inválido para {key}.")
        result[key] = score - previous[key] + current[key]
        if not 1 <= result[key] <= 30:
            raise ValueError(f"Puntaje resultante fuera de rango para {key}: {result[key]}.")
    return result
