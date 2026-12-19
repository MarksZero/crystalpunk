"""Persistencia local de fichas, independiente de Flet."""
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

def normalize_character_filename(value: str, fallback: str = "personaje") -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"\.json$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[^a-z0-9áéíóúñü_-]+", "_", text, flags=re.IGNORECASE)
    text = re.sub(r"_+", "_", text).strip("._-")
    if not text:
        text = str(fallback or "personaje").strip().lower()
        text = re.sub(r"\.json$", "", text, flags=re.IGNORECASE)
        text = re.sub(r"[^a-z0-9áéíóúñü_-]+", "_", text, flags=re.IGNORECASE).strip("._-")
        text = text or "personaje"
    return f"{text}.json"

def read_character_json(path: Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError("La ficha debe ser un objeto JSON")
    return data

def write_character_json(path: Path, data: dict, *, keep_backups: int = 5) -> Path:
    if not isinstance(data, dict):
        raise TypeError("La ficha debe ser un diccionario")
    if keep_backups < 0:
        raise ValueError("keep_backups no puede ser negativo")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    if path.is_file() and keep_backups:
        backup_dir = path.parent / "_backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = backup_dir / f"{path.stem}.{stamp}.json"
        shutil.copy2(path, backup)
        previous = sorted(backup_dir.glob(f"{path.stem}.*.json"))
        for old in previous[:-keep_backups]:
            old.unlink()
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.stem}.", suffix=".tmp",
                                         delete=False) as stream:
            temp_name = stream.name
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if temp_name is not None and os.path.exists(temp_name):
            os.unlink(temp_name)
    return path
