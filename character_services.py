"""Operaciones de datos para Crystalpunk; independientes de Flet y de la nube."""
from __future__ import annotations

import copy
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from character_files import normalize_character_filename, read_character_json, write_character_json

SCHEMA_VERSION = 1
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_ZIP_BYTES = 64 * 1024 * 1024


def _scores(value):
    if not isinstance(value, dict):
        return None
    if set(value) != set(ABILITIES) or any(type(value[k]) is not int for k in ABILITIES):
        return None
    return {k: value[k] for k in ABILITIES}


def ability_breakdown(data):
    """Desglosa sin modificar los valores finales (también en fichas heredadas)."""
    final = _scores(data.get("abilities"))
    if final is None:
        raise ValueError("La ficha no tiene seis atributos numéricos válidos")
    snapshot = data.get("race_asi_snapshot") or {}
    race = (
        _scores(snapshot.get("bonuses")) if
        isinstance(snapshot, dict) and snapshot.get("key") == data.get("race_asi_applied")
        else None
    ) or dict.fromkeys(ABILITIES, 0)
    level = dict.fromkeys(ABILITIES, 0)
    for choice in data.get("manual_asi_choices") or []:
        if isinstance(choice, dict) and choice.get("ability") in level:
            n = choice.get("amount")
            if type(n) is int:
                level[choice["ability"]] += n
    old = data.get("ability_components") or {}
    registered = _scores(old.get("base")) if isinstance(old, dict) else None
    explicit = _scores(data.get("abilities_base"))
    base = explicit or registered or {k: final[k] - race[k] - level[k] for k in ABILITIES}
    source = "asignacion_registrada" if explicit or registered else "base_inferida_no_verificada"
    items = _scores(old.get("items")) if isinstance(old, dict) else None
    items = items or dict.fromkeys(ABILITIES, 0)
    manual = {k: final[k] - base[k] - race[k] - level[k] - items[k] for k in ABILITIES}
    return {
        "base": base, "race": race, "level": level, "items": items,
        "manual": manual, "source": source,
    }


def migrate_character(raw):
    """Actualiza una ficha vieja en memoria; nunca reescribe el archivo al cargar."""
    if not isinstance(raw, dict):
        raise ValueError("La ficha debe ser un objeto JSON")
    data = copy.deepcopy(raw)
    meta = data.get("_meta")
    if not isinstance(meta, dict):
        meta = {}
    version = meta.get("schema_version", 0)
    if type(version) is not int or version < 0:
        raise ValueError("Versión de esquema inválida")
    if version > SCHEMA_VERSION:
        raise ValueError(f"Esta ficha usa un esquema futuro ({version})")
    data["ability_components"] = ability_breakdown(data)
    if version < SCHEMA_VERSION:
        meta.setdefault("previous_schema", meta.get("schema", "legacy"))
    meta["schema_version"] = SCHEMA_VERSION
    data["_meta"] = meta
    return data


def local_campaign_config(name):
    return {
        "schema_version": 1,
        "name": name,
        "players": [],
        "group": {"name": "", "notes": ""},
        "rules": {
            "crystalpunk_rests": True,
            "crystalpunk_magic_item_slots": True,
            "edge_die": False,
            "resurrection_optional": False,
            "blaze_of_glory": False,
        },
    }


def ensure_campaign(campaigns_root, name):
    """Crea solo al faltar; conserva toda configuración editada previamente."""
    safe = normalize_character_filename(name).removesuffix(".json")
    folder = Path(campaigns_root) / safe
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "config.json"
    if not path.exists():
        write_character_json(path, local_campaign_config(safe), keep_backups=0)
    return path


def unique_name(folder, name):
    stem = normalize_character_filename(name).removesuffix(".json")
    candidate = Path(folder) / f"{stem}.json"
    index = 2
    while candidate.exists():
        candidate = Path(folder) / f"{stem}-{index}.json"
        index += 1
    return candidate


def duplicate_character(path):
    path = Path(path)
    data = migrate_character(read_character_json(path))
    clone = copy.deepcopy(data)
    clone["name"] = (str(clone.get("name") or path.stem) + " (copia)").strip()
    clone.pop("_meta", None)
    clone = migrate_character(clone)
    destination = unique_name(path.parent, f"{path.stem}-copia")
    write_character_json(destination, clone, keep_backups=0)
    return destination


