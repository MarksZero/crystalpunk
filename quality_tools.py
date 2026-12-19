"""Utilidades locales de calidad: auditoría, glosario y ficha de consulta.

No introduce dependencias de Flet ni realiza accesos de red.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape

AUDIT_LIMIT = 40
AUDIT_EXCLUDED = frozenset(("_meta", "change_history", "last_validation_report"))
LANGUAGES = ("es", "en")
TERMS = {
    "ability_score": ("Puntuación de característica", "Ability score"),
    "armor_class": ("Clase de Armadura", "Armor Class"),
    "attack_roll": ("Tirada de ataque", "Attack roll"),
    "background": ("Trasfondo", "Background"),
    "cantrip": ("Truco", "Cantrip"),
    "death_save": ("Salvación contra muerte", "Death saving throw"),
    "edge_die": ("Dado de ventaja situacional", "Edge Die"),
    "feat": ("Dote", "Feat"),
    "gem_pieces": ("Piezas de gema", "Gem pieces"),
    "hit_dice": ("Dados de golpe", "Hit Dice"),
    "long_rest": ("Descanso largo", "Long Rest"),
    "magic_item_slots": ("Espacios de objetos mágicos", "Magic Item Slots"),
    "proficiency_bonus": ("Bonificación de competencia", "Proficiency Bonus"),
    "saving_throw": ("Tirada de salvación", "Saving Throw"),
    "short_rest": ("Descanso corto", "Short Rest"),
    "spell_slots": ("Espacios de conjuro", "Spell Slots"),
    "subclass": ("Subclase", "Subclass"),
}


def translate_term(key, language="es"):
    if language not in LANGUAGES:
        raise ValueError("Idioma no soportado")
    if key not in TERMS:
        raise KeyError(key)
    return TERMS[key][0 if language == "es" else 1]


def glossary_markdown(language="es"):
    if language not in LANGUAGES:
        raise ValueError("Idioma no soportado")
    other = "en" if language == "es" else "es"
    return "### Glosario Crystalpunk\n" + "\n".join(
        f"- **{translate_term(key, language)}** — {translate_term(key, other)}"
        for key in sorted(TERMS)
    )


def field_changes(previous, current):
    """Lista de campos de primer nivel; no almacena contenidos sensibles en el historial."""
    if not isinstance(current, dict):
        raise TypeError("La ficha debe ser un diccionario")
    if previous is None:
        return ["ficha_creada"]
    if not isinstance(previous, dict):
        raise TypeError("El historial anterior debe ser un diccionario")
    keys = set(previous) | set(current)
    return sorted(key for key in keys if key not in AUDIT_EXCLUDED
                  and previous.get(key) != current.get(key))


def record_change(character, previous=None, source="guardado"):
    """Anota únicamente qué cambió; si no cambió nada no agrega un evento."""
    if not isinstance(character, dict):
        raise TypeError("La ficha debe ser un diccionario")
    fields = field_changes(previous, character)
    if not fields:
        return None
    existing = character.get("change_history")
    history = existing if isinstance(existing, list) else []
    entry = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(source or "guardado")[:40],
        "fields": fields[:80],
    }
    character["change_history"] = [entry] + [
        h for h in history if isinstance(h, dict)
    ][:AUDIT_LIMIT - 1]
    return entry


def readonly_character_html(character, language="es"):
    """Ficha estática sin inputs ni scripts. Todo texto del jugador se escapa."""
    if not isinstance(character, dict):
        raise ValueError("La ficha debe ser un objeto")
    if language not in LANGUAGES:
        raise ValueError("Idioma no soportado")

    def safe(value):
        return escape(str(value if value is not None else ""), quote=True)

    def list_names(values, max_count=40):
        if not isinstance(values, list):
            return "—"
        parts = []
        for item in values[:max_count]:
            name = item.get("name", "") if isinstance(item, dict) else item
            if name:
                parts.append(safe(name))
        return ", ".join(parts) if parts else "—"

    title = character.get("name") or character.get("handle") or "Personaje"
    abilities = character.get("abilities") or {}
    if not isinstance(abilities, dict):
        abilities = {}
    keys = ("str", "dex", "con", "int", "wis", "cha")
    scores = "".join(
        f"<tr><th>{key.upper()}</th><td>{safe(abilities.get(key, '—'))}</td></tr>"
        for key in keys
    )
    rows = [
        ("Clase", character.get("char_class", "—")),
        ("Subclase", character.get("subclass", "—")),
        ("Nivel", character.get("level", "—")),
        ("Raza", character.get("race", "—")),
        ("Subraza", character.get("subrace", "—")),
        ("Trasfondo", character.get("background", "—")),
        ("PV", f"{character.get('current_hp', 0)} / {character.get('max_hp', 0)}"),
        ("PV temporales", character.get("temp_hp", 0)),
        ("CA", character.get("armor_class", 10)),
        ("Velocidad", character.get("speed", 30)),
    ]
    row_html = "".join(f"<tr><th>{safe(label)}</th><td>{safe(value)}</td></tr>"
                       for label, value in rows)
    table = character.get("tabletop") or {}
    if not isinstance(table, dict):
        table = {}
    conditions = table.get("conditions", [])
    if not isinstance(conditions, list):
        conditions = []
    condition_list = list_names(conditions)
    notes = safe(character.get("notes", ""))
    return f"""<!doctype html>
<html lang="{language}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Crystalpunk — {safe(title)} · consulta</title>
<style>
:root{{color-scheme:dark}}body{{font-family:system-ui,sans-serif;max-width:920px;margin:auto;padding:28px;background:#11151f;color:#e9eef7}}
h1{{color:#b8e6ff}}section{{border:1px solid #425268;border-radius:12px;padding:18px;margin:14px 0;background:#1c2634}}
table{{border-collapse:collapse;width:100%}}th,td{{padding:8px;text-align:left;border-bottom:1px solid #33465b}}
small{{color:#9eb0c5}}.notes{{white-space:pre-wrap;overflow-wrap:anywhere}}@media print{{:root{{color-scheme:light}}body{{background:white;color:black}}section{{background:white;color:black}}}}
</style></head><body>
<h1>Crystalpunk — {safe(title)}</h1><small>Vista de solo lectura. No contiene controles editables.</small>
<section><h2>Identidad y combate</h2><table>{row_html}</table></section>
<section><h2>Características</h2><table>{scores}</table></section>
<section><h2>Armas y equipo</h2><p><b>Armas:</b> {list_names(character.get("weapons", []))}</p>
<p><b>Equipo:</b> {list_names(character.get("equipment", []))}</p></section>
<section><h2>Conjuros y condiciones</h2><p><b>Conjuros:</b> {list_names(character.get("spells", []))}</p>
<p><b>Condiciones:</b> {condition_list}</p></section>
<section><h2>Notas</h2><p class="notes">{notes}</p></section></body></html>
"""
