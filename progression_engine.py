"""Progresión controlada de personajes Crystalpunk con cambios reversibles por registro.

La progresión de las clases sin rasgos estructurados queda como una decisión pendiente,
no se inventa contenido de reglas ni se alteran fichas al generar una vista previa.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime, timezone

BASE_ASI_LEVELS = frozenset((4, 8, 12, 16, 19))
EXTRA_ASI_LEVELS = {"Fighter": frozenset((6, 14)), "Rogue": frozenset((10,))}
ABILITY_KEYS = ("str", "dex", "con", "int", "wis", "cha")


def _level(value):
    if type(value) is not int or not 1 <= value <= 20:
        raise ValueError("El nivel debe estar entre 1 y 20")
    return value


def hit_die_sides(class_data):
    if not isinstance(class_data, dict):
        raise ValueError("Selecciona una clase válida")
    hit_die = str(class_data.get("hit_die", "")).strip().lower()
    match = re.fullmatch(r"d(6|8|10|12)", hit_die)
    if not match:
        raise ValueError("La clase no tiene un dado de golpe reconocido")
    return int(match.group(1))


def constitution_modifier(character):
    scores = character.get("abilities")
    if not isinstance(scores, dict):
        raise ValueError("La ficha no tiene atributos")
    con = scores.get("con")
    if type(con) is not int or not 1 <= con <= 30:
        raise ValueError("Constitución inválida")
    return (con - 10) // 2


def feature_names_at_level(class_data, level):
    names = []
    for feature in class_data.get("features") or []:
        if not isinstance(feature, dict):
            continue
        try:
            feature_level = int(feature.get("level"))
        except (ValueError, TypeError):
            continue
        if feature_level == level:
            names.append(str(feature.get("name") or "Rasgo de clase"))
    return names


def milestone_choices(class_data, level):
    """No aplica automáticamente ASI, dotes, hechizos ni rasgos no documentados."""
    class_name = str(class_data.get("name", ""))
    choices = []
    if level in BASE_ASI_LEVELS or level in EXTRA_ASI_LEVELS.get(class_name, ()):
        choices.append("Elegir aumento de características o dote según reglas habilitadas")
    if not class_data.get("features"):
        choices.append("Consultar progresión oficial de rasgos de clase para este nivel")
    else:
        features = feature_names_at_level(class_data, level)
        if features:
            choices.append("Revisar rasgos: " + "; ".join(features))
    choices.append("Comprobar subclase, competencias, hechizos y recursos del nivel")
    return choices


def preview_level_up(character, class_data, method="average", hp_value=None):
    """Calcula un único nivel sin mutar los datos. hp_value es el dado natural o incremento manual."""
    if not isinstance(character, dict):
        raise ValueError("La ficha debe ser un objeto")
    current_level = _level(character.get("level"))
    if current_level >= 20:
        raise ValueError("El personaje ya está en nivel 20")
    if not isinstance(class_data, dict) or class_data.get("name") != character.get("char_class"):
        raise ValueError("Clase seleccionada distinta a la clase de la ficha")
    die = hit_die_sides(class_data)
    modifier = constitution_modifier(character)
    if method == "average":
        raw_gain = die // 2 + 1
    elif method == "dice":
        if type(hp_value) is not int or not 1 <= hp_value <= die:
            raise ValueError(f"La tirada de PV debe ser un valor entre 1 y {die}")
        raw_gain = hp_value
    elif method == "manual":
        if type(hp_value) is not int or not 1 <= hp_value <= 100:
            raise ValueError("El incremento manual de PV debe ser entre 1 y 100")
        raw_gain = hp_value
        modifier = 0  # El valor manual corresponde al incremento FINAL, no al dado.
    else:
        raise ValueError("Método de PV desconocido")
    gain = max(1, raw_gain + modifier)
    old_max = character.get("max_hp")
    old_current = character.get("current_hp")
    if type(old_max) is not int or old_max < 0:
        raise ValueError("PV máximos inválidos")
    if type(old_current) is not int or old_current < 0:
        raise ValueError("PV actuales inválidos")
    new_level = current_level + 1
    return {
        "from_level": current_level,
        "to_level": new_level,
        "class": class_data["name"],
        "hit_die": die,
        "hp_method": method,
        "hp_roll_or_base": raw_gain,
        "constitution_modifier": modifier,
        "hp_gain": gain,
        "max_hp_before": old_max,
        "max_hp_after": old_max + gain,
        "current_hp_after": old_current + gain,
        "proficiency_before": 2 + (current_level - 1) // 4,
        "proficiency_after": 2 + (new_level - 1) // 4,
        "features": feature_names_at_level(class_data, new_level),
        "pending": milestone_choices(class_data, new_level),
    }


def apply_level_up(character, class_data, method="average", hp_value=None):
    """Se debe invocar solo después de la confirmación del usuario."""
    preview = preview_level_up(character, class_data, method, hp_value)
    character["level"] = preview["to_level"]
    character["max_hp"] = preview["max_hp_after"]
    character["current_hp"] = preview["current_hp_after"]
    progression = character.setdefault("progression_log", [])
    if not isinstance(progression, list):
        progression = []
        character["progression_log"] = progression
    progression.append({
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "from": preview["from_level"],
        "to": preview["to_level"],
        "class": preview["class"],
        "hp_method": preview["hp_method"],
        "hp_gain": preview["hp_gain"],
        "choices_pending": list(preview["pending"]),
    })
    return preview


def choose_progression_note(character, description, level=None):
    """Registra una elección explícita sin simular beneficios que no estén estructurados."""
    description = str(description or "").strip()
    if not 2 <= len(description) <= 500:
        raise ValueError("Escribe una elección de 2 a 500 caracteres")
    target_level = _level(level if level is not None else character.get("level"))
    decisions = character.setdefault("progression_decisions", [])
    if not isinstance(decisions, list):
        decisions = []
        character["progression_decisions"] = decisions
    record = {"level": target_level, "description": description}
    decisions.append(record)
    return record


def starting_hit_points(character, class_data):
    die = hit_die_sides(class_data)
    return max(1, die + constitution_modifier(character))


def initialize_hit_points(character, class_data):
    """Solo inicializa PV de nivel 1 que no se hayan configurado."""
    if character.get("level") != 1:
        raise ValueError("Los PV iniciales solo se calculan para nivel 1")
    if int(character.get("max_hp") or 0) > 0:
        raise ValueError("La ficha ya contiene PV; no se sobrescriben")
    points = starting_hit_points(character, class_data)
    character["max_hp"] = points
    character["current_hp"] = points
    return points