def send_character_to_trash(path):
    """Elimina reversiblemente: mueve la ficha a _papelera, sin borrar copias."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    trash = path.parent / "_papelera"
    trash.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = trash / f"{path.stem}.{stamp}.json"
    path.replace(target)
    return target


def restore_latest_character_backup(path):
    path = Path(path)
    folder = path.parent / "_backups"
    matches = sorted(folder.glob(f"{path.stem}.*.json"))
    if not matches:
        raise FileNotFoundError("No existen copias anteriores para este personaje")
    data = migrate_character(read_character_json(matches[-1]))
    write_character_json(path, data, keep_backups=5)
    return path


def export_character_json(source, export_dir):
    data = migrate_character(read_character_json(source))
    output = unique_name(export_dir, Path(source).name)
    write_character_json(output, data, keep_backups=0)
    return output


def import_character_json(source, destination_dir):
    source = Path(source).expanduser()
    if source.suffix.lower() != ".json" or not source.is_file():
        raise ValueError("Selecciona un archivo .json existente")
    if source.stat().st_size > MAX_JSON_BYTES:
        raise ValueError("El archivo JSON supera el límite de 8 MB")
    data = migrate_character(read_character_json(source))
    destination = unique_name(destination_dir, source.name)
    write_character_json(destination, data, keep_backups=0)
    return destination


def create_campaign_zip(characters_dir, config_path, output_path):
    """Copia portable que excluye _papelera, _backups, .env y exportaciones."""
    characters_dir = Path(characters_dir)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    included = sorted(characters_dir.glob("*.json"))
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps({"format": "crystalpunk-campaign", "version": 1}))
        if Path(config_path).is_file():
            archive.write(config_path, "config.json")
        for path in included:
            if path.stat().st_size > MAX_JSON_BYTES:
                raise ValueError(f"Ficha demasiado grande: {path.name}")
            archive.write(path, f"characters/{path.name}")
    if output_path.stat().st_size > MAX_ZIP_BYTES:
        output_path.unlink()
        raise ValueError("El ZIP supera 64 MB")
    return output_path


def restore_campaign_zip(source, characters_root, campaigns_root, preferred_name):
    """Restauración a campaña NUEVA: nunca sobreescribe una campaña anterior."""
    source = Path(source).expanduser()
    if not source.is_file() or source.suffix.lower() != ".zip" or source.stat().st_size > MAX_ZIP_BYTES:
        raise ValueError("ZIP inexistente o demasiado grande")
    base = normalize_character_filename(preferred_name).removesuffix(".json")
    name = base
    index = 2
    while (Path(characters_root) / name).exists() or (Path(campaigns_root) / name).exists():
        name = f"{base}-{index}"
        index += 1
    with zipfile.ZipFile(source) as archive:
        infos = archive.infolist()
        allowed = {"manifest.json", "config.json"}
        if len(infos) > 102 or sum(info.file_size for info in infos) > MAX_ZIP_BYTES:
            raise ValueError("ZIP demasiado grande")
        for info in infos:
            value = info.filename
            if (value not in allowed and not re.fullmatch(r"characters/[a-zA-Z0-9áéíóúñü_-]+\.json", value)):
                raise ValueError("El ZIP contiene rutas no permitidas")
            if info.file_size > MAX_JSON_BYTES:
                raise ValueError("Archivo del ZIP demasiado grande")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest != {"format": "crystalpunk-campaign", "version": 1}:
            raise ValueError("El ZIP no corresponde a un respaldo Crystalpunk válido")
        payloads = {}
        for info in infos:
            if info.filename.startswith("characters/"):
                data = json.loads(archive.read(info.filename))
                payloads[info.filename.split("/")[-1]] = migrate_character(data)
        config = json.loads(archive.read("config.json")) if "config.json" in archive.namelist() else local_campaign_config(name)
        if not isinstance(config, dict):
            raise ValueError("Configuración de campaña inválida")
        if "gm" in config:
            from gm_campaign import gm_from_config
            gm_from_config(config)
    folder = Path(characters_root) / name
    config_dir = Path(campaigns_root) / name
    try:
        folder.mkdir(parents=True, exist_ok=False)
        config_dir.mkdir(parents=True, exist_ok=False)
        config["name"] = name
        write_character_json(config_dir / "config.json", config, keep_backups=0)
        for filename, data in payloads.items():
            write_character_json(folder / filename, data, keep_backups=0)
    except Exception:
        if folder.exists():
            shutil.rmtree(folder)
        if config_dir.exists():
            shutil.rmtree(config_dir)
        raise
    return name
