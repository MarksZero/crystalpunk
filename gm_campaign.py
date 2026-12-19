"""Herramientas locales para el director de juego de Crystalpunk.

Gestiona grupos, vehículos, PNJ/monstruos, encuentros y misiones.
No incluye contenido del reglamento ni presume colaboración en tiempo real.
Los archivos se guardan con escritura atómica y copias anteriores.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from character_files import read_character_json, write_character_json

GM_SCHEMA_VERSION = 1
KINDS = ("vehicles", "creatures", "encounters", "missions", "events")
CREATURE_KINDS = ("npc", "monster", "living_nightmare")
STATUSES = {
    "encounters": ("planned", "active", "finished"),
    "missions": ("planned", "active", "completed", "failed"),
}
MAX_ITEMS_PER_KIND = 300
MAX_PARTICIPANTS = 100


def _timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(value, label, maximum=600, *, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{label}: debe ser texto")
    cleaned = value.strip()
    if len(cleaned) > maximum or (required and not cleaned):
        raise ValueError(f"{label}: longitud no permitida")
    return cleaned


def _number(value, label, maximum=100_000, *, minimum=0):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{label}: número entero fuera de rango")
    return value


def _id():
    return uuid4().hex


def default_gm():
    return {
        "schema_version": GM_SCHEMA_VERSION,
        "group": {"name": "", "notes": "", "members": []},
        "vehicles": [],
        "creatures": [],
        "encounters": [],
        "missions": [],
        "events": [],
    }


def normalize_gm(data):
    """Completa campos faltantes sin destruir extensiones compatibles."""
    if not isinstance(data, dict):
        raise ValueError("El archivo de dirección de juego debe ser un objeto")
    version = data.get("schema_version", 1)
    if type(version) is not int or not 1 <= version <= GM_SCHEMA_VERSION:
        raise ValueError("Versión de dirección de juego no compatible")
    result = deepcopy(data)
    defaults = default_gm()
    result.setdefault("schema_version", GM_SCHEMA_VERSION)
    group = result.setdefault("group", deepcopy(defaults["group"]))
    if not isinstance(group, dict):
        raise ValueError("Grupo: estructura inválida")
    for name, value in defaults["group"].items():
        group.setdefault(name, deepcopy(value))
    for kind in KINDS:
        result.setdefault(kind, [])
    validate_gm(result)
    return result


def validate_gm(data):
    if not isinstance(data, dict):
        raise ValueError("Datos inválidos")
    if type(data.get("schema_version")) is not int or data["schema_version"] != GM_SCHEMA_VERSION:
        raise ValueError("Versión inválida")
    group = data.get("group")
    if not isinstance(group, dict) or not isinstance(group.get("members"), list):
        raise ValueError("El grupo debe incluir una lista de integrantes")
    _text(group.get("name", ""), "Nombre de grupo", 100)
    _text(group.get("notes", ""), "Notas del grupo", 2000)
    if len(group["members"]) > MAX_ITEMS_PER_KIND:
        raise ValueError("Demasiados integrantes")
    seen = set()
    for member in group["members"]:
        if not isinstance(member, dict) or not isinstance(member.get("id"), str) or not member["id"]:
            raise ValueError("Integrante inválido")
        _text(member.get("name"), "Nombre de integrante", 100, required=True)
        if member["id"] in seen:
            raise ValueError("ID de integrante duplicado")
        seen.add(member["id"])

    ids_by_kind = {}
    for kind in KINDS:
        records = data.get(kind)
        if not isinstance(records, list) or len(records) > MAX_ITEMS_PER_KIND:
            raise ValueError(f"{kind}: lista inválida o excesiva")
        ids_by_kind[kind] = set()
        for record in records:
            if not isinstance(record, dict):
                raise ValueError(f"{kind}: entrada inválida")
            ident = record.get("id")
            if not isinstance(ident, str) or not ident or ident in ids_by_kind[kind]:
                raise ValueError(f"{kind}: ID inexistente o repetido")
            ids_by_kind[kind].add(ident)
            _text(record.get("name"), "Nombre", 100, required=True)
            _text(record.get("notes", ""), "Notas", 3000)
            if kind in ("vehicles", "creatures"):
                _number(record.get("ac"), "CA", 100)
                _number(record.get("max_hp"), "PV", 100000, minimum=1)
                _number(record.get("current_hp"), "PV actuales", 100000)
                if record["current_hp"] > record["max_hp"]:
                    raise ValueError("Los PV actuales superan el máximo")
            if kind == "vehicles":
                _number(record.get("speed", 0), "Velocidad", 10000)
                if not isinstance(record.get("upgrades"), list) or len(record["upgrades"]) > 50:
                    raise ValueError("Mejoras de vehículo inválidas")
                for upgrade in record["upgrades"]:
                    _text(upgrade, "Mejora de vehículo", 200, required=True)
            if kind == "creatures" and record.get("creature_kind") not in CREATURE_KINDS:
                raise ValueError("Tipo de criatura inválido")
            if kind in STATUSES and record.get("status") not in STATUSES[kind]:
                raise ValueError(f"{kind}: estado desconocido")
            if kind == "missions":
                _number(record.get("reward_gems", 0), "Recompensa", 1_000_000_000)
            if kind == "encounters":
                _number(record.get("round", 0), "Ronda", 1_000_000)
                participants = record.get("participants", [])
                if not isinstance(participants, list) or len(participants) > MAX_PARTICIPANTS:
                    raise ValueError("Participantes inválidos")
                pids = set()
                for participant in participants:
                    if not isinstance(participant, dict):
                        raise ValueError("Participante inválido")
                    pid = participant.get("id")
                    if not isinstance(pid, str) or not pid or pid in pids:
                        raise ValueError("ID de participante repetido")
                    pids.add(pid)
                    _text(participant.get("name"), "Participante", 100, required=True)
                    _number(participant.get("hp"), "PV de participante", 100000)
                    _number(participant.get("max_hp"), "PV máximos de participante", 100000, minimum=1)
                    if participant["hp"] > participant["max_hp"]:
                        raise ValueError("PV de participante mayores al máximo")
                    _number(participant.get("initiative", 0), "Iniciativa", 1000, minimum=-1000)
    for encounter in data["encounters"]:
        for p in encounter.get("participants", []):
            source_kind = p.get("source_kind", "creatures")
            if source_kind not in ("creatures", "vehicles") or p.get("creature_id") not in ids_by_kind[source_kind]:
                raise ValueError("Participante enlazado con una criatura inexistente")
    for event in data["events"]:
        mission_id = event.get("mission_id")
        if mission_id and mission_id not in ids_by_kind["missions"]:
            raise ValueError("Evento enlazado con una misión inexistente")
    return True


def load_gm(path):
    path = Path(path)
    if not path.exists():
        return default_gm()
    return normalize_gm(read_character_json(path))


def save_gm(path, data):
    normalized = normalize_gm(data)
    write_character_json(Path(path), normalized, keep_backups=5)
    return Path(path)


def set_group(data, name, notes=""):
    data = normalize_gm(data)
    data["group"]["name"] = _text(name, "Nombre del grupo", 100)
    data["group"]["notes"] = _text(notes, "Notas del grupo", 2000)
    return data


def add_member(data, name):
    data = normalize_gm(data)
    name = _text(name, "Integrante", 100, required=True)
    if len(data["group"]["members"]) >= MAX_ITEMS_PER_KIND:
        raise ValueError("Demasiados integrantes")
    if any(m["name"].casefold() == name.casefold() for m in data["group"]["members"]):
        raise ValueError("Ese integrante ya pertenece al grupo")
    data["group"]["members"].append({"id": _id(), "name": name})
    return data


def remove_member(data, member_id):
    data = normalize_gm(data)
    before = len(data["group"]["members"])
    data["group"]["members"] = [m for m in data["group"]["members"] if m["id"] != member_id]
    if len(data["group"]["members"]) == before:
        raise ValueError("Integrante no encontrado")
    return data


def create_entry(data, kind, name, notes="", *, ac=None, hp=None,
                 speed=0, creature_kind="npc", reward_gems=0, mission_id=None):
    data = normalize_gm(data)
    if kind not in KINDS:
        raise ValueError("Categoría desconocida")
    if len(data[kind]) >= MAX_ITEMS_PER_KIND:
        raise ValueError("Límite de registros alcanzado")
    name = _text(name, "Nombre", 100, required=True)
    notes = _text(notes, "Notas", 3000)
    entry = {"id": _id(), "name": name, "notes": notes,
             "created_at": _timestamp(), "updated_at": _timestamp()}
    if kind in ("vehicles", "creatures"):
        entry["ac"] = _number(ac, "CA", 100)
        entry["max_hp"] = _number(hp, "PV", minimum=1)
        entry["current_hp"] = hp
        if kind == "vehicles":
            entry.update(speed=_number(speed, "Velocidad", 10000), upgrades=[])
        else:
            if creature_kind not in CREATURE_KINDS:
                raise ValueError("Tipo de criatura inválido")
            entry["creature_kind"] = creature_kind
    elif kind == "encounters":
        entry.update(status="planned", round=0, participants=[])
    elif kind == "missions":
        entry.update(status="planned", reward_gems=_number(reward_gems, "Recompensa", 1_000_000_000))
    elif kind == "events":
        if mission_id and not any(x["id"] == mission_id for x in data["missions"]):
            raise ValueError("La misión relacionada no existe")
        entry["mission_id"] = mission_id or None
    data[kind].append(entry)
    return data, entry["id"]


def get_entry(data, kind, record_id):
    if kind not in KINDS:
        raise ValueError("Categoría desconocida")
    for entry in data.get(kind, []):
        if entry["id"] == record_id:
            return entry
    raise ValueError("Registro no encontrado")


def set_status(data, kind, record_id, status):
    data = normalize_gm(data)
    if kind not in STATUSES or status not in STATUSES[kind]:
        raise ValueError("Estado inválido")
    entry = get_entry(data, kind, record_id)
    entry["status"] = status
    entry["updated_at"] = _timestamp()
    return data


def delete_entry(data, kind, record_id):
    data = normalize_gm(data)
    get_entry(data, kind, record_id)
    if kind in ("creatures", "vehicles") and any(
        p.get("source_kind", "creatures") == kind and p.get("creature_id") == record_id
        for enc in data["encounters"] for p in enc.get("participants", [])
    ):
        raise ValueError("La criatura está en un encuentro; elimínala del encuentro primero")
    if kind == "missions" and any(
        ev.get("mission_id") == record_id for ev in data["events"]
    ):
        raise ValueError("La misión tiene eventos enlazados")
    data[kind] = [x for x in data[kind] if x["id"] != record_id]
    return data


def vehicle_upgrade(data, vehicle_id, name):
    data = normalize_gm(data)
    vehicle = get_entry(data, "vehicles", vehicle_id)
    upgrade = _text(name, "Mejora de vehículo", 200, required=True)
    if len(vehicle["upgrades"]) >= 50:
        raise ValueError("Demasiadas mejoras")
    vehicle["upgrades"].append(upgrade)
    vehicle["updated_at"] = _timestamp()
    return data


def adjust_hp(data, kind, record_id, delta):
    """Ajusta PV de un vehículo o criatura de catálogo (no la copia del encuentro)."""
    data = normalize_gm(data)
    if kind not in ("vehicles", "creatures"):
        raise ValueError("Solo se ajustan PV de vehículos o criaturas")
    if type(delta) is not int or abs(delta) > 100000:
        raise ValueError("Variación de PV inválida")
    entry = get_entry(data, kind, record_id)
    entry["current_hp"] = min(entry["max_hp"], max(0, entry["current_hp"] + delta))
    entry["updated_at"] = _timestamp()
    return data


def add_participant(data, encounter_id, creature_id, initiative=0, source_kind="creatures"):
    """Cada participante tiene PV propios; el monstruo plantilla permanece intacto."""
    data = normalize_gm(data)
    encounter = get_entry(data, "encounters", encounter_id)
    if source_kind not in ("creatures", "vehicles"):
        raise ValueError("Tipo de participante inválido")
    creature = get_entry(data, source_kind, creature_id)
    if len(encounter["participants"]) >= MAX_PARTICIPANTS:
        raise ValueError("Demasiados participantes")
    initiative = _number(initiative, "Iniciativa", 1000, minimum=-1000)
    encounter["participants"].append({
        "id": _id(), "creature_id": creature_id, "source_kind": source_kind,
        "name": creature["name"], "initiative": initiative,
        "max_hp": creature["max_hp"], "hp": creature["max_hp"],
    })
    encounter["participants"].sort(key=lambda p: p["initiative"], reverse=True)
    encounter["updated_at"] = _timestamp()
    return data


def remove_participant(data, encounter_id, participant_id):
    data = normalize_gm(data)
    encounter = get_entry(data, "encounters", encounter_id)
    before = len(encounter["participants"])
    encounter["participants"] = [
        p for p in encounter["participants"] if p["id"] != participant_id
    ]
    if len(encounter["participants"]) == before:
        raise ValueError("Participante no encontrado")
    return data


def change_participant_hp(data, encounter_id, participant_id, delta):
    data = normalize_gm(data)
    encounter = get_entry(data, "encounters", encounter_id)
    if type(delta) is not int or abs(delta) > 100000:
        raise ValueError("Variación de PV inválida")
    for p in encounter["participants"]:
        if p["id"] == participant_id:
            p["hp"] = min(p["max_hp"], max(0, p["hp"] + delta))
            encounter["updated_at"] = _timestamp()
            return data
    raise ValueError("Participante no encontrado")


def advance_encounter(data, encounter_id):
    data = normalize_gm(data)
    encounter = get_entry(data, "encounters", encounter_id)
    if encounter["status"] == "finished":
        raise ValueError("No se puede avanzar un encuentro finalizado")
    if encounter["round"] >= 1_000_000:
        raise ValueError("Límite de rondas alcanzado")
    encounter["status"] = "active"
    encounter["round"] += 1
    encounter["updated_at"] = _timestamp()
    return data


def mission_event(data, mission_id, name, notes=""):
    """Añade un acontecimiento a una misión; la recompensa no se abona automáticamente."""
    data = normalize_gm(data)
    get_entry(data, "missions", mission_id)
    updated, event_id = create_entry(
        data, "events", name, notes, mission_id=mission_id
    )
    return updated, event_id


def gm_from_config(config):
    """Lee la sección GM sin alterar reglas ni otros datos de campaña."""
    if not isinstance(config, dict):
        raise ValueError("Configuración de campaña inválida")
    if "gm" in config:
        return normalize_gm(config["gm"])
    data = default_gm()
    group = config.get("group")
    if isinstance(group, dict):
        for key in ("name", "notes"):
            if isinstance(group.get(key), str):
                data["group"][key] = group[key]
    validate_gm(data)
    return data


def update_gm_config(path, operation, *args, **kwargs):
    """Lee la configuración vigente y guarda únicamente cambios válidos."""
    path = Path(path)
    config = read_character_json(path)
    result = operation(gm_from_config(config), *args, **kwargs)
    data = normalize_gm(result[0] if isinstance(result, tuple) else result)
    config["gm"] = data
    group = config.get("group")
    if not isinstance(group, dict):
        group = {}
    config["group"] = {**group, "name": data["group"]["name"], "notes": data["group"]["notes"]}
    write_character_json(path, config, keep_backups=5)
    return data


def edit_entry(data, kind, record_id, name, notes, *, ac=None, hp=None,
               speed=0, creature_kind="npc", reward_gems=0, mission_id=None):
    data = normalize_gm(data)
    entry = get_entry(data, kind, record_id)
    entry["name"] = _text(name, "Nombre", 100, required=True)
    entry["notes"] = _text(notes, "Notas", 3000)
    if kind in ("vehicles", "creatures"):
        entry["ac"] = _number(ac, "CA", 100)
        entry["max_hp"] = _number(hp, "PV", minimum=1)
        entry["current_hp"] = min(entry["current_hp"], entry["max_hp"])
        if kind == "vehicles":
            entry["speed"] = _number(speed, "Velocidad", 10000)
        else:
            entry["creature_kind"] = creature_kind
    elif kind == "missions":
        entry["reward_gems"] = _number(reward_gems, "Recompensa", 1_000_000_000)
    elif kind == "events":
        entry["mission_id"] = mission_id or None
    entry["updated_at"] = _timestamp()
    validate_gm(data)
    return data
