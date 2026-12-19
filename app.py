import json
import base64
import re
import os
import random
import html as html_lib
from datetime import datetime
from pathlib import Path
try:
    import pymysql
except Exception:
    pymysql = None

import flet as ft
from ability_generation import (STANDARD_ARRAY, roll_six_scores, is_valid_rolls,
                                assigned_base_scores, final_scores)
from skill_guidance import (choice_groups, fixed_background_skills, group_selections,
                            remaining_choices, toggle_choice, is_selected_elsewhere)
from ability_consistency import (selected_bonuses, bonuses_for_applied_key,
                                 replace_fixed_bonuses, empty_bonuses)
from character_files import normalize_character_filename, read_character_json, write_character_json
from quality_tools import record_change, readonly_character_html, glossary_markdown
from crystalpunk_rules import (
    CAMPAIGN_DEFAULTS, campaign_rules, update_campaign_rule, magic_summary,
    add_magic_item as rules_add_magic_item, awaken_magic_item,
    set_magic_item_charges, recharge_magic_items, special_weapon_properties,
)
from progression_engine import (
    preview_level_up, apply_level_up, initialize_hit_points,
    choose_progression_note, hit_die_sides,
)
from game_table import (
    CONDITIONS, table_state, record_roll, roll_dice, apply_damage,
    heal as tabletop_heal, death_save, toggle_condition,
    spend_hit_die, take_rest, change_gems,
)
from gm_ui import build_gm_tab
from character_services import (
    migrate_character, ensure_campaign, duplicate_character, send_character_to_trash,
    restore_latest_character_backup, export_character_json, import_character_json,
    create_campaign_zip, restore_campaign_zip, unique_name,
)

APP_DIR = Path(__file__).parent
DATA_DIR = APP_DIR / "data"
CHAR_DIR = APP_DIR / "characters"
EXPORT_DIR = APP_DIR / "exports"
CAMPAIGNS_DIR = APP_DIR / "campaigns"
ASSETS_DIR = APP_DIR / "assets"
ASSETS_DOWNLOAD_DIR = ASSETS_DIR / "downloads"
BACKGROUND_POOL_DIR = ASSETS_DIR / "backgrounds"
CHAR_DIR.mkdir(exist_ok=True)
EXPORT_DIR.mkdir(exist_ok=True)
ASSETS_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
BACKGROUND_POOL_DIR.mkdir(parents=True, exist_ok=True)


def background_pool_files():
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    if not BACKGROUND_POOL_DIR.exists():
        return []
    return sorted([p for p in BACKGROUND_POOL_DIR.iterdir() if p.suffix.lower() in exts and p.is_file()])


def pick_background_file():
    files = background_pool_files()
    return random.choice(files) if files else None


def background_asset_src(path: Path):
    if not path:
        return None
    return f"/backgrounds/{path.name}"


def background_data_uri(path: Path):
    if not path or not path.exists():
        return ""
    suffix = path.suffix.lower()
    if suffix in [".jpg", ".jpeg"]:
        mime = "image/jpeg"
    elif suffix == ".webp":
        mime = "image/webp"
    else:
        mime = "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")

ABILITIES = {
    "str": "Fuerza",
    "dex": "Destreza",
    "con": "Constitución",
    "int": "Inteligencia",
    "wis": "Sabiduría",
    "cha": "Carisma",
}

SKILLS = [
    ("Acrobacias", "dex"),
    ("Arcanos", "int"),
    ("Atletismo", "str"),
    ("Engaño", "cha"),
    ("Historia", "int"),
    ("Interpretación", "cha"),
    ("Intimidación", "cha"),
    ("Investigación", "int"),
    ("Medicina", "wis"),
    ("Naturaleza", "int"),
    ("Percepción", "wis"),
    ("Perspicacia", "wis"),
    ("Persuasión", "cha"),
    ("Religión", "int"),
    ("Sigilo", "dex"),
    ("Juego de manos", "dex"),
    ("Supervivencia / Navegación", "wis"),
    ("Trato con animales / Callejeo", "wis"),
]

SAVE_FILE = CHAR_DIR / "personaje_actual.json"


# ----------------------------
# Storage backend: files / MySQL
# ----------------------------
def load_simple_env(path: Path):
    """Carga un .env simple sin depender de python-dotenv."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_simple_env(APP_DIR / ".env")


def storage_backend() -> str:
    # La distribución local no contacta MySQL/RDS. Este interruptor protege
    # también si se conserva por accidente un archivo .env antiguo de AWS.
    if os.getenv("CRYSTALPUNK_LOCAL_ONLY", "1").strip().lower() not in {"0", "false", "no"}:
        return "files"
    return os.getenv("CRYSTALPUNK_STORAGE", "files").strip().lower()


def db_enabled() -> bool:
    return storage_backend() in {"mysql", "rds", "db", "database"}


def db_configured() -> bool:
    return all([
        os.getenv("DB_HOST"),
        os.getenv("DB_USER"),
        os.getenv("DB_PASSWORD") is not None,
        os.getenv("DB_NAME"),
    ])


def db_ssl_config():
    """Devuelve configuración SSL opcional para PyMySQL usando DB_SSL_CA."""
    ca = os.getenv("DB_SSL_CA", "").strip()
    if not ca:
        return None
    ca_path = Path(ca)
    if not ca_path.is_absolute():
        ca_path = APP_DIR / ca_path
    return {"ca": str(ca_path)}


def db_connection():
    if pymysql is None:
        raise RuntimeError("PyMySQL no está instalado. Ejecuta: pip install PyMySQL")
    if not db_configured():
        raise RuntimeError("Faltan variables DB_HOST, DB_USER, DB_PASSWORD o DB_NAME en .env")

    kwargs = dict(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        charset="utf8mb4",
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=6,
    )

    ssl_cfg = db_ssl_config()
    if ssl_cfg:
        kwargs["ssl"] = ssl_cfg

    return pymysql.connect(**kwargs)


def db_ensure_schema():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS characters (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    campaign VARCHAR(100) NOT NULL,
                    filename VARCHAR(255) NOT NULL,
                    character_name VARCHAR(150) NOT NULL,
                    character_handle VARCHAR(150) NULL,
                    character_class VARCHAR(100) NULL,
                    level INT NULL,
                    character_data LONGTEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    UNIQUE KEY uniq_campaign_filename (campaign, filename)
                ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
                """
            )


def db_list_characters(campaign: str):
    db_ensure_schema()
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT filename, character_name, character_handle, character_class, level, updated_at
                FROM characters
                WHERE campaign = %s
                ORDER BY updated_at DESC
                """,
                (campaign,),
            )
            return cur.fetchall()


def db_save_character(campaign: str, filename: str, data: dict):
    db_ensure_schema()
    payload = json.dumps(data, ensure_ascii=False)
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO characters
                    (campaign, filename, character_name, character_handle, character_class, level, character_data)
                VALUES
                    (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    character_name = VALUES(character_name),
                    character_handle = VALUES(character_handle),
                    character_class = VALUES(character_class),
                    level = VALUES(level),
                    character_data = VALUES(character_data),
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    campaign,
                    filename,
                    data.get("name") or data.get("handle") or "Personaje sin nombre",
                    data.get("handle") or "",
                    data.get("char_class") or "",
                    int(data.get("level") or 1),
                    payload,
                ),
            )


def db_load_character(campaign: str, filename: str):
    db_ensure_schema()
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT character_data
                FROM characters
                WHERE campaign = %s AND filename = %s
                LIMIT 1
                """,
                (campaign, filename),
            )
            row = cur.fetchone()
    if not row:
        return None
    return json.loads(row["character_data"])




def load_json(name: str):
    with open(DATA_DIR / name, "r", encoding="utf-8") as f:
        return json.load(f)


def ability_modifier(score: int) -> int:
    return (score - 10) // 2


def fmt_mod(value: int) -> str:
    return f"+{value}" if value >= 0 else str(value)


def proficiency_bonus(level: int) -> int:
    return 2 + ((max(1, min(level, 20)) - 1) // 4)


def default_character():
    return {
        "name": "",
        "handle": "",
        "level": 1,
        "race": "",
        "subrace": "",
        "char_class": "",
        "subclass": "",
        "background": "",
        "background_applied": "",
        "armor_class": 10,
        "armor_equipped": "",
        "shield_equipped": "",
        "initiative_bonus": 0,
        "speed": 30,
        "max_hp": 0,
        "current_hp": 0,
        "temp_hp": 0,
        "abilities": {"str": 10, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10},
        "ability_generation": {"method": "manual", "rolls": [], "assignment": {}},
        "race_asi_snapshot": {},
        "guided_skill_choices": {},
        "guided_skill_auto_checked": [],
        "proficient_saves": [],
        "proficient_skills": [],
        "languages": [],
        "tools": [],
        "manual_asi_choices": [],
        "manual_language_choices": [],
        "manual_tool_choices": [],
        "class_resources": {},
        "class_resource_profile": "",
        "evolutionist": {
            "augmentations": [],
            "developed_upgrades": [],
            "active_upgrades": [],
            "ignition_active": False,
            "ignited_augmentation": "",
            "hp_spent_ignition": 0,
            "undying_dc": 10,
            "applied_profile": ""
        },
        "soulshaper": {
            "aspect": "",
            "second_aspect": "",
            "surge_current": 0,
            "surge_active": False,
            "surge_damage_type": "force",
            "spectral_sight_current": 0,
            "meditation_used": False,
            "path": "Reaper",
            "path_uses_current": 0,
            "soul_fragments": 0,
            "manifestation_active": False,
            "soulblades_active": 0,
            "overdrive_active": False,
            "discipline_spells_applied": False,
            "applied_profile": ""
        },
        "weapons": [],
        "equipment": [],
        "spells": [],
        "spell_slots": {},
        "spell_slot_profile": "",
        "spellcasting_profile": {},
        "creation_step": 0,
        "creation_checklist": {},
        "last_validation_report": [],
        "magic_items": [],
        "revivals": 0,
        "severed_soul_penalty": 0,
        "builder_choices_pending": [],
        "notes": "",
        "tabletop": {},
        "progression_log": [],
        "progression_decisions": [],
    }


def main(page: ft.Page):
    page.title = "Crystalpunk Character Sheet - MVP"
    page.theme_mode = ft.ThemeMode.DARK
    page.window_width = 1250
    page.window_height = 860
    page.padding = 18
    page.bgcolor = "#080A12"

    races = load_json("races.json")
    classes = load_json("classes.json")
    backgrounds = load_json("backgrounds.json")
    spells_db = load_json("spells.json")
    try:
        spell_rules_db = load_json("spell_rules.json")
    except FileNotFoundError:
        spell_rules_db = {}
    try:
        rules_db = load_json("rules.json")
    except FileNotFoundError:
        rules_db = {}
    gear_db = load_json("gear.json")
    weapons_db = load_json("weapons.json")
    armor_db = load_json("armor.json")
    try:
        evolutionist_db = load_json("evolutionist_data.json")
    except FileNotFoundError:
        evolutionist_db = {"augmentations": [], "upgrades": [], "methods": [], "table": []}
    try:
        soulshaper_db = load_json("soulshaper_data.json")
    except FileNotFoundError:
        soulshaper_db = {"aspects": [], "disciplines": [], "table": [], "spectral_sight_options": []}

    state = default_character()

    # Estado del último archivo exportado.
    # Debe existir antes de usar finish_export/open_last_pdf/export_character_pdf.
    export_download_state = {"url": "", "path": "", "kind": ""}

    def option_names(items):
        return [item["name"] for item in items]

    def dd_option(key, text=None):
        """Opción de Dropdown compatible con Flet 0.85+ y versiones anteriores."""
        text = text if text is not None else key
        if hasattr(ft, "DropdownOption"):
            return ft.DropdownOption(key=str(key), text=str(text))
        return ft.dropdown.Option(str(key), str(text))

    def slugify_filename(value: str, fallback: str = "personaje") -> str:
        return normalize_character_filename(value, fallback=fallback)

    def slugify_export_stem(value: str, fallback: str = "personaje_sin_nombre") -> str:
        value = (value or "").strip().lower()
        # Quita extensión real antes de normalizar para evitar nombres tipo jarold_json_json.
        value = re.sub(r"\.json$", "", value, flags=re.IGNORECASE)
        value = re.sub(r"[^a-z0-9áéíóúñü_-]+", "_", value, flags=re.IGNORECASE)
        value = re.sub(r"_+", "_", value).strip("._-")
        return value or fallback

    def deep_merge_defaults(data: dict, defaults: dict) -> dict:
        merged = dict(defaults)
        for key, value in (data or {}).items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                nested = dict(merged[key])
                nested.update(value)
                merged[key] = nested
            else:
                merged[key] = value
        return merged

    def campaign_dir() -> Path:
        campaign = slugify_filename(campaign_tf.value or "default", fallback="default").replace(".json", "")
        path = CHAR_DIR / campaign
        path.mkdir(parents=True, exist_ok=True)
        return path

    def list_character_files():
        path = campaign_dir()
        return sorted(path.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)

    def suggested_character_filename() -> str:
        update_state_from_controls()
        raw = character_file_tf.value or state.get("name") or state.get("handle") or "personaje_sin_nombre"
        return slugify_filename(raw, fallback="personaje_sin_nombre")

    def current_character_path() -> Path:
        filename = suggested_character_filename()
        return campaign_dir() / filename

    def campaign_export_dir() -> Path:
        campaign = slugify_filename(campaign_tf.value or "default", fallback="default").replace(".json", "")
        path = EXPORT_DIR / campaign
        path.mkdir(parents=True, exist_ok=True)
        return path

    def character_export_stem() -> str:
        update_state_from_controls()
        # Para exportar usamos primero el nombre visible del personaje.
        # El campo Archivo puede quedar con un valor viejo si se limpió o cambió personaje.
        raw = state.get("name") or state.get("handle") or character_file_tf.value or "personaje_sin_nombre"
        return slugify_export_stem(raw, fallback="personaje_sin_nombre")

    def ability_line():
        abilities = state.get("abilities", {})
        parts = []
        for key, label in ABILITIES.items():
            score = safe_int(str(abilities.get(key, 10)), 10)
            parts.append(f"- **{label}:** {score} ({fmt_mod(ability_modifier(score))})")
        return "\n".join(parts)

    def list_to_md(items, empty="—"):
        if not items:
            return empty
        return "\n".join(f"- {x}" for x in items)

    def character_markdown():
        update_state_from_controls()
        level = safe_int(str(state.get("level", 1)), 1)
        abilities = state.get("abilities", {})
        con_mod = ability_modifier(safe_int(str(abilities.get("con", 10)), 10))

        lines = []
        lines.append(f"# {state.get('name') or 'Personaje sin nombre'}")
        if state.get("handle"):
            lines.append(f"**Handle:** {state.get('handle')}")
        lines.append("")
        lines.append("## Identidad")
        lines.append(f"- **Nivel:** {level}")
        lines.append(f"- **Raza:** {state.get('race') or '—'}")
        if state.get("subrace"):
            lines.append(f"- **Subraza / variante:** {state.get('subrace')}")
        lines.append(f"- **Clase:** {state.get('char_class') or '—'}")
        if state.get("subclass"):
            lines.append(f"- **Subclase:** {state.get('subclass')}")
        lines.append(f"- **Background:** {state.get('background') or '—'}")
        lines.append(f"- **Bonus de competencia:** {fmt_mod(proficiency_bonus(level))}")
        lines.append("")
        lines.append("## Combate")
        lines.append(f"- **CA:** {state.get('armor_class', 10)}")
        lines.append(f"- **PV:** {state.get('current_hp', 0)} / {state.get('max_hp', 0)}")
        lines.append(f"- **PV temporales:** {state.get('temp_hp', 0)}")
        lines.append(f"- **Velocidad:** {state.get('speed', 30)} pies")
        lines.append(f"- **Iniciativa:** {fmt_mod(ability_modifier(safe_int(str(abilities.get('dex', 10)), 10)))}")
        lines.append(f"- **CON mod:** {fmt_mod(con_mod)}")
        lines.append("")
        lines.append("## Atributos")
        lines.append(ability_line())
        lines.append("")
        lines.append("## Salvaciones competentes")
        lines.append(list_to_md([ABILITIES.get(x, x) for x in state.get("proficient_saves", [])]))
        lines.append("")
        lines.append("## Habilidades competentes")
        lines.append(list_to_md(state.get("proficient_skills", [])))
        lines.append("")
        lines.append("## Soulshaper")
        soul = state.get("soulshaper", {})
        if state.get("char_class") == "Soulshaper" or soul.get("aspect"):
            lines.append(f"- **Aspecto:** {soul.get('aspect') or '—'}")
            lines.append(f"- **Segundo aspecto:** {soul.get('second_aspect') or '—'}")
            lines.append(f"- **Soul Surge:** {soul.get('surge_current', 0)}/{soul_surge_max()} | {'activa' if soul.get('surge_active') else 'inactiva'}")
            lines.append(f"- **Spectral Sight:** {soul.get('spectral_sight_current', 0)}/{soul_spectral_sight_max()}")
            lines.append(f"- **Reaper/Guardian:** {soul.get('path','Reaper')} {soul.get('path_uses_current', 0)}/{soul_path_uses_max()}")
            lines.append(f"- **Fragmentos de alma:** {soul.get('soul_fragments', 0)}")
            lines.append(f"- **Manifestation:** {'activa' if soul.get('manifestation_active') else 'inactiva'}")
            lines.append(f"- **Soulblades activas:** {soul.get('soulblades_active', 0)}/2")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Evolutionist")
        evo = state.get("evolutionist", {})
        if state.get("char_class") == "Evolutionist" or evo.get("augmentations") or evo.get("developed_upgrades"):
            lines.append(f"- **Augmentations:** {', '.join(evo.get('augmentations', [])) or '—'}")
            lines.append(f"- **Upgrades desarrollados:** {', '.join(evo.get('developed_upgrades', [])) or '—'}")
            lines.append(f"- **Upgrades activos:** {', '.join(evo.get('active_upgrades', [])) or '—'}")
            lines.append(f"- **Ignition:** {'activa' if evo.get('ignition_active') else 'inactiva'}; {evo.get('ignited_augmentation') or '—'}; PV gastados {evo.get('hp_spent_ignition', 0)}")
            lines.append(f"- **Undying DC:** {evo.get('undying_dc', 10)}")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Recursos de clase")
        resources = state.get("class_resources", {})
        if resources:
            for name, res in resources.items():
                lines.append(f"- **{name}:** {res.get('current')}/{res.get('max')} — Recupera: {res.get('reset','—')}. {res.get('notes','')}")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Armas")
        weapons = state.get("weapons", [])
        if weapons:
            for w in weapons:
                ability = w.get("ability", "dex")
                mod = ability_modifier(safe_int(str(abilities.get(ability, 10)), 10))
                atk = mod + (proficiency_bonus(level) if w.get("proficient", True) else 0)
                lines.append(f"- **{w.get('name','')}**: ataque {fmt_mod(atk)}, daño {w.get('damage','')} {fmt_mod(mod)}, {w.get('notes','')}")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Equipo")
        equipment = state.get("equipment", [])
        if equipment:
            for item in equipment:
                lines.append(f"- {item.get('qty', 1)}x **{item.get('name','')}** — {item.get('notes','')}")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Spellcasting")
        profile = state.get("spellcasting_profile", {})
        lines.append(f"- **Atributo:** {ABILITIES.get(profile.get('ability', spellcasting_ability.value), profile.get('ability', spellcasting_ability.value))}")
        lines.append(f"- **CD:** {spell_save_dc_text.value.replace('CD: ', '')}")
        lines.append(f"- **Ataque:** {spell_attack_text.value.replace('Ataque: ', '')}")
        slots = state.get("spell_slots", {})
        if slots:
            for lvl, slot in slots.items():
                if lvl == "pact":
                    lines.append(f"- **Pact Magic Nv.{slot.get('slot_level')}:** {slot.get('current')}/{slot.get('max')}")
                else:
                    lines.append(f"- **Slot Nv.{lvl}:** {slot.get('current')}/{slot.get('max')}")
        else:
            lines.append("- **Slots:** —")
        lines.append("")
        lines.append("## Hechizos")
        spells = state.get("spells", [])
        if spells:
            for sp in spells:
                lvl = "Cantrip" if safe_int(str(sp.get("level", 0)), 0) == 0 else f"Nivel {sp.get('level', 0)}"
                prep = "Preparado" if sp.get("prepared", True) else "No preparado"
                source = sp.get("source", "Manual")
                lines.append(f"- **{sp.get('name','')}** ({lvl}, {sp.get('school','')}, {prep}, {source}) — {sp.get('notes','')}")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Magic Items")
        magic_items = state.get("magic_items", [])
        if magic_items:
            total = available_magic_item_slots(level)
            used = sum(safe_int(str(x.get("slots", 0)), 0) for x in magic_items)
            lines.append(f"**Slots usados:** {used}/{total}")
            for item in magic_items:
                att = ", attunement" if item.get("attunement") else ""
                lines.append(f"- **{item.get('name','')}** ({item.get('rarity','')}{att}) — {item.get('slots', 0)} slots")
        else:
            lines.append("—")
        lines.append("")
        lines.append("## Reglas rápidas")
        lines.append(f"- **Severed Soul DC:** {severed_soul_dc()}")
        lines.append("- **Short rest Crystalpunk:** 10 minutos a 8 horas, máximo 2 beneficios antes de long rest.")
        lines.append("- **Long rest Crystalpunk:** al menos 5 días en zona civilizada/segura.")
        lines.append("")
        lines.append("## Validación")
        report = final_validation_report()
        important = [x for x in report if x.get("level") in ["error", "warn"]]
        if important:
            for item in important:
                lines.append(f"- **{validation_level_label(item.get('level'))}:** {item.get('category')} — {item.get('title')}: {item.get('detail','')}")
        else:
            lines.append("Sin problemas importantes detectados.")
        lines.append("")
        lines.append("## Notas")
        lines.append(state.get("notes") or "—")
        lines.append("")
        lines.append("---")
        lines.append(f"Exportado: {datetime.now().isoformat(timespec='seconds')}")
        return "\n".join(lines)

    def html_escape(value):
        return html_lib.escape(str(value if value is not None else ""))

    def stat_card_html(key, label, abilities):
        score = safe_int(str(abilities.get(key, 10)), 10)
        mod = ability_modifier(score)
        return f"""
        <div class="stat-card">
            <div class="stat-label">{html_escape(label)}</div>
            <div class="stat-score">{score}</div>
            <div class="stat-mod">{html_escape(fmt_mod(mod))}</div>
        </div>
        """

    def pills_html(items, empty="—"):
        if not items:
            return f'<span class="muted">{html_escape(empty)}</span>'
        return "".join(f'<span class="pill">{html_escape(x)}</span>' for x in items)

    def table_rows_html(rows, columns):
        if not rows:
            return f'<tr><td colspan="{len(columns)}" class="muted">—</td></tr>'
        html_rows = []
        for row in rows:
            html_rows.append("<tr>" + "".join(f"<td>{html_escape(row.get(col, ''))}</td>" for col in columns) + "</tr>")
        return "\n".join(html_rows)

    def character_html():
        """
        HTML v18:
        Hoja visual centrada en lectura web, con estética Crystalpunk:
        futuro post-apocalíptico mágico, neon arcano, paneles limpios y mejor jerarquía.
        """
        update_state_from_controls()
        level = safe_int(str(state.get("level", 1)), 1)
        abilities = state.get("abilities", {}) or {}
        name = state.get("name") or "Personaje sin nombre"
        handle = state.get("handle") or "Sin handle"
        campaign_name = campaign_tf.value or state.get("campaign") or "default"
        exported_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        selected_race = get_selected(races, race_dd.value) or {}
        selected_subrace = get_selected(selected_race.get("subraces", []), subrace_dd.value) or {}
        selected_class = get_selected(classes, class_dd.value) or {}

        pb = fmt_mod(proficiency_bonus(level))
        # Valores derivados directamente desde state para no depender de controles visuales.
        armor_class = str(state.get("armor_class", 10))
        hp = f"{state.get('current_hp', 0)} / {state.get('max_hp', 0)}"
        temp_hp = str(state.get("temp_hp", 0))
        speed = f"{state.get('speed', 30)} pies"
        initiative = fmt_mod(ability_modifier(safe_int(str(abilities.get("dex", 10)), 10)))
        spell_ability_key = (state.get("spellcasting_profile") or {}).get("ability") or "int"
        spell_ability_score = safe_int(str(abilities.get(spell_ability_key, 10)), 10)
        spell_ability_mod = ability_modifier(spell_ability_score)
        spell_dc = str(8 + proficiency_bonus(level) + spell_ability_mod)
        spell_attack = fmt_mod(proficiency_bonus(level) + spell_ability_mod)
        soul_dc = str(state.get("severed_soul_dc") or 10)
        total_magic_slots = available_magic_item_slots(level)
        used_magic_slots = sum(safe_int(str(it.get("slots", 0)), 0) for it in state.get("magic_items", []) or [])

        def esc(value):
            return html_escape(value)

        def chunk(values, size):
            return [values[i:i+size] for i in range(0, len(values), size)]

        def render_tags(items, empty="Sin datos"):
            items = [str(x).strip() for x in (items or []) if str(x).strip()]
            if not items:
                return f'<span class="empty-text">{esc(empty)}</span>'
            return "".join(f'<span class="chip">{esc(item)}</span>' for item in items)

        def render_rows(pairs):
            rows = []
            for label, value in pairs:
                value = value if value not in [None, ""] else "—"
                rows.append(
                    f'<div class="info-row"><span class="label">{esc(label)}</span><span class="value">{esc(value)}</span></div>'
                )
            return "".join(rows)

        def render_list(items, empty="—", class_name=""):
            items = [str(x).strip() for x in (items or []) if str(x).strip()]
            cls = f' class="{esc(class_name)}"' if class_name else ""
            if not items:
                return f'<li class="empty-li">{esc(empty)}</li>'
            return "".join(f'<li{cls}>{esc(item)}</li>' for item in items)

        def translate_equipment_text(value):
            """Traducción simple para equipamiento inicial generado desde datos en inglés."""
            text = str(value or "")
            replacements = [
                ("pathfinding gear", "equipo de exploración"),
                ("Pathfinding Gear", "equipo de exploración"),
                ("survival gear", "equipo de supervivencia"),
                ("Survival Gear", "equipo de supervivencia"),
                ("Casual Gear", "ropa casual"),
                ("casual gear", "ropa casual"),
                ("Plate Vest", "chaleco de placas"),
                ("Tactical Shield", "escudo táctico"),
                ("Wooden Staff", "bastón de madera"),
                ("Meeting Stone", "piedra de reunión"),
                ("Bag of Holding", "bolsa de contención"),
                ("Common Magic Item", "objeto mágico común"),
                ("common magic item", "objeto mágico común"),
                ("Gem Case", "estuche de gemas"),
                ("Starter utility magic item", "objeto mágico utilitario inicial"),
                ("starter utility magic item", "objeto mágico utilitario inicial"),
                ("no consume magic item slots", "no consume espacios de objeto mágico"),
                ("no consumes magic item slots", "no consume espacios de objeto mágico"),
                ("magic item slots", "espacios de objeto mágico"),
                ("Background: Explorer", "Trasfondo: Explorador"),
                ("Background:", "Trasfondo:"),
                ("Explorer", "Explorador"),
                ("Starter", "inicial"),
                ("utility magic item", "objeto mágico utilitario"),
                ("attunement", "sintonización"),
                ("slots", "espacios"),
                ("Knife", "Cuchillo"),
                ("Chain", "Cadena"),
            ]
            for old, new in replacements:
                text = text.replace(old, new)
            return text

        def translate_spell_text(value):
            """Traducción simple para términos de hechicería que vienen desde datos en inglés."""
            text = str(value or "")
            replacements = [
                ("Cantrip", "Truco"),
                ("cantrip", "truco"),
                ("Abjuration", "Abjuración"),
                ("Conjuration", "Conjuración"),
                ("Divination", "Adivinación"),
                ("Enchantment", "Encantamiento"),
                ("Evocation", "Evocación"),
                ("Illusion", "Ilusión"),
                ("Necromancy", "Nigromancia"),
                ("Transmutation", "Transmutación"),
                ("Prepared", "Preparado"),
                ("Not prepared", "No preparado"),
                ("Manual", "Manual"),
                ("Class", "Clase"),
                ("Race", "Raza"),
                ("Background", "Trasfondo"),
                ("Reaction", "Reacción"),
                ("Action", "Acción"),
                ("Bonus Action", "Acción adicional"),
                ("Concentration", "Concentración"),
                ("Instantaneous", "Instantáneo"),
                ("Until dispelled", "Hasta disiparse"),
                ("Self", "Personal"),
                ("Touch", "Toque"),
                ("Verbal", "Verbal"),
                ("Somatic", "Somático"),
                ("Material", "Material"),
            ]
            for old, new in replacements:
                text = text.replace(old, new)
            return text

        def translate_feature_text(value):
            """Traducción simple para rasgos/features visibles en la ficha exportada."""
            text = str(value or "")
            replacements = [
                ("Class Features", "Rasgos de clase"),
                ("Class Feature", "Rasgo de clase"),
                ("Features", "Rasgos"),
                ("Feature", "Rasgo"),
                ("Darkvision", "Visión en la oscuridad"),
                ("Keen Senses", "Sentidos agudos"),
                ("Fey Ancestry", "Ascendencia feérica"),
                ("Trance", "Trance"),
                ("Skill Versatility", "Versatilidad en habilidades"),
                ("Brave", "Valiente"),
                ("Lucky", "Afortunado"),
                ("Nimble", "Ágil"),
                ("Relentless Endurance", "Resistencia implacable"),
                ("Savage Attacks", "Ataques salvajes"),
                ("Second Wind", "Segundo aliento"),
                ("Action Surge", "Oleada de acción"),
                ("Fighting Style", "Estilo de combate"),
                ("Spellcasting", "Lanzamiento de conjuros"),
                ("Arcane Recovery", "Recuperación arcana"),
                ("Sneak Attack", "Ataque furtivo"),
                ("Expertise", "Pericia"),
                ("Rage", "Furia"),
                ("Unarmored Defense", "Defensa sin armadura"),
                ("Divine Sense", "Sentido divino"),
                ("Lay on Hands", "Imposición de manos"),
                ("Favored Enemy", "Enemigo predilecto"),
                ("Natural Explorer", "Explorador natural"),
                ("Eldritch Invocations", "Invocaciones sobrenaturales"),
                ("Pact Magic", "Magia de pacto"),
                ("Ki", "Ki"),
                ("Martial Arts", "Artes marciales"),
                ("Bardic Inspiration", "Inspiración bárdica"),
                ("Font of Magic", "Fuente de magia"),
                ("Metamagic", "Metamagia"),
            ]
            for old, new in replacements:
                text = text.replace(old, new)
            return text

        def render_feature_cards(items, empty="Sin rasgos visibles"):
            normalized = []
            for item in items or []:
                if isinstance(item, dict):
                    title = translate_feature_text(item.get("name", "")).strip()
                    if not title:
                        continue
                    detail = translate_feature_text(item.get("detail", "") or item.get("description", "") or item.get("summary", "") or "").strip()
                    level_value = str(item.get("level", "") or "").strip()
                    source = str(item.get("source", "") or "").strip()
                    kind = str(item.get("kind", "") or "").strip()
                    normalized.append({
                        "title": title,
                        "detail": detail,
                        "level": level_value,
                        "source": source,
                        "kind": kind,
                    })
                else:
                    text = translate_feature_text(item).strip()
                    if not text:
                        continue
                    if " — " in text:
                        title, detail = text.split(" — ", 1)
                    elif ": " in text and len(text) > 48:
                        title, detail = text.split(": ", 1)
                    else:
                        title, detail = text, ""
                    normalized.append({
                        "title": title,
                        "detail": detail,
                        "level": "",
                        "source": "",
                        "kind": "",
                    })
            if not normalized:
                return f'<div class="feature-empty">{esc(empty)}</div>'
            cards = []
            for item in normalized:
                meta = []
                if item.get("level"):
                    meta.append(f'Nv. {esc(item.get("level"))}')
                if item.get("source"):
                    meta.append(esc(item.get("source")))
                meta_html = ''.join(f'<span class="feature-meta-pill">{m}</span>' for m in meta)
                cards.append(
                    f"""
                    <div class="feature-card feature-card-{esc(item.get('kind') or 'general')}">
                      <div class="feature-title">{esc(item.get('title'))}</div>
                      {f'<div class="feature-meta">{meta_html}</div>' if meta_html else ''}
                      {f'<div class="feature-detail">{esc(item.get('detail'))}</div>' if item.get('detail') else ''}
                    </div>
                    """
                )
            return "".join(cards)

        def translate_proficiency_text(value):
            """Traduce habilidades, idiomas y términos de competencia que vengan en inglés."""
            text = str(value or "")
            replacements = [
                ("acrobatics", "Acrobacias"),
                ("animal handling", "Trato con animales"),
                ("arcana", "Arcano"),
                ("athletics", "Atletismo"),
                ("deception", "Engaño"),
                ("history", "Historia"),
                ("insight", "Perspicacia"),
                ("intimidation", "Intimidación"),
                ("investigation", "Investigación"),
                ("medicine", "Medicina"),
                ("nature", "Naturaleza"),
                ("perception", "Percepción"),
                ("performance", "Interpretación"),
                ("persuasion", "Persuasión"),
                ("religion", "Religión"),
                ("sleight of hand", "Juego de manos"),
                ("stealth", "Sigilo"),
                ("survival", "Supervivencia"),
                ("Common", "Común"),
                ("Elvish", "Élfico"),
                ("Dwarvish", "Enano"),
                ("Draconic", "Dracónico"),
                ("Gnomish", "Gnómico"),
                ("Goblin", "Goblin"),
                ("Halfling", "Mediano"),
                ("Orc", "Orco"),
                ("Abyssal", "Abisal"),
                ("Celestial", "Celestial"),
                ("Infernal", "Infernal"),
                ("Primordial", "Primordial"),
                ("Sylvan", "Silvano"),
                ("Undercommon", "Infracomún"),
            ]
            lowered_map = {old.lower(): new for old, new in replacements}
            if text.lower() in lowered_map:
                return lowered_map[text.lower()]
            for old, new in replacements:
                text = text.replace(old, new)
            return text

        race_traits = []
        for trait in selected_race.get("traits", []) or []:
            text = translate_feature_text(trait).strip()
            if text:
                race_traits.append({
                    "name": text,
                    "detail": "",
                    "source": state.get("race") or "Raza",
                    "kind": "racial",
                })
        for trait in selected_subrace.get("traits", []) or []:
            text = translate_feature_text(trait).strip()
            if text:
                race_traits.append({
                    "name": text,
                    "detail": "",
                    "source": state.get("subrace") or "Subraza",
                    "kind": "racial",
                })

        class_features = []
        class_feature_levels = []
        for feat in active_features_for_selected_class() or []:
            n = str(feat.get("name", "")).strip()
            if n:
                lvl = str(feat.get("level", "") or "").strip()
                if lvl:
                    class_feature_levels.append(lvl)
                detail = (
                    feat.get("description")
                    or feat.get("summary")
                    or feat.get("text")
                    or feat.get("notes")
                    or feat.get("detail")
                    or ""
                )
                class_features.append({
                    "name": translate_feature_text(n),
                    "detail": translate_feature_text(detail),
                    "level": lvl,
                    "source": feat.get("source") or state.get("char_class") or "Clase",
                    "kind": "class",
                })

        def render_features_summary():
            """Resumen visual de rasgos activos."""
            visible_levels = sorted(
                {safe_int(str(x), 0) for x in class_feature_levels if str(x).strip()},
                key=lambda x: x
            )
            level_text = "—"
            if visible_levels:
                level_text = f"{visible_levels[0]}-{visible_levels[-1]}" if len(visible_levels) > 1 else str(visible_levels[0])
            cards = [
                ("Raciales", len(race_traits), "Rasgos de linaje/subraza"),
                ("Clase", len(class_features), "Rasgos activos por nivel"),
                ("Niveles", level_text, "Rango cubierto"),
                ("Fuente", state.get("char_class") or "—", "Clase principal"),
            ]
            return "".join(
                f"""
                <div class="feature-summary-card">
                  <span class="feature-summary-label">{esc(label)}</span>
                  <span class="feature-summary-value">{esc(value)}</span>
                  <span class="feature-summary-detail">{esc(detail)}</span>
                </div>
                """
                for label, value, detail in cards
            )

        proficient_saves = [ABILITIES.get(x, x) for x in state.get("proficient_saves", []) or []]
        proficient_skills = [translate_proficiency_text(x) for x in list(state.get("proficient_skills", []) or [])]
        languages = [translate_proficiency_text(x) for x in list(state.get("languages", []) or [])]
        tools = [translate_proficiency_text(x) for x in list(state.get("tools", []) or [])]

        proficiency_summary_cards = [
            ("Competencia", pb, "Bonificador aplicado"),
            ("Idiomas", len(languages), "Lenguas conocidas"),
            ("Habilidades", len(proficient_skills), "Competencias activas"),
            ("Salvaciones", len(proficient_saves), "Tiradas reforzadas"),
            ("Herramientas", len(tools), "Usos técnicos o artesanales"),
        ]
        proficiency_summary_html = "".join(
            f"""
            <div class="proficiency-summary-card">
              <span class="proficiency-summary-label">{esc(label)}</span>
              <span class="proficiency-summary-value">{esc(value)}</span>
              <span class="proficiency-summary-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in proficiency_summary_cards
        )

        def split_note_chunks(value):
            """Separa notas por bloques para mostrarlas como bitácora."""
            raw = str(value or "").strip()
            if not raw:
                return []
            normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
            chunks = []
            current = []
            for line in normalized.split("\n"):
                clean = line.strip()
                if not clean:
                    if current:
                        chunks.append(" ".join(current))
                        current = []
                    continue
                current.append(clean)
            if current:
                chunks.append(" ".join(current))
            return chunks

        def note_type_for_chunk(chunk):
            """Clasifica una nota por marcador simple o palabra clave."""
            raw = str(chunk or "").strip()
            lower = raw.lower()
            markers = [
                ("!", "Alerta", "note-alert"),
                ("?", "Pista", "note-clue"),
                ("@", "Contacto", "note-contact"),
                ("#", "Objetivo", "note-goal"),
                ("$", "Deuda", "note-debt"),
                ("+", "Recurso", "note-resource"),
            ]
            for prefix, label, css_class in markers:
                if raw.startswith(prefix):
                    return label, css_class, raw[1:].strip()
            bracket_markers = [
                ("[alerta]", "Alerta", "note-alert"),
                ("[peligro]", "Alerta", "note-alert"),
                ("[pista]", "Pista", "note-clue"),
                ("[contacto]", "Contacto", "note-contact"),
                ("[objetivo]", "Objetivo", "note-goal"),
                ("[deuda]", "Deuda", "note-debt"),
                ("[recurso]", "Recurso", "note-resource"),
            ]
            for token, label, css_class in bracket_markers:
                if lower.startswith(token):
                    return label, css_class, raw[len(token):].strip()
            keyword_map = [
                ("objetivo", "Objetivo", "note-goal"),
                ("contacto", "Contacto", "note-contact"),
                ("pista", "Pista", "note-clue"),
                ("deuda", "Deuda", "note-debt"),
                ("herida", "Alerta", "note-alert"),
                ("recurso", "Recurso", "note-resource"),
            ]
            for keyword, label, css_class in keyword_map:
                if keyword in lower:
                    return label, css_class, raw
            return "Registro", "note-default", raw

        def render_notes_summary(value):
            chunks = split_note_chunks(value)
            type_counts = {}
            for chunk in chunks:
                label, _, _ = note_type_for_chunk(chunk)
                type_counts[label] = type_counts.get(label, 0) + 1
            top_types = ", ".join(f"{k}: {v}" for k, v in sorted(type_counts.items())) if type_counts else "Sin entradas"
            cards = [
                ("Entradas", len(chunks), "Bloques de bitácora"),
                ("Campaña", campaign_name, "Registro asociado"),
                ("Tipos", top_types, "Clasificación automática"),
                ("Exportado", exported_at, "Fecha de salida"),
            ]
            return "".join(
                f"""
                <div class="notes-summary-card">
                  <span class="notes-summary-label">{esc(label)}</span>
                  <span class="notes-summary-value">{esc(value)}</span>
                  <span class="notes-summary-detail">{esc(detail)}</span>
                </div>
                """
                for label, value, detail in cards
            )

        def render_notes_log(value):
            """Convierte notas libres en entradas visuales para el HTML exportado."""
            chunks = split_note_chunks(value)
            if not chunks:
                return """
                <div class="notes-empty">
                  <div class="note-empty-title">Sin notas registradas</div>
                  <div class="note-empty-detail">Usa este espacio para objetivos, deudas, heridas narrativas, contactos o eventos de campaña.</div>
                </div>
                """
            entries = []
            for index, chunk in enumerate(chunks, 1):
                label, css_class, clean_chunk = note_type_for_chunk(chunk)
                entries.append(
                    f"""
                    <div class="note-entry {esc(css_class)}">
                      <div class="note-index">
                        <span>LOG {index:02d}</span>
                        <span class="note-tag">{esc(label)}</span>
                      </div>
                      <div class="note-content">{esc(clean_chunk)}</div>
                    </div>
                    """
                )
            return "".join(entries)

        def render_rule_cards():
            """Tarjetas de reglas rápidas Crystalpunk para el HTML exportado."""
            rules = [
                ("CD alma cercenada", str(severed_soul_dc()), "Dificultad base para resistir efectos asociados al alma fragmentada."),
                ("Descanso corto", "10 min - 8 h", "Máximo 2 beneficios antes de un descanso largo."),
                ("Descanso largo", "5 días", "Debe ser en zona civilizada, segura o suficientemente estable."),
                ("Objetos mágicos", f"{used_magic_slots}/{total_magic_slots}", "Espacios de objeto mágico actualmente ocupados."),
            ]
            return "".join(
                f"""
                <div class="rule-card">
                  <div class="rule-label">{esc(label)}</div>
                  <div class="rule-value">{esc(value)}</div>
                  <div class="rule-detail">{esc(detail)}</div>
                </div>
                """
                for label, value, detail in rules
            )

        def render_validation_summary():
            """Resumen numérico de validación para lectura rápida."""
            report = final_validation_report()
            counts = {
                "error": sum(1 for x in report if x.get("level") == "error"),
                "warn": sum(1 for x in report if x.get("level") == "warn"),
                "ok": sum(1 for x in report if x.get("level") == "ok"),
                "info": sum(1 for x in report if x.get("level") == "info"),
            }
            status_text = "Lista para mesa"
            status_class = "validation-summary-ok"
            if counts["error"]:
                status_text = "Con problemas"
                status_class = "validation-summary-error"
            elif counts["warn"]:
                status_text = "Requiere revisión"
                status_class = "validation-summary-warn"
            cards = [
                ("Estado", status_text, "Resultado general", status_class),
                ("Problemas", counts["error"], "Errores críticos", "validation-summary-error"),
                ("Revisar", counts["warn"], "Advertencias", "validation-summary-warn"),
                ("OK", counts["ok"], "Puntos correctos", "validation-summary-ok"),
            ]
            return "".join(
                f"""
                <div class="validation-summary-card {esc(css_class)}">
                  <span class="validation-summary-label">{esc(label)}</span>
                  <span class="validation-summary-value">{esc(value)}</span>
                  <span class="validation-summary-detail">{esc(detail)}</span>
                </div>
                """
                for label, value, detail, css_class in cards
            )

        def render_validation_cards():
            """Resumen visual de advertencias y problemas relevantes."""
            report = final_validation_report()
            important = [x for x in report if x.get("level") in ["error", "warn"]]
            if not important:
                return """
                <div class="validation-clean">
                  <div class="validation-clean-title">Sin problemas importantes detectados</div>
                  <div class="validation-clean-detail">La ficha no presenta errores o advertencias críticas al momento de exportar.</div>
                </div>
                """
            cards = []
            for item in important:
                level = item.get("level", "info")
                cards.append(
                    f"""
                    <div class="validation-card validation-{esc(level)}">
                      <div class="validation-top">
                        <span class="validation-level">{esc(validation_level_label(level))}</span>
                        <span class="validation-category">{esc(item.get('category', 'General'))}</span>
                      </div>
                      <div class="validation-title">{esc(item.get('title', 'Revisión pendiente'))}</div>
                      <div class="validation-detail">{esc(item.get('detail', ''))}</div>
                    </div>
                    """
                )
            return "".join(cards)

        weapon_rows = []
        for w in state.get("weapons", []) or []:
            ability = w.get("ability", "dex")
            mod = ability_modifier(safe_int(str(abilities.get(ability, 10)), 10))
            atk = mod + (proficiency_bonus(level) if w.get("proficient", True) else 0)
            weapon_rows.append(
                f"""
                <tr>
                  <td class="w-name">{esc(translate_equipment_text(w.get('name', '—')))}</td>
                  <td>{esc(fmt_mod(atk))}</td>
                  <td>{esc(f"{w.get('damage', '—')} {fmt_mod(mod)}")}</td>
                  <td class="notes-col">{esc(translate_equipment_text(w.get('notes', '')))}</td>
                </tr>
                """
            )
        weapons_html = "".join(weapon_rows) if weapon_rows else '<tr><td colspan="4" class="empty-cell">Sin armas registradas.</td></tr>'

        raw_equipment = state.get('equipment', []) or []
        raw_magic_items = state.get('magic_items', []) or []

        equipment_items = [
            translate_equipment_text(
                f"{item.get('qty', 1)}x {item.get('name', '—')}" + (f" — {item.get('notes')}" if item.get('notes') else "")
            )
            for item in raw_equipment
        ]
        magic_items = [
            translate_equipment_text(
                f"{item.get('name', '—')}"
                + (f" · {item.get('rarity')}" if item.get('rarity') else "")
                + f" · espacios {item.get('slots', 0)}"
                + (" · sintonización" if item.get('attunement') else "")
                + (f" · {item.get('notes')}" if item.get('notes') else "")
            )
            for item in raw_magic_items
        ]

        equipment_total_qty = sum(safe_int(str(item.get("qty", 1)), 1) for item in raw_equipment)
        weapon_count = len(state.get("weapons", []) or [])
        magic_item_count = len(raw_magic_items)
        attuned_count = sum(1 for item in raw_magic_items if item.get("attunement"))
        inventory_summary_cards = [
            ("Armas", weapon_count, "Armas registradas"),
            ("Equipo", equipment_total_qty, "Unidades de equipo"),
            ("Ítems mágicos", magic_item_count, "Objetos registrados"),
            ("Sintonización", attuned_count, "Ítems que requieren vínculo"),
            ("Slots mágicos", f"{used_magic_slots}/{total_magic_slots}", "Espacios ocupados"),
        ]
        inventory_summary_html = "".join(
            f"""
            <div class="inventory-summary-card">
              <span class="inventory-summary-label">{esc(label)}</span>
              <span class="inventory-summary-value">{esc(value)}</span>
              <span class="inventory-summary-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in inventory_summary_cards
        )

        spell_slots = state.get("spell_slots", {}) or {}
        raw_spells = state.get("spells", []) or []
        sorted_spells = sorted(
            raw_spells,
            key=lambda sp: (safe_int(str(sp.get("level", 0)), 0), str(sp.get("name", "")).lower())
        )

        spell_total = len(raw_spells)
        cantrip_count = sum(1 for sp in raw_spells if safe_int(str(sp.get("level", 0)), 0) == 0)
        prepared_count = sum(1 for sp in raw_spells if sp.get("prepared", True))
        unprepared_count = max(spell_total - prepared_count, 0)
        known_levels = sorted({safe_int(str(sp.get("level", 0)), 0) for sp in raw_spells if safe_int(str(sp.get("level", 0)), 0) > 0})
        known_levels_text = ", ".join(str(x) for x in known_levels) if known_levels else "—"

        slot_current_total = 0
        slot_max_total = 0
        for _, slot in spell_slots.items():
            current_value = safe_int(str(slot.get("current", 0)), 0)
            max_value = safe_int(str(slot.get("max", 0)), 0)
            slot_current_total += current_value
            slot_max_total += max_value

        spell_dashboard_cards = [
            ("Conjuros", spell_total, "Total registrado"),
            ("Trucos", cantrip_count, "Nivel 0"),
            ("Preparados", prepared_count, "Listos para usar"),
            ("No preparados", unprepared_count, "Registrados sin preparar"),
            ("Niveles", known_levels_text, "Niveles con conjuros"),
            ("Slots", f"{slot_current_total}/{slot_max_total}", "Disponibles / máximos"),
        ]
        spell_dashboard_html = "".join(
            f"""
            <div class="spell-dashboard-card">
              <span class="spell-dashboard-label">{esc(label)}</span>
              <span class="spell-dashboard-value">{esc(value)}</span>
              <span class="spell-dashboard-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in spell_dashboard_cards
        )

        spell_slot_cards = []
        for lvl, slot in sorted(spell_slots.items(), key=lambda x: 99 if x[0] == "pact" else safe_int(str(x[0]), 0)):
            if lvl == "pact":
                slot_label = f"Pacto Nv.{slot.get('slot_level', '—')}"
            else:
                slot_label = f"Nivel {lvl}"
            current_value = safe_int(str(slot.get("current", 0)), 0)
            max_value = safe_int(str(slot.get("max", 0)), 0)
            used_value = max(max_value - current_value, 0)
            used_pct = 0 if max_value <= 0 else int(min(max(used_value / max_value, 0), 1) * 100)
            slot_state = "slot-empty" if current_value <= 0 and max_value > 0 else "slot-available"
            spell_slot_cards.append(
                f"""
                <div class="spell-slot-card {esc(slot_state)}">
                  <div class="slot-top">
                    <span class="slot-label">{esc(slot_label)}</span>
                    <span class="slot-value">{esc(current_value)}/{esc(max_value)}</span>
                  </div>
                  <div class="slot-meter"><span style="width:{esc(used_pct)}%"></span></div>
                  <div class="slot-caption">{esc(used_value)} usado(s)</div>
                </div>
                """
            )
        spell_slots_html = "".join(spell_slot_cards) if spell_slot_cards else '<span class="empty-text">Sin slots registrados</span>'

        spell_group_counts = {}
        spell_group_prepared = {}
        for sp in sorted_spells:
            lvl = safe_int(str(sp.get("level", 0)), 0)
            spell_group_counts[lvl] = spell_group_counts.get(lvl, 0) + 1
            if sp.get("prepared", True):
                spell_group_prepared[lvl] = spell_group_prepared.get(lvl, 0) + 1

        spells_rows = []
        current_spell_group = None
        for sp in sorted_spells:
            spell_level = safe_int(str(sp.get("level", 0)), 0)
            level_text = "Truco" if spell_level == 0 else f"Nivel {spell_level}"
            base_group_label = "Trucos" if spell_level == 0 else f"Hechizos de nivel {spell_level}"
            group_count = spell_group_counts.get(spell_level, 0)
            group_prepared = spell_group_prepared.get(spell_level, 0)
            group_label = f"{base_group_label} · {group_count} registrado(s) · {group_prepared} preparado(s)"
            if group_label != current_spell_group:
                current_spell_group = group_label
                spells_rows.append(
                    f'<tr class="spell-group-row"><td colspan="6">{esc(group_label)}</td></tr>'
                )
            school = translate_spell_text(sp.get("school") or "—")
            prepared = "Preparado" if sp.get("prepared", True) else "No preparado"
            prepared_class = "prepared-yes" if sp.get("prepared", True) else "prepared-no"
            source = translate_spell_text(sp.get("source") or "Manual")
            detail_parts = []
            if sp.get("duration"):
                detail_parts.append(translate_spell_text(sp.get("duration")))
            if sp.get("notes"):
                detail_parts.append(translate_spell_text(sp.get("notes")))
            detail = " · ".join([x for x in detail_parts if str(x).strip()]) or "—"
            spells_rows.append(
                f"""
                <tr>
                  <td class="spell-name">{esc(sp.get('name', '—'))}</td>
                  <td>{esc(level_text)}</td>
                  <td>{esc(school)}</td>
                  <td><span class="prepared-pill {esc(prepared_class)}">{esc(prepared)}</span></td>
                  <td>{esc(source)}</td>
                  <td class="notes-col">{esc(detail)}</td>
                </tr>
                """
            )
        spells_html = "".join(spells_rows) if spells_rows else '<tr><td colspan="6" class="empty-cell">Sin hechizos cargados.</td></tr>'

        quick_weapon_cards = []
        for w in (state.get("weapons", []) or [])[:4]:
            ability = w.get("ability", "dex")
            mod = ability_modifier(safe_int(str(abilities.get(ability, 10)), 10))
            atk = mod + (proficiency_bonus(level) if w.get("proficient", True) else 0)
            weapon_name = translate_equipment_text(w.get("name", "Arma"))
            damage_text = f"{w.get('damage', '—')} {fmt_mod(mod)}"
            notes = translate_equipment_text(w.get("notes", "")) or "Sin notas"
            quick_weapon_cards.append(
                f"""
                <div class="quick-action-card quick-weapon-card">
                  <span class="quick-action-label">Arma</span>
                  <span class="quick-action-title">{esc(weapon_name)}</span>
                  <span class="quick-action-main">Ataque {esc(fmt_mod(atk))} · Daño {esc(damage_text)}</span>
                  <span class="quick-action-detail">{esc(notes)}</span>
                </div>
                """
            )
        quick_weapons_html = "".join(quick_weapon_cards) if quick_weapon_cards else '<div class="quick-empty">Sin armas registradas.</div>'

        quick_spell_cards = []
        highlighted_spells = [sp for sp in sorted_spells if sp.get("prepared", True)][:5]
        if not highlighted_spells:
            highlighted_spells = sorted_spells[:5]
        for sp in highlighted_spells:
            spell_level = safe_int(str(sp.get("level", 0)), 0)
            level_text = "Truco" if spell_level == 0 else f"Nivel {spell_level}"
            school = translate_spell_text(sp.get("school") or "—")
            detail_parts = []
            if sp.get("duration"):
                detail_parts.append(translate_spell_text(sp.get("duration")))
            if sp.get("notes"):
                detail_parts.append(translate_spell_text(sp.get("notes")))
            detail = " · ".join([x for x in detail_parts if str(x).strip()]) or "Sin detalle"
            quick_spell_cards.append(
                f"""
                <div class="quick-action-card quick-spell-card">
                  <span class="quick-action-label">{esc(level_text)} · {esc(school)}</span>
                  <span class="quick-action-title">{esc(sp.get('name', 'Hechizo'))}</span>
                  <span class="quick-action-main">CD {esc(spell_dc)} · Ataque {esc(spell_attack)}</span>
                  <span class="quick-action-detail">{esc(detail)}</span>
                </div>
                """
            )
        quick_spells_html = "".join(quick_spell_cards) if quick_spell_cards else '<div class="quick-empty">Sin conjuros registrados.</div>'

        class_resources = state.get("class_resources", {}) or {}
        quick_resource_cards = []
        for res_name, res_data in list(class_resources.items())[:6]:
            if isinstance(res_data, dict):
                current_value = res_data.get("current", res_data.get("value", "—"))
                max_value = res_data.get("max", res_data.get("maximum", "—"))
                reset_text = res_data.get("reset", res_data.get("recharge", "—"))
            else:
                current_value = res_data
                max_value = "—"
                reset_text = "Manual"
            quick_resource_cards.append(
                f"""
                <div class="quick-action-card quick-resource-card">
                  <span class="quick-action-label">Recurso</span>
                  <span class="quick-action-title">{esc(res_name)}</span>
                  <span class="quick-action-main">{esc(current_value)} / {esc(max_value)}</span>
                  <span class="quick-action-detail">Recuperación: {esc(reset_text)}</span>
                </div>
                """
            )
        quick_resources_html = "".join(quick_resource_cards) if quick_resource_cards else '<div class="quick-empty">Sin recursos de clase activos.</div>'

        quick_reference_cards = [
            ("CA", armor_class, "Defensa base"),
            ("Iniciativa", initiative, "Entrada a combate"),
            ("Velocidad", speed, "Movimiento"),
            ("Competencia", pb, "Bonificador"),
            ("CD conjuro", spell_dc, "Dificultad mágica"),
            ("CD alma", soul_dc, "Resistencia espiritual"),
        ]
        quick_reference_html = "".join(
            f"""
            <div class="quick-reference-card">
              <span class="quick-reference-label">{esc(label)}</span>
              <span class="quick-reference-value">{esc(value)}</span>
              <span class="quick-reference-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in quick_reference_cards
        )

        module_resource_cards = []
        for res_name, res_data in class_resources.items():
            if isinstance(res_data, dict):
                current_value = res_data.get("current", res_data.get("value", "—"))
                max_value = res_data.get("max", res_data.get("maximum", "—"))
                reset_text = res_data.get("reset", res_data.get("recharge", "—"))
                detail_text = res_data.get("description", res_data.get("notes", ""))
            else:
                current_value = res_data
                max_value = "—"
                reset_text = "Manual"
                detail_text = ""
            module_resource_cards.append(
                f"""
                <div class="module-card module-resource-card">
                  <span class="module-card-label">Recurso</span>
                  <span class="module-card-title">{esc(res_name)}</span>
                  <span class="module-card-main">{esc(current_value)} / {esc(max_value)}</span>
                  <span class="module-card-detail">Recuperación: {esc(reset_text)}{esc(' · ' + str(detail_text)) if detail_text else ''}</span>
                </div>
                """
            )
        module_resources_html = "".join(module_resource_cards) if module_resource_cards else '<div class="module-empty">Sin recursos de clase registrados.</div>'

        evo_state = state.get("evolutionist", {}) or {}
        soul_state = state.get("soulshaper", {}) or {}

        evo_cards = [
            ("Augmentations", len(evo_state.get("augmentations", []) or []), "Aumentos conocidos"),
            ("Upgrades", len(evo_state.get("developed_upgrades", []) or []), "Mejoras desarrolladas"),
            ("Activos", len(evo_state.get("active_upgrades", []) or []), "Upgrades activos"),
            ("Ignition", "Activa" if evo_state.get("ignition_active") else "Inactiva", evo_state.get("ignited_augmentation") or "Sin augmentation encendida"),
            ("HP ignition", evo_state.get("hp_spent_ignition", 0), "Puntos gastados"),
            ("Undying DC", evo_state.get("undying_dc", 10), "Dificultad actual"),
        ]
        evo_html = "".join(
            f"""
            <div class="module-card module-evo-card">
              <span class="module-card-label">{esc(label)}</span>
              <span class="module-card-title">{esc(value)}</span>
              <span class="module-card-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in evo_cards
        )

        soul_cards = [
            ("Aspecto", soul_state.get("aspect") or "—", "Aspecto emocional principal"),
            ("Segundo aspecto", soul_state.get("second_aspect") or "—", "Solo si corresponde"),
            ("Soul Surge", soul_state.get("surge_current", 0), "Usos actuales"),
            ("Daño", soul_state.get("surge_damage_type", "force"), "Tipo de daño"),
            ("Ruta", soul_state.get("path", "Reaper"), "Reaper / Guardian"),
            ("Fragmentos", soul_state.get("soul_fragments", 0), "Soul fragments"),
            ("Manifestación", "Activa" if soul_state.get("manifestation_active") else "Inactiva", "Estado de manifestación"),
            ("Soulblades", soul_state.get("soulblades_active", 0), "Hojas conjuradas"),
            ("Overdrive", "Activo" if soul_state.get("overdrive_active") else "Inactivo", "Estado de overdrive"),
        ]
        soul_html = "".join(
            f"""
            <div class="module-card module-soul-card">
              <span class="module-card-label">{esc(label)}</span>
              <span class="module-card-title">{esc(value)}</span>
              <span class="module-card-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in soul_cards
        )

        module_summary_cards = [
            ("Clase", state.get("char_class") or "—", "Clase principal"),
            ("Subclase", state.get("subclass") or "—", "Especialización"),
            ("Perfil recursos", state.get("class_resource_profile") or "—", "Automatización aplicada"),
            ("Evolutionist", evo_state.get("applied_profile") or "—", "Perfil aplicado"),
            ("Soulshaper", soul_state.get("applied_profile") or "—", "Perfil aplicado"),
        ]
        module_summary_html = "".join(
            f"""
            <div class="module-summary-card">
              <span class="module-summary-label">{esc(label)}</span>
              <span class="module-summary-value">{esc(value)}</span>
              <span class="module-summary-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in module_summary_cards
        )

        # v42.9.1 hotfix:
        # estas variables deben existir antes del Resumen compacto de mesa.
        lineage_parts = [state.get("race"), state.get("subrace")]
        class_parts = [state.get("char_class"), state.get("subclass")]
        lineage_text = " / ".join(str(x) for x in lineage_parts if x) or "Linaje sin definir"
        class_text = " / ".join(str(x) for x in class_parts if x) or "Clase sin definir"

        # v42.9.2 hotfix:
        # el Resumen compacto también usa mejor/peor atributo antes del bloque Atributos.
        compact_ability_order = ["str", "dex", "con", "int", "wis", "cha"]
        compact_ability_pairs = []
        for compact_key in compact_ability_order:
            compact_score = safe_int(str(abilities.get(compact_key, 10)), 10)
            compact_ability_pairs.append((
                compact_key,
                ABILITIES.get(compact_key, compact_key),
                compact_score,
                ability_modifier(compact_score),
            ))
        strongest_ability = max(compact_ability_pairs, key=lambda x: (x[2], x[3]))
        weakest_ability = min(compact_ability_pairs, key=lambda x: (x[2], x[3]))

        def compact_rows(items):
            return "".join(
                f'<div class="compact-row"><span>{esc(label)}</span><strong>{esc(value)}</strong></div>'
                for label, value in items
            )

        compact_identity_html = compact_rows([
            ("Personaje", name),
            ("Alias", handle),
            ("Campaña", campaign_name),
            ("Linaje", lineage_text),
            ("Clase", class_text),
            ("Trasfondo", state.get("background") or "—"),
        ])
        compact_combat_html = compact_rows([
            ("PV", hp),
            ("PV temporales", temp_hp),
            ("CA", armor_class),
            ("Iniciativa", initiative),
            ("Velocidad", speed),
            ("Competencia", pb),
        ])
        compact_magic_html = compact_rows([
            ("Atributo mágico", ABILITIES.get(spell_ability_key, spell_ability_key)),
            ("CD conjuro", spell_dc),
            ("Ataque conjuro", spell_attack),
            ("CD alma", soul_dc),
            ("Slots conjuro", f"{slot_current_total}/{slot_max_total}"),
            ("Objetos mágicos", f"{used_magic_slots}/{total_magic_slots}"),
        ])
        compact_resources_html = compact_rows([
            ("Armas", weapon_count),
            ("Equipo", equipment_total_qty),
            ("Conjuros", spell_total),
            ("Preparados", prepared_count),
            ("Recursos clase", len(class_resources)),
            ("Notas", len(split_note_chunks(state.get("notes", "")))),
        ])

        compact_focus_items = [
            ("Fortaleza", f"{strongest_ability[1]} {strongest_ability[2]}", f"Mod. {fmt_mod(strongest_ability[3])}"),
            ("Punto débil", f"{weakest_ability[1]} {weakest_ability[2]}", f"Mod. {fmt_mod(weakest_ability[3])}"),
            ("Rasgos", f"{len(race_traits) + len(class_features)}", "Raciales + clase"),
            ("Validación", "Revisar" if any(x.get("level") in ["error", "warn"] for x in final_validation_report()) else "OK", "Estado general"),
        ]
        compact_focus_html = "".join(
            f"""
            <div class="compact-focus-card">
              <span class="compact-focus-label">{esc(label)}</span>
              <span class="compact-focus-value">{esc(value)}</span>
              <span class="compact-focus-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in compact_focus_items
        )

        notes_text = state.get("notes", "") or "Sin notas adicionales."
        background_desc = selected_race.get('description', '') or selected_class.get('description', '') or 'Superviviente de un mundo fracturado por tecnología arcana.'

        stats_cards = []
        ability_groups = {
            "str": "Cuerpo",
            "dex": "Cuerpo",
            "con": "Cuerpo",
            "int": "Mente",
            "wis": "Mente",
            "cha": "Presencia",
        }
        ability_codes = {
            "str": "FUE",
            "dex": "DES",
            "con": "CON",
            "int": "INT",
            "wis": "SAB",
            "cha": "CAR",
        }
        for key, label in [("str", "Fuerza"), ("dex", "Destreza"), ("con", "Constitución"), ("int", "Inteligencia"), ("wis", "Sabiduría"), ("cha", "Carisma")]:
            score = safe_int(str(abilities.get(key, 10)), 10)
            mod = fmt_mod(ability_modifier(score))
            group = ability_groups.get(key, "Núcleo")
            code_label = ability_codes.get(key, key.upper())
            stats_cards.append(
                f"""
                <div class='stat-card attribute-card attribute-{esc(key)}'>
                  <div class='stat-topline'>
                    <span class='stat-code'>{esc(code_label)}</span>
                    <span class='stat-group'>{esc(group)}</span>
                  </div>
                  <div class='stat-name'>{esc(label)}</div>
                  <div class='stat-score-row'>
                    <div>
                      <span class='stat-small-label'>Puntaje</span>
                      <div class='stat-score'>{esc(score)}</div>
                    </div>
                    <div>
                      <span class='stat-small-label'>Mod.</span>
                      <div class='stat-mod'>{esc(mod)}</div>
                    </div>
                  </div>
                </div>
                """
            )
        stats_html = ''.join(stats_cards)

        ability_order = ["str", "dex", "con", "int", "wis", "cha"]
        ability_pairs = []
        for key in ability_order:
            score = safe_int(str(abilities.get(key, 10)), 10)
            ability_pairs.append((key, ABILITIES.get(key, key), score, ability_modifier(score)))
        strongest_ability = max(ability_pairs, key=lambda x: (x[2], x[3]))
        weakest_ability = min(ability_pairs, key=lambda x: (x[2], x[3]))
        body_avg = round(sum(safe_int(str(abilities.get(k, 10)), 10) for k in ["str", "dex", "con"]) / 3, 1)
        mind_avg = round(sum(safe_int(str(abilities.get(k, 10)), 10) for k in ["int", "wis"]) / 2, 1)
        presence_avg = round(safe_int(str(abilities.get("cha", 10)), 10), 1)

        def attribute_band(value):
            if value >= 16:
                return "Sobresaliente"
            if value >= 14:
                return "Fuerte"
            if value >= 11:
                return "Funcional"
            return "Débil"

        attribute_summary_cards = [
            ("Mejor atributo", f"{strongest_ability[1]} {strongest_ability[2]}", f"Mod. {fmt_mod(strongest_ability[3])}"),
            ("Atributo bajo", f"{weakest_ability[1]} {weakest_ability[2]}", f"Mod. {fmt_mod(weakest_ability[3])}"),
            ("Cuerpo", body_avg, attribute_band(body_avg)),
            ("Mente", mind_avg, attribute_band(mind_avg)),
            ("Presencia", presence_avg, attribute_band(presence_avg)),
        ]
        attribute_summary_html = "".join(
            f"""
            <div class="attribute-summary-card">
              <span class="attribute-summary-label">{esc(label)}</span>
              <span class="attribute-summary-value">{esc(value)}</span>
              <span class="attribute-summary-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in attribute_summary_cards
        )

        status_cards = [
            ("PV", hp, "Salud actual / máxima", "status-hp"),
            ("PV temp.", temp_hp, "Puntos temporales", "status-temp"),
            ("CA", armor_class, "Clase de armadura", "status-ac"),
            ("Iniciativa", initiative, "Apertura de combate", "status-init"),
            ("Velocidad", speed, "Movimiento base", "status-speed"),
            ("Comp.", pb, "Bonificador de competencia", "status-prof"),
            ("CD conjuro", spell_dc, "Dificultad de conjuros", "status-spell"),
            ("Ataque conjuro", spell_attack, "Ataque mágico", "status-spellatk"),
            ("CD alma", soul_dc, "Resistencia espiritual", "status-soul"),
            ("Obj. mágicos", f"{used_magic_slots}/{total_magic_slots}", "Espacios usados", "status-magic"),
        ]
        operational_status_html = "".join(
            f"""
            <div class="status-card {esc(css_class)}">
              <span class="status-label">{esc(label)}</span>
              <span class="status-value">{esc(value)}</span>
              <span class="status-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail, css_class in status_cards
        )

        overview_left = render_rows([
            ("Nivel", level),
            ("Raza", state.get("race") or "—"),
            ("Subraza", state.get("subrace") or "—"),
            ("Clase", state.get("char_class") or "—"),
            ("Subclase", state.get("subclass") or "—"),
            ("Trasfondo", state.get("background") or "—"),
            ("Competencia", pb),
        ])
        overview_right = render_rows([
            ("CA", armor_class),
            ("PV", hp),
            ("PV temporales", temp_hp),
            ("Velocidad", speed),
            ("Iniciativa", initiative),
            ("CD conjuro", spell_dc),
            ("Ataque conjuro", spell_attack),
            ("CD alma", soul_dc),
            ("Espacios mágicos", f"{used_magic_slots}/{total_magic_slots}"),
        ])

        identity_line = f"{lineage_text} · {class_text}"
        if state.get("background"):
            identity_line += f" · {state.get('background')}"
        hero_tags = [
            f"Nivel {level}",
            f"CA {armor_class}",
            f"PV {hp}",
            f"Inic. {initiative}",
            f"Comp. {pb}",
        ]
        hero_tags_html = "".join(f'<span class="hero-tag">{esc(tag)}</span>' for tag in hero_tags)

        dossier_summary_cards = [
            ("Identidad", lineage_text, "Raza, subraza o linaje"),
            ("Especialización", class_text, "Clase y subclase"),
            ("Rol de mesa", state.get("background") or "—", "Trasfondo declarado"),
            ("Exportación", exported_at, "Fecha de generación"),
        ]
        dossier_summary_html = "".join(
            f"""
            <div class="dossier-summary-card">
              <span class="dossier-summary-label">{esc(label)}</span>
              <span class="dossier-summary-value">{esc(value)}</span>
              <span class="dossier-summary-detail">{esc(detail)}</span>
            </div>
            """
            for label, value, detail in dossier_summary_cards
        )

        html_background_path = pick_background_file()
        html_background_uri = background_data_uri(html_background_path)

        css = """
:root {
  --void:#030611;
  --night:#07101d;
  --panel:rgba(4,10,22,.82);
  --panel-strong:rgba(5,13,28,.92);
  --glass:rgba(255,255,255,.045);
  --cyan:#27e9ff;
  --cyan2:#69f6ff;
  --pink:#ff4f9a;
  --violet:#b06cff;
  --amber:#ffd36e;
  --soul:#78ffd7;
  --text:#eff7ff;
  --muted:#a9b8c7;
  --line:rgba(39,233,255,.34);
  --line-pink:rgba(255,79,154,.30);
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
html{scroll-behavior:smooth}
[id]{scroll-margin-top:18px}
body{
  min-height:100vh;
  color:var(--text);
  font-family:"Segoe UI",Inter,Arial,sans-serif;
  background-color:var(--void);
  background-image:
    linear-gradient(180deg, rgba(1,4,13,.58), rgba(1,4,13,.78) 42%, rgba(1,4,13,.92)),
    radial-gradient(circle at 16% 12%, rgba(39,233,255,.24), transparent 25%),
    radial-gradient(circle at 78% 18%, rgba(255,79,154,.20), transparent 28%),
    url("__CRYSTALPUNK_BG_URI__"),
    linear-gradient(160deg, #030611 0%, #07101d 42%, #120722 100%);
  background-size:cover, auto, auto, cover, cover;
  background-position:center, center, center, center, center;
  background-attachment:fixed, scroll, scroll, fixed, fixed;
}
body::before{
  content:"";
  position:fixed;
  inset:0;
  pointer-events:none;
  background:
    repeating-linear-gradient(90deg, rgba(39,233,255,.035) 0 1px, transparent 1px 96px),
    repeating-linear-gradient(0deg, rgba(255,255,255,.018) 0 1px, transparent 1px 96px),
    linear-gradient(115deg, transparent 0 16%, rgba(39,233,255,.09) 16.2%, transparent 16.55% 100%),
    radial-gradient(circle at 50% 100%, rgba(176,108,255,.13), transparent 40%);
  opacity:.82;
  mix-blend-mode:screen;
}
body::after{
  content:"";
  position:fixed;
  inset:18px;
  border:1px solid rgba(39,233,255,.12);
  border-radius:34px;
  box-shadow:0 0 72px rgba(39,233,255,.07), inset 0 0 80px rgba(255,79,154,.035);
  pointer-events:none;
}
.sheet{
  max-width:1420px;
  margin:0 auto;
  padding:32px 28px 46px;
  position:relative;
}
.hero{
  position:relative;
  overflow:hidden;
  border-radius:32px;
  padding:30px;
  margin-bottom:18px;
  background:
    linear-gradient(135deg, rgba(3,8,20,.94), rgba(8,14,31,.82)),
    radial-gradient(circle at 85% 10%, rgba(255,79,154,.17), transparent 36%),
    radial-gradient(circle at 16% 88%, rgba(39,233,255,.14), transparent 42%);
  border:1px solid var(--line);
  box-shadow:
    0 24px 74px rgba(0,0,0,.42),
    0 0 0 1px rgba(255,255,255,.025) inset,
    0 0 42px rgba(39,233,255,.065);
  display:grid;
  grid-template-columns:1.18fr .92fr;
  gap:24px;
  backdrop-filter:blur(8px);
}
.hero::before{
  content:"";
  position:absolute;
  inset:-2px;
  background:
    linear-gradient(90deg, rgba(39,233,255,.16), transparent 32%, transparent 68%, rgba(255,79,154,.14)),
    repeating-linear-gradient(135deg, transparent 0 18px, rgba(255,255,255,.022) 18px 19px);
  pointer-events:none;
}
.hero::after{
  content:"SOUL GRID ONLINE";
  position:absolute;
  right:24px;
  bottom:16px;
  color:rgba(255,211,110,.42);
  letter-spacing:.28em;
  font-size:10px;
  font-weight:800;
}
.brand-kicker{
  position:relative;
  z-index:2;
  color:var(--muted);
  text-transform:uppercase;
  letter-spacing:.26em;
  font-size:12px;
  margin-bottom:11px;
}
.brand-title{
  position:relative;
  z-index:2;
  font-size:66px;
  font-weight:950;
  letter-spacing:.055em;
  color:var(--cyan);
  line-height:1;
  text-shadow:0 0 16px rgba(39,233,255,.36), 0 0 42px rgba(39,233,255,.16);
}
.brand-title::after{
  content:"// SOUL-CRYSTAL DOSSIER";
  display:block;
  margin-top:10px;
  font-size:12px;
  letter-spacing:.38em;
  color:var(--amber);
  text-shadow:none;
}
.brand-sub{
  position:relative;
  z-index:2;
  margin-top:14px;
  font-size:20px;
  color:var(--pink);
  font-weight:780;
}
.brand-flavor{
  position:relative;
  z-index:2;
  margin-top:15px;
  max-width:780px;
  color:#c8d6e4;
  line-height:1.58;
  font-size:15px;
}
.hero-identity-line{
  position:relative;
  z-index:2;
  margin-top:13px;
  color:#f4f8ff;
  font-size:17px;
  font-weight:850;
  line-height:1.45;
  text-shadow:0 0 12px rgba(39,233,255,.10);
}
.hero-tag-row{
  position:relative;
  z-index:2;
  display:flex;
  flex-wrap:wrap;
  gap:8px;
  margin-top:13px;
}
.hero-tag{
  display:inline-flex;
  align-items:center;
  padding:8px 11px;
  border-radius:999px;
  color:#eaf7ff;
  font-size:12px;
  font-weight:850;
  letter-spacing:.04em;
  background:rgba(255,255,255,.055);
  border:1px solid rgba(39,233,255,.18);
}
.profile-card{
  position:relative;
  z-index:2;
  background:
    linear-gradient(180deg, rgba(6,13,28,.86), rgba(10,16,34,.78)),
    radial-gradient(circle at 100% 0%, rgba(176,108,255,.14), transparent 42%);
  border:1px solid rgba(176,108,255,.30);
  border-radius:25px;
  padding:22px;
  display:flex;
  flex-direction:column;
  justify-content:space-between;
  box-shadow:inset 0 0 34px rgba(255,255,255,.03);
}
.profile-card::before{
  content:"";
  position:absolute;
  left:16px;
  top:16px;
  width:46px;
  height:46px;
  border:1px solid rgba(39,233,255,.34);
  clip-path:polygon(50% 0,100% 50%,50% 100%,0 50%);
  background:radial-gradient(circle, rgba(39,233,255,.18), transparent 64%);
  box-shadow:0 0 22px rgba(39,233,255,.14);
}
.profile-name{
  font-size:43px;
  font-weight:940;
  text-align:right;
  line-height:1.04;
  color:#f9fcff;
  text-shadow:0 0 14px rgba(255,255,255,.09);
}
.profile-handle{
  font-size:18px;
  color:var(--muted);
  text-align:right;
  margin-top:6px;
}
.profile-grid{
  display:grid;
  grid-template-columns:1fr 1fr;
  gap:12px;
  margin-top:20px;
}
.profile-grid-large{
  grid-template-columns:1fr 1fr;
}
.quick-nav{
  position:relative;
  z-index:1;
  display:flex;
  flex-wrap:wrap;
  gap:9px;
  margin:16px 0 18px;
  padding:13px;
  border-radius:20px;
  background:
    linear-gradient(180deg, rgba(5,13,28,.68), rgba(3,8,19,.74)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.065), transparent 40%);
  border:1px solid rgba(255,255,255,.08);
  box-shadow:0 14px 40px rgba(0,0,0,.20);
}
.quick-nav a{
  color:#eaf7ff;
  text-decoration:none;
  font-size:13px;
  font-weight:850;
  letter-spacing:.04em;
  padding:9px 12px;
  border-radius:999px;
  background:rgba(255,255,255,.045);
  border:1px solid rgba(39,233,255,.14);
}
.quick-nav a:hover{
  color:var(--cyan2);
  border-color:rgba(39,233,255,.36);
  background:rgba(39,233,255,.07);
}
.profile-stat{
  padding:12px 14px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,255,255,.075);
}
.profile-stat .k{
  display:block;
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.13em;
  margin-bottom:6px;
}
.profile-stat .v{
  font-size:18px;
  font-weight:850;
  color:var(--text);
  line-height:1.2;
}
.profile-grid-large .profile-stat{
  min-height:72px;
}
.main-grid{
  display:grid;
  grid-template-columns:repeat(12,1fr);
  gap:16px;
}
.panel{
  position:relative;
  background:
    linear-gradient(180deg, var(--panel), rgba(3,8,19,.88)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.07), transparent 46%);
  border:1px solid var(--line);
  border-radius:24px;
  padding:19px 19px 17px;
  overflow:hidden;
  box-shadow:
    0 14px 42px rgba(0,0,0,.31),
    inset 0 0 0 1px rgba(255,255,255,.018);
  backdrop-filter:blur(7px);
}
.panel::before{
  content:"";
  position:absolute;
  left:18px;
  top:0;
  width:108px;
  height:2px;
  background:linear-gradient(90deg, var(--cyan), transparent);
  box-shadow:0 0 18px rgba(39,233,255,.32);
}
.panel::after{
  content:"";
  position:absolute;
  right:-38px;
  top:-38px;
  width:110px;
  height:110px;
  border-radius:50%;
  background:radial-gradient(circle, rgba(255,79,154,.10), transparent 70%);
  pointer-events:none;
}
.panel h2{
  position:relative;
  z-index:1;
  margin:0 0 14px;
  color:var(--cyan);
  font-size:23px;
  letter-spacing:.02em;
  text-shadow:0 0 12px rgba(39,233,255,.17);
}
.panel h2::before{
  content:"◇ ";
  color:var(--amber);
}
.panel .section-note{
  position:relative;
  z-index:1;
  color:var(--muted);
  font-size:13px;
  margin:-6px 0 12px;
}
.compact-panel{
  padding-bottom:18px;
}
.table-mode-note{
  position:relative;
  z-index:1;
  display:flex;
  align-items:center;
  gap:12px;
  margin-bottom:16px;
  padding:12px 14px;
  border-radius:16px;
  background:
    linear-gradient(90deg, rgba(255,211,110,.10), rgba(39,233,255,.055)),
    rgba(2,7,18,.46);
  border:1px solid rgba(255,211,110,.18);
}
.table-mode-kicker{
  flex:0 0 auto;
  color:var(--amber);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.14em;
  font-weight:950;
}
.table-mode-text{
  color:#dbe4ee;
  font-size:13px;
  line-height:1.42;
}
.compact-focus-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(4, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.compact-focus-card{
  min-height:86px;
  padding:12px 13px;
  border-radius:16px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.052), rgba(255,255,255,.022)),
    rgba(2,7,18,.45);
  border:1px solid rgba(255,211,110,.16);
}
.compact-focus-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.compact-focus-value{
  display:block;
  color:var(--amber);
  font-size:20px;
  font-weight:950;
  margin:5px 0 3px;
  word-break:break-word;
}
.compact-focus-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.compact-layout{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(4, minmax(0, 1fr));
  gap:18px;
}
.compact-block{
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,211,110,.065), transparent 40%);
}
.compact-table{
  display:grid;
  gap:0;
  padding:0 16px 16px;
}
.compact-row{
  display:grid;
  grid-template-columns:minmax(90px,.9fr) minmax(0,1.1fr);
  gap:10px;
  padding:9px 0;
  border-bottom:1px solid rgba(255,255,255,.06);
}
.compact-row:last-child{
  border-bottom:0;
}
.compact-row span{
  color:var(--muted);
  font-size:12px;
  line-height:1.35;
}
.compact-row strong{
  color:#f4f8ff;
  font-size:13px;
  line-height:1.35;
  word-break:break-word;
}
.status-panel{
  padding-bottom:18px;
}
.status-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(5, minmax(0, 1fr));
  gap:12px;
}
.status-card{
  min-height:98px;
  padding:14px 15px;
  border-radius:18px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.055), rgba(255,255,255,.024)),
    rgba(2,7,18,.46);
  border:1px solid rgba(39,233,255,.14);
}
.status-label{
  display:block;
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.status-value{
  display:block;
  color:#f4f8ff;
  font-size:24px;
  font-weight:950;
  margin:6px 0 3px;
}
.status-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.35;
}
.status-hp,.status-temp{border-color:rgba(120,255,215,.22)}
.status-ac,.status-init,.status-speed{border-color:rgba(39,233,255,.20)}
.status-spell,.status-spellatk{border-color:rgba(176,108,255,.22)}
.status-soul,.status-magic{border-color:rgba(255,79,154,.22)}
.quick-panel{
  padding-bottom:18px;
}
.quick-reference-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(6, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.quick-reference-card{
  min-height:84px;
  padding:12px 13px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(39,233,255,.14);
}
.quick-reference-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.quick-reference-value{
  display:block;
  color:var(--cyan2);
  font-size:21px;
  font-weight:950;
  margin:5px 0 3px;
}
.quick-reference-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.quick-layout{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:1fr 1fr 1fr;
  gap:18px;
}
.quick-block{
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.07), transparent 40%);
}
.quick-spells-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(176,108,255,.08), transparent 40%);
}
.quick-resources-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,211,110,.08), transparent 40%);
}
.quick-card-grid{
  display:grid;
  gap:12px;
  padding:0 16px 16px;
}
.quick-action-card{
  display:grid;
  gap:6px;
  padding:13px 14px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,255,255,.10);
}
.quick-action-label{
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.quick-action-title{
  color:#f4f8ff;
  font-size:16px;
  font-weight:900;
  line-height:1.25;
}
.quick-action-main{
  color:var(--soul);
  font-size:14px;
  font-weight:850;
}
.quick-action-detail{
  color:#c8d6e4;
  font-size:12px;
  line-height:1.38;
}
.quick-empty{
  color:var(--muted);
  padding:0 16px 16px;
  line-height:1.45;
}
.module-panel{
  padding-bottom:18px;
}
.module-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(5, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.module-summary-card{
  min-height:88px;
  padding:12px 13px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(176,108,255,.16);
}
.module-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.module-summary-value{
  display:block;
  color:var(--violet);
  font-size:18px;
  font-weight:950;
  margin:5px 0 3px;
  word-break:break-word;
}
.module-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.module-layout{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:1fr 1fr 1fr;
  gap:18px;
}
.module-block{
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(176,108,255,.075), transparent 40%);
}
.module-resources-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,211,110,.075), transparent 40%);
}
.module-evo-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(120,255,215,.075), transparent 40%);
}
.module-soul-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,79,154,.075), transparent 40%);
}
.module-card-grid{
  display:grid;
  gap:12px;
  padding:0 16px 16px;
}
.module-card{
  display:grid;
  gap:6px;
  padding:13px 14px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,255,255,.10);
}
.module-card-label{
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.module-card-title{
  color:#f4f8ff;
  font-size:16px;
  font-weight:900;
  line-height:1.25;
  word-break:break-word;
}
.module-card-main{
  color:var(--soul);
  font-size:14px;
  font-weight:850;
}
.module-card-detail{
  color:#c8d6e4;
  font-size:12px;
  line-height:1.38;
}
.module-empty{
  color:var(--muted);
  padding:0 16px 16px;
  line-height:1.45;
}
.span-12{grid-column:span 12}
.span-8{grid-column:span 8}
.span-7{grid-column:span 7}
.span-6{grid-column:span 6}
.span-5{grid-column:span 5}
.span-4{grid-column:span 4}
.info-two{display:grid; grid-template-columns:1fr 1fr; gap:18px}
.info-row{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:150px 1fr;
  gap:10px;
  padding:8px 0;
  border-bottom:1px dashed rgba(255,255,255,.085);
}
.info-row:last-child{border-bottom:none}
.dossier-panel{
  padding-bottom:18px;
}
.dossier-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(4, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.dossier-summary-card{
  min-height:92px;
  padding:13px 14px;
  border-radius:17px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.052), rgba(255,255,255,.022)),
    rgba(2,7,18,.45);
  border:1px solid rgba(255,255,255,.085);
}
.dossier-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.dossier-summary-value{
  display:block;
  color:#f4f8ff;
  font-size:16px;
  font-weight:900;
  margin:6px 0 4px;
  line-height:1.28;
  word-break:break-word;
}
.dossier-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.35;
}
.dossier-layout{
  display:grid;
  grid-template-columns:1.05fr 1.05fr .9fr;
  gap:18px;
}
.dossier-block{
  position:relative;
  z-index:1;
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.07), transparent 38%);
}
.survival-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.66), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,79,154,.075), transparent 38%);
}
.signature-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.66), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,211,110,.085), transparent 38%);
}
.dossier-content{
  padding:0 16px 14px;
}
.dossier-content .info-row{
  grid-template-columns:130px 1fr;
}
.signature-stack{
  padding:0 16px 16px;
  display:grid;
  gap:14px;
}
.mini-label{
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:800;
  margin-bottom:8px;
}
.chip-zone-mini{
  gap:7px;
}
.signature-date{
  display:grid;
  gap:6px;
  padding:12px 13px;
  border-radius:15px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,211,110,.14);
}
.label{color:var(--muted); font-weight:650}
.value{color:var(--text); font-weight:780}
.stats-grid{display:grid; grid-template-columns:repeat(6, 1fr); gap:12px}
.attributes-panel{
  padding-bottom:18px;
}
.attribute-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(5, minmax(0, 1fr));
  gap:12px;
  margin-bottom:15px;
}
.attribute-summary-card{
  min-height:88px;
  padding:12px 13px;
  border-radius:16px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.052), rgba(255,255,255,.022)),
    rgba(2,7,18,.45);
  border:1px solid rgba(39,233,255,.15);
}
.attribute-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.attribute-summary-value{
  display:block;
  color:var(--cyan2);
  font-size:21px;
  font-weight:950;
  margin:5px 0 3px;
}
.attribute-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.attribute-shell{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:3fr 2fr 1fr;
  gap:12px;
  margin-bottom:12px;
}
.attribute-group-label{
  padding:9px 12px;
  border-radius:14px;
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.15em;
  font-weight:850;
  background:rgba(255,255,255,.035);
  border:1px solid rgba(255,255,255,.06);
}
.attributes-grid{
  grid-template-columns:repeat(6, minmax(0, 1fr));
}
.attribute-card{
  text-align:left;
  padding:14px;
}
.stat-topline{
  display:flex;
  justify-content:space-between;
  align-items:center;
  gap:8px;
  margin-bottom:10px;
}
.stat-code{
  color:var(--amber);
  font-size:12px;
  letter-spacing:.12em;
  font-weight:900;
}
.stat-group{
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.10em;
}
.attribute-card .stat-name{
  font-size:15px;
  color:#f4f8ff;
  text-transform:none;
  letter-spacing:0;
  font-weight:850;
  margin-bottom:12px;
}
.stat-score-row{
  display:grid;
  grid-template-columns:1fr 1fr;
  gap:10px;
}
.stat-small-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  margin-bottom:4px;
}
.attribute-card .stat-score{
  font-size:30px;
  margin-top:0;
}
.attribute-card .stat-mod{
  font-size:27px;
  margin-top:0;
}
.attribute-str,.attribute-dex,.attribute-con{
  border-color:rgba(39,233,255,.26);
}
.attribute-int,.attribute-wis{
  border-color:rgba(176,108,255,.25);
}
.attribute-cha{
  border-color:rgba(255,79,154,.27);
}
.stat-card{
  position:relative;
  z-index:1;
  padding:15px 12px;
  border-radius:20px;
  text-align:center;
  background:
    linear-gradient(180deg, rgba(13,24,48,.92), rgba(5,12,26,.96)),
    radial-gradient(circle at 50% 0%, rgba(39,233,255,.12), transparent 58%);
  border:1px solid rgba(39,233,255,.26);
  box-shadow:inset 0 0 24px rgba(255,255,255,.026), 0 0 22px rgba(39,233,255,.045);
}
.stat-card::after{
  content:"";
  position:absolute;
  inset:8px;
  border:1px solid rgba(176,108,255,.12);
  border-radius:15px;
  pointer-events:none;
}
.stat-name{
  font-size:12px;
  color:var(--muted);
  text-transform:uppercase;
  letter-spacing:.09em;
}
.stat-score{
  font-size:35px;
  font-weight:950;
  margin-top:7px;
  color:#f7fbff;
}
.stat-mod{
  font-size:22px;
  color:var(--cyan2);
  font-weight:950;
  margin-top:2px;
}
.chips{display:flex; flex-wrap:wrap; gap:8px}
.chip{
  position:relative;
  z-index:1;
  display:inline-flex;
  align-items:center;
  gap:8px;
  padding:8px 12px;
  border-radius:999px;
  font-size:14px;
  font-weight:750;
  color:var(--text);
  background:linear-gradient(180deg, rgba(39,233,255,.10), rgba(176,108,255,.07));
  border:1px solid rgba(39,233,255,.25);
}
.chip::before{
  content:"✦";
  color:var(--amber);
  font-size:11px;
}
.empty-text,.empty-li,.empty-cell{color:var(--muted)}
.tables{display:grid; grid-template-columns:1.08fr .92fr; gap:16px}
.arsenal-panel{padding-bottom:18px}
.inventory-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(5, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.inventory-summary-card{
  min-height:92px;
  padding:13px 14px;
  border-radius:18px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.055), rgba(255,255,255,.025)),
    rgba(2,7,18,.46);
  border:1px solid rgba(255,211,110,.16);
}
.inventory-summary-label{
  display:block;
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.inventory-summary-value{
  display:block;
  color:var(--amber);
  font-size:23px;
  font-weight:950;
  margin:5px 0 3px;
}
.inventory-summary-detail{
  display:block;
  color:#dbe4ee;
  font-size:12px;
  line-height:1.35;
}
.arsenal-layout{
  display:grid;
  grid-template-columns:1fr;
  gap:18px;
}
.arsenal-weapons{
  min-height:auto;
}
.subhead{
  position:relative;
  z-index:1;
  margin:0;
  padding:14px 16px 10px;
  color:var(--amber);
  font-size:18px;
  letter-spacing:.02em;
}
.inventory-grid-wide{
  display:grid;
  grid-template-columns:minmax(0, 1.7fr) minmax(280px, .8fr);
  gap:18px;
  align-items:stretch;
}
.inventory-card{
  padding:0 0 12px;
  min-height:210px;
}
.inventory-card .inventory-list{
  padding:0 18px 6px 34px;
  margin-top:0;
}
.inventory-entry{
  margin-bottom:11px !important;
  line-height:1.36;
  padding-right:8px;
}
.inventory-list li::marker{
  color:var(--amber);
}
.arsenal-weapons table td:nth-child(4){
  min-width:260px;
}
.equipment-card{
  background:
    linear-gradient(180deg, rgba(5,13,28,.76), rgba(3,8,19,.82)),
    radial-gradient(circle at 96% 12%, rgba(39,233,255,.08), transparent 38%);
}
.magic-card{
  background:
    linear-gradient(180deg, rgba(5,13,28,.74), rgba(3,8,19,.82)),
    radial-gradient(circle at 90% 10%, rgba(255,79,154,.09), transparent 40%);
}
.spell-panel{
  padding-bottom:18px;
}
.spell-layout{
  display:grid;
  grid-template-columns:1fr;
  gap:18px;
}
.spell-dashboard-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(6, minmax(0, 1fr));
  gap:12px;
}
.spell-dashboard-card{
  min-height:90px;
  padding:13px 14px;
  border-radius:17px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.052), rgba(255,255,255,.022)),
    rgba(2,7,18,.45);
  border:1px solid rgba(176,108,255,.16);
}
.spell-dashboard-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.spell-dashboard-value{
  display:block;
  color:var(--violet);
  font-size:21px;
  font-weight:950;
  margin:5px 0 3px;
  word-break:break-word;
}
.spell-dashboard-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.spell-summary-grid{
  display:grid;
  grid-template-columns:repeat(4, minmax(140px, 1fr));
  gap:12px;
}
.spell-summary-card{
  position:relative;
  z-index:1;
  padding:14px 16px;
  border-radius:18px;
  background:
    linear-gradient(180deg, rgba(39,233,255,.10), rgba(176,108,255,.055)),
    rgba(2,7,18,.54);
  border:1px solid rgba(39,233,255,.20);
}
.spell-summary-label{
  display:block;
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.12em;
  margin-bottom:6px;
}
.spell-summary-value{
  display:block;
  color:var(--cyan2);
  font-size:22px;
  font-weight:900;
}
.spell-slots-wrap{
  position:relative;
  z-index:1;
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  background:
    linear-gradient(180deg, rgba(5,13,28,.62), rgba(3,8,19,.72)),
    radial-gradient(circle at 100% 0%, rgba(120,255,215,.09), transparent 38%);
  overflow:hidden;
}
.spell-slots-grid{
  display:flex;
  flex-wrap:wrap;
  gap:10px;
  padding:0 16px 16px;
}
.spell-slot-card{
  display:grid;
  gap:8px;
  min-width:160px;
  padding:11px 13px;
  border-radius:14px;
  background:rgba(255,255,255,.045);
  border:1px solid rgba(120,255,215,.18);
}
.slot-top{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:14px;
}
.slot-label{
  color:var(--muted);
  font-size:13px;
  font-weight:750;
}
.slot-value{
  color:var(--soul);
  font-size:17px;
  font-weight:950;
}
.slot-meter{
  height:7px;
  border-radius:999px;
  overflow:hidden;
  background:rgba(255,255,255,.075);
}
.slot-meter span{
  display:block;
  height:100%;
  border-radius:999px;
  background:linear-gradient(90deg, rgba(255,211,110,.82), rgba(255,79,154,.76));
}
.slot-caption{
  color:var(--muted);
  font-size:11px;
  letter-spacing:.05em;
}
.slot-empty{
  border-color:rgba(255,79,154,.28);
}
.slot-available{
  border-color:rgba(120,255,215,.20);
}
.spell-table-wrap table th:nth-child(6),
.spell-table-wrap table td:nth-child(6){
  min-width:260px;
}
.spell-group-row td{
  color:var(--amber);
  font-size:12px;
  text-transform:uppercase;
  letter-spacing:.14em;
  font-weight:900;
  background:rgba(255,211,110,.075) !important;
  border-top:1px solid rgba(255,211,110,.18);
  border-bottom:1px solid rgba(255,211,110,.10);
}
.prepared-pill{
  display:inline-flex;
  align-items:center;
  padding:5px 9px;
  border-radius:999px;
  font-size:12px;
  font-weight:850;
  border:1px solid rgba(255,255,255,.12);
  background:rgba(255,255,255,.045);
}
.prepared-yes{
  color:var(--soul);
  border-color:rgba(120,255,215,.24);
}
.prepared-no{
  color:var(--muted);
  border-color:rgba(255,255,255,.10);
}
.rules-panel{
  padding-bottom:18px;
}
.rules-layout{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:1fr 1fr;
  gap:18px;
}
.rules-block,.validation-block{
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.66), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.07), transparent 40%);
}
.validation-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.66), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(255,79,154,.075), transparent 40%);
}
.rules-grid,.validation-grid{
  display:grid;
  gap:12px;
  padding:0 16px 16px;
}
.rule-card{
  padding:13px 14px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(39,233,255,.14);
}
.rule-label{
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.rule-value{
  color:var(--soul);
  font-size:22px;
  font-weight:950;
  margin:4px 0 5px;
}
.rule-detail{
  color:#dbe4ee;
  line-height:1.42;
  font-size:13px;
}
.validation-summary-grid{
  display:grid;
  grid-template-columns:repeat(4, minmax(0, 1fr));
  gap:10px;
  padding:0 16px 14px;
}
.validation-summary-card{
  min-height:84px;
  padding:12px 13px;
  border-radius:15px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,255,255,.10);
}
.validation-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.validation-summary-value{
  display:block;
  color:#f4f8ff;
  font-size:20px;
  font-weight:950;
  margin:5px 0 3px;
}
.validation-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.validation-summary-error{border-color:rgba(255,79,154,.34)}
.validation-summary-warn{border-color:rgba(255,211,110,.34)}
.validation-summary-ok{border-color:rgba(120,255,215,.22)}
.validation-card{
  padding:13px 14px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,255,255,.10);
}
.validation-warn{
  border-color:rgba(255,211,110,.34);
}
.validation-error{
  border-color:rgba(255,79,154,.38);
}
.validation-top{
  display:flex;
  justify-content:space-between;
  gap:10px;
  margin-bottom:7px;
}
.validation-level{
  color:var(--amber);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:900;
}
.validation-error .validation-level{
  color:var(--pink);
}
.validation-category{
  color:var(--muted);
  font-size:11px;
  text-transform:uppercase;
  letter-spacing:.10em;
}
.validation-title{
  color:#f4f8ff;
  font-weight:850;
  margin-bottom:5px;
}
.validation-detail{
  color:#dbe4ee;
  line-height:1.42;
  font-size:13px;
}
.validation-clean{
  padding:16px;
  border-radius:16px;
  background:rgba(120,255,215,.055);
  border:1px solid rgba(120,255,215,.18);
}
.validation-clean-title{
  color:var(--soul);
  font-weight:900;
  margin-bottom:5px;
}
.validation-clean-detail{
  color:var(--muted);
  line-height:1.45;
}
.notes-panel{
  min-height:180px;
  padding-bottom:18px;
}
.notes-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(4, minmax(0, 1fr));
  gap:12px;
  margin-bottom:16px;
}
.notes-summary-card{
  min-height:86px;
  padding:12px 13px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(39,233,255,.14);
}
.notes-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.notes-summary-value{
  display:block;
  color:var(--cyan2);
  font-size:18px;
  font-weight:900;
  margin:5px 0 3px;
  word-break:break-word;
}
.notes-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.notes-log{
  position:relative;
  z-index:1;
  display:grid;
  gap:12px;
}
.note-entry{
  display:grid;
  grid-template-columns:90px 1fr;
  gap:14px;
  padding:14px 16px;
  border-radius:17px;
  background:
    linear-gradient(180deg, rgba(5,13,28,.68), rgba(3,8,19,.78)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.065), transparent 42%);
  border:1px solid rgba(39,233,255,.14);
}
.note-index{
  color:var(--amber);
  font-size:12px;
  letter-spacing:.13em;
  font-weight:900;
  text-transform:uppercase;
  padding-top:2px;
  display:flex;
  flex-direction:column;
  gap:7px;
}
.note-tag{
  display:inline-flex;
  align-self:flex-start;
  padding:5px 8px;
  border-radius:999px;
  color:#f4f8ff;
  background:rgba(255,255,255,.055);
  border:1px solid rgba(255,255,255,.12);
  letter-spacing:.08em;
  font-size:10px;
}
.note-alert{border-color:rgba(255,79,154,.28)}
.note-clue{border-color:rgba(39,233,255,.23)}
.note-contact{border-color:rgba(176,108,255,.25)}
.note-goal{border-color:rgba(120,255,215,.22)}
.note-debt{border-color:rgba(255,211,110,.28)}
.note-resource{border-color:rgba(120,255,215,.25)}
.note-content{
  color:#dbe4ee;
  line-height:1.62;
  white-space:pre-wrap;
}
.notes-empty{
  padding:18px 20px;
  min-height:110px;
  border-radius:17px;
  background:rgba(2,7,18,.54);
  border:1px dashed rgba(255,255,255,.13);
}
.note-empty-title{
  color:#f4f8ff;
  font-weight:850;
  margin-bottom:6px;
}
.note-empty-detail{
  color:var(--muted);
  line-height:1.55;
}
.table-wrap{
  position:relative;
  z-index:1;
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:rgba(2,7,18,.46);
}
table{width:100%; border-collapse:collapse}
th,td{padding:11px 12px; text-align:left; vertical-align:top}
th{
  font-size:12px;
  letter-spacing:.11em;
  text-transform:uppercase;
  color:var(--pink);
  background:rgba(255,255,255,.045);
}
td{color:#dfe9f4}
tr:nth-child(even) td{background:rgba(255,255,255,.018)}
tr + tr td{border-top:1px solid rgba(255,255,255,.05)}
.w-name,.spell-name{font-weight:850; color:#f4f8ff}
.notes-col{color:#bfd0df}
.list-grid{display:grid; grid-template-columns:1fr 1fr; gap:16px}
.feature-panel{
  padding-bottom:18px;
}
.feature-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(4, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.feature-summary-card{
  min-height:86px;
  padding:12px 13px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(176,108,255,.16);
}
.feature-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.feature-summary-value{
  display:block;
  color:var(--violet);
  font-size:21px;
  font-weight:950;
  margin:5px 0 3px;
}
.feature-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.feature-layout{
  display:grid;
  grid-template-columns:1fr 1fr;
  gap:18px;
}
.feature-block{
  position:relative;
  z-index:1;
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.62), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.075), transparent 38%);
}
.class-feature-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.62), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(255,79,154,.085), transparent 38%);
}
.feature-card-grid{
  display:grid;
  grid-template-columns:repeat(auto-fit, minmax(220px, 1fr));
  gap:12px;
  padding:0 16px 16px;
}
.feature-card{
  min-height:70px;
  padding:13px 14px;
  border-radius:16px;
  background:
    linear-gradient(180deg, rgba(255,255,255,.055), rgba(255,255,255,.025)),
    rgba(2,7,18,.42);
  border:1px solid rgba(39,233,255,.15);
}
.class-feature-block .feature-card{
  border-color:rgba(255,79,154,.16);
}
.feature-title{
  color:#f4f8ff;
  font-weight:850;
  line-height:1.28;
}
.feature-meta{
  display:flex;
  flex-wrap:wrap;
  gap:7px;
  margin-top:8px;
}
.feature-meta-pill{
  display:inline-flex;
  align-items:center;
  padding:5px 8px;
  border-radius:999px;
  color:var(--muted);
  font-size:11px;
  font-weight:800;
  letter-spacing:.04em;
  background:rgba(255,255,255,.045);
  border:1px solid rgba(255,255,255,.09);
}
.feature-card-racial{
  border-color:rgba(39,233,255,.18);
}
.feature-card-class{
  border-color:rgba(176,108,255,.20);
}
.feature-detail{
  margin-top:6px;
  color:var(--muted);
  font-size:13px;
  line-height:1.42;
}
.feature-empty{
  padding:0 16px 16px;
  color:var(--muted);
}
.proficiency-panel{
  padding-bottom:18px;
}
.proficiency-summary-grid{
  position:relative;
  z-index:1;
  display:grid;
  grid-template-columns:repeat(5, minmax(0, 1fr));
  gap:12px;
  margin-bottom:18px;
}
.proficiency-summary-card{
  min-height:86px;
  padding:12px 13px;
  border-radius:16px;
  background:rgba(255,255,255,.04);
  border:1px solid rgba(255,255,255,.09);
}
.proficiency-summary-label{
  display:block;
  color:var(--muted);
  font-size:10px;
  text-transform:uppercase;
  letter-spacing:.12em;
  font-weight:850;
}
.proficiency-summary-value{
  display:block;
  color:var(--soul);
  font-size:21px;
  font-weight:950;
  margin:5px 0 3px;
}
.proficiency-summary-detail{
  display:block;
  color:var(--muted);
  font-size:12px;
  line-height:1.32;
}
.proficiency-layout{
  display:grid;
  grid-template-columns:.95fr 1.25fr .95fr .95fr;
  gap:18px;
}
.proficiency-block{
  position:relative;
  z-index:1;
  border:1px solid rgba(255,255,255,.07);
  border-radius:19px;
  overflow:hidden;
  background:
    linear-gradient(180deg, rgba(5,13,28,.62), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(39,233,255,.07), transparent 38%);
}
.skills-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(255,79,154,.075), transparent 38%);
}
.saves-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(255,211,110,.08), transparent 38%);
}
.tools-block{
  background:
    linear-gradient(180deg, rgba(5,13,28,.64), rgba(3,8,19,.76)),
    radial-gradient(circle at 100% 0%, rgba(120,255,215,.07), transparent 38%);
}
.chip-zone{
  padding:0 16px 16px;
}
.proficiency-block .chip{
  margin-bottom:2px;
}
ul.clean{margin:0; padding-left:18px}
ul.clean li{margin:0 0 8px; color:#dfe8f2}
.footer{
  margin-top:22px;
  text-align:center;
  color:var(--muted);
  font-size:13px;
}
@media (max-width: 1100px){
  .hero{grid-template-columns:1fr}
  .main-grid{grid-template-columns:1fr}
  .span-8,.span-7,.span-6,.span-5,.span-4,.span-12{grid-column:span 1}
  .stats-grid,.attributes-grid{grid-template-columns:repeat(3, 1fr)}
  .status-grid,.inventory-summary-grid,.validation-summary-grid,.notes-summary-grid,.feature-summary-grid,.attribute-summary-grid,.proficiency-summary-grid,.dossier-summary-grid,.spell-dashboard-grid,.quick-reference-grid,.module-summary-grid,.compact-focus-grid{grid-template-columns:repeat(2, 1fr)}
  .attribute-shell{grid-template-columns:1fr}
  .tables,.info-two,.list-grid,.inventory-grid-wide,.spell-summary-grid,.feature-layout,.proficiency-layout,.dossier-layout,.rules-layout,.quick-layout,.module-layout,.compact-layout{grid-template-columns:1fr}
}
@media (max-width: 760px){
  body{font-size:15px}
  .sheet{padding:18px 14px 28px}
  .brand-title{font-size:42px}
  .profile-name{font-size:32px}
  .stats-grid,.attributes-grid,.status-grid,.inventory-summary-grid,.validation-summary-grid,.notes-summary-grid,.feature-summary-grid,.attribute-summary-grid,.proficiency-summary-grid,.dossier-summary-grid,.spell-dashboard-grid,.quick-reference-grid,.module-summary-grid,.compact-focus-grid{grid-template-columns:1fr}
  .quick-nav a{font-size:12px;padding:8px 10px}
  .hero-tag-row{gap:6px}
  .table-mode-note{align-items:flex-start; flex-direction:column; gap:6px}
  .info-row{grid-template-columns:1fr}
  .note-entry{grid-template-columns:1fr}
}
@media print{
  body{background:#05070f !important}
  body::before{opacity:.10}
  .sheet{max-width:none;padding:12px}
  .quick-nav{display:none}
  .panel,.hero,.status-card,.feature-card,.rule-card,.validation-card,.note-entry,.compact-block,.compact-focus-card,.table-mode-note{break-inside:avoid}
  .panel{box-shadow:none; backdrop-filter:none}
  .hero{box-shadow:none; min-height:auto}
  .brand-title{font-size:46px}
  #resumen{page-break-after:auto}
  .compact-layout{grid-template-columns:repeat(2, 1fr)}
  .compact-focus-grid{grid-template-columns:repeat(4, 1fr)}
  .table-mode-note{margin-bottom:10px}
  table{break-inside:auto}
  tr{break-inside:avoid}
}
"""
        css = css.replace("__CRYSTALPUNK_BG_URI__", html_background_uri)

        html = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{esc(name)} - Crystalpunk Sheet</title>
  <style>{css}</style>
</head>
<body>
  <main class="sheet">
    <section class="hero">
      <div>
        <div class="brand-kicker">Soul-crystal dossier // Crystalpunk export</div>
        <div class="brand-title">CRYSTALPUNK</div>
        <div class="brand-sub">Hoja de personaje · megaciudad nocturna · magia cibernética</div>
        <div class="hero-identity-line">{esc(identity_line)}</div>
        <div class="hero-tag-row">{hero_tags_html}</div>
        <div class="brand-flavor">{esc(background_desc)}</div>
      </div>
      <aside class="profile-card">
        <div>
          <div class="profile-name">{esc(name)}</div>
          <div class="profile-handle">{esc(handle)}</div>
        </div>
        <div class="profile-grid profile-grid-large">
          <div class="profile-stat"><span class="k">Campaña</span><span class="v">{esc(campaign_name)}</span></div>
          <div class="profile-stat"><span class="k">Nivel</span><span class="v">{esc(level)}</span></div>
          <div class="profile-stat"><span class="k">Linaje</span><span class="v">{esc(state.get('race') or '—')}</span></div>
          <div class="profile-stat"><span class="k">Clase</span><span class="v">{esc(state.get('char_class') or '—')}</span></div>
          <div class="profile-stat"><span class="k">PV</span><span class="v">{esc(hp)}</span></div>
          <div class="profile-stat"><span class="k">CA</span><span class="v">{esc(armor_class)}</span></div>
        </div>
      </aside>
    </section>

    <nav class="quick-nav" aria-label="Navegación rápida de la ficha">
      <a href="#resumen">Resumen</a>
      <a href="#estado">Estado</a>
      <a href="#acciones">Acciones</a>
      <a href="#dossier">Dossier</a>
      <a href="#atributos">Atributos</a>
      <a href="#competencias">Competencias</a>
      <a href="#rasgos">Rasgos</a>
      <a href="#modulo">Módulo</a>
      <a href="#inventario">Inventario</a>
      <a href="#hechiceria">Hechicería</a>
      <a href="#reglas">Reglas</a>
      <a href="#notas">Notas</a>
    </nav>

    <section class="main-grid">
      <article id="resumen" class="panel span-12 compact-panel">
        <h2>Resumen compacto de mesa</h2>
        <div class="section-note">Vista resumida para consulta rápida o impresión sin recorrer toda la ficha.</div>

        <div class="table-mode-note">
          <span class="table-mode-kicker">Modo mesa</span>
          <span class="table-mode-text">Usa esta primera sección para abrir la ficha durante partida. El resto del documento queda como detalle extendido.</span>
        </div>

        <div class="compact-focus-grid">{compact_focus_html}</div>

        <div class="compact-layout">
          <section class="compact-block">
            <h3 class="subhead">Identidad</h3>
            <div class="compact-table">{compact_identity_html}</div>
          </section>

          <section class="compact-block">
            <h3 class="subhead">Combate</h3>
            <div class="compact-table">{compact_combat_html}</div>
          </section>

          <section class="compact-block">
            <h3 class="subhead">Magia</h3>
            <div class="compact-table">{compact_magic_html}</div>
          </section>

          <section class="compact-block">
            <h3 class="subhead">Recursos</h3>
            <div class="compact-table">{compact_resources_html}</div>
          </section>
        </div>
      </article>

      <article id="estado" class="panel span-12 status-panel">
        <h2>Estado operativo</h2>
        <div class="section-note">Resumen de combate, supervivencia y recursos para consulta rápida.</div>
        <div class="status-grid">{operational_status_html}</div>
      </article>

      <article id="acciones" class="panel span-12 quick-panel">
        <h2>Acciones rápidas de mesa</h2>
        <div class="section-note">Referencias rápidas para combate, conjuros y recursos sin recorrer toda la ficha.</div>

        <div class="quick-reference-grid">{quick_reference_html}</div>

        <div class="quick-layout">
          <section class="quick-block quick-weapons-block">
            <h3 class="subhead">Ataques físicos</h3>
            <div class="quick-card-grid">{quick_weapons_html}</div>
          </section>

          <section class="quick-block quick-spells-block">
            <h3 class="subhead">Conjuros destacados</h3>
            <div class="quick-card-grid">{quick_spells_html}</div>
          </section>

          <section class="quick-block quick-resources-block">
            <h3 class="subhead">Recursos de clase</h3>
            <div class="quick-card-grid">{quick_resources_html}</div>
          </section>
        </div>
      </article>

      <article id="dossier" class="panel span-12 dossier-panel">
        <h2>Identidad // Dossier operativo</h2>
        <div class="section-note">Resumen inicial separado en identidad, combate y firma de exportación.</div>

        <div class="dossier-summary-grid">{dossier_summary_html}</div>

        <div class="dossier-layout">
          <section class="dossier-block identity-block">
            <h3 class="subhead">Identidad</h3>
            <div class="dossier-content">{overview_left}</div>
          </section>

          <section class="dossier-block survival-block">
            <h3 class="subhead">Combate y supervivencia</h3>
            <div class="dossier-content">{overview_right}</div>
          </section>

          <section class="dossier-block signature-block">
            <h3 class="subhead">Firma arcana</h3>
            <div class="signature-stack">
              <div>
                <div class="mini-label">Linaje / Clase</div>
                <div class="chips chip-zone-mini">{render_tags([state.get('race'), state.get('subrace'), state.get('char_class'), state.get('subclass')], 'Sin identidad definida')}</div>
              </div>
              <div>
                <div class="mini-label">Trasfondo</div>
                <div class="chips chip-zone-mini">{render_tags([state.get('background')], 'Sin trasfondo')}</div>
              </div>
              <div class="signature-date">
                <span class="label">Fecha exportación</span>
                <span class="value">{esc(exported_at)}</span>
              </div>
            </div>
          </section>
        </div>
      </article>

      <article id="atributos" class="panel span-12 attributes-panel">
        <h2>Atributos // Núcleo</h2>
        <div class="section-note">Puntuaciones base, modificadores y afinidad funcional del personaje.</div>

        <div class="attribute-summary-grid">{attribute_summary_html}</div>

        <div class="attribute-shell">
          <div class="attribute-group-label">Cuerpo</div>
          <div class="attribute-group-label">Mente</div>
          <div class="attribute-group-label">Presencia</div>
        </div>

        <div class="stats-grid attributes-grid">{stats_html}</div>
      </article>

      <article id="competencias" class="panel span-12 proficiency-panel">
        <h2>Competencias</h2>
        <div class="section-note">Idiomas, habilidades, herramientas y salvaciones separados para lectura rápida.</div>

        <div class="proficiency-summary-grid">{proficiency_summary_html}</div>

        <div class="proficiency-layout">
          <section class="proficiency-block languages-block">
            <h3 class="subhead">Idiomas</h3>
            <div class="chips chip-zone">{render_tags(languages, 'Sin idiomas')}</div>
          </section>

          <section class="proficiency-block skills-block">
            <h3 class="subhead">Habilidades competentes</h3>
            <div class="chips chip-zone">{render_tags(proficient_skills, 'Sin habilidades competentes')}</div>
          </section>

          <section class="proficiency-block tools-block">
            <h3 class="subhead">Herramientas</h3>
            <div class="chips chip-zone">{render_tags(tools, 'Sin herramientas')}</div>
          </section>

          <section class="proficiency-block saves-block">
            <h3 class="subhead">Salvaciones</h3>
            <div class="chips chip-zone">{render_tags(proficient_saves, 'Sin salvaciones')}</div>
          </section>
        </div>
      </article>

      <article id="rasgos" class="panel span-12 feature-panel">
        <h2>Rasgos y módulos activos</h2>
        <div class="section-note">Rasgos raciales y rasgos de clase separados como módulos para evitar listas apretadas.</div>

        <div class="feature-summary-grid">{render_features_summary()}</div>

        <div class="feature-layout">
          <section class="feature-block race-feature-block">
            <h3 class="subhead">Rasgos raciales</h3>
            <div class="feature-card-grid">{render_feature_cards(race_traits, 'Sin rasgos raciales visibles')}</div>
          </section>

          <section class="feature-block class-feature-block">
            <h3 class="subhead">Rasgos de clase</h3>
            <div class="feature-card-grid">{render_feature_cards(class_features, 'Sin rasgos de clase activos')}</div>
          </section>
        </div>
      </article>

      <article id="modulo" class="panel span-12 module-panel">
        <h2>Módulo de clase</h2>
        <div class="section-note">Resumen exportado de recursos y módulos especiales activos en la ficha.</div>

        <div class="module-summary-grid">{module_summary_html}</div>

        <div class="module-layout">
          <section class="module-block module-resources-block">
            <h3 class="subhead">Recursos de clase</h3>
            <div class="module-card-grid">{module_resources_html}</div>
          </section>

          <section class="module-block module-evo-block">
            <h3 class="subhead">Evolutionist</h3>
            <div class="module-card-grid">{evo_html}</div>
          </section>

          <section class="module-block module-soul-block">
            <h3 class="subhead">Soulshaper</h3>
            <div class="module-card-grid">{soul_html}</div>
          </section>
        </div>
      </article>

      <article id="inventario" class="panel span-12 arsenal-panel">
        <h2>Arsenal e inventario</h2>
        <div class="section-note">Armas, equipo de campo e ítems mágicos separados para lectura limpia.</div>

        <div class="inventory-summary-grid">{inventory_summary_html}</div>

        <div class="arsenal-layout">
          <div class="table-wrap arsenal-weapons">
            <h3 class="subhead">Armas equipadas</h3>
            <table>
              <thead><tr><th>Arma</th><th>Ataque</th><th>Daño</th><th>Notas</th></tr></thead>
              <tbody>{weapons_html}</tbody>
            </table>
          </div>

          <div class="inventory-grid-wide">
            <div class="table-wrap inventory-card equipment-card">
              <h3 class="subhead">Equipo</h3>
              <ul class="clean inventory-list">{render_list(equipment_items, 'Inventario vacío', 'inventory-entry')}</ul>
            </div>
            <div class="table-wrap inventory-card magic-card">
              <h3 class="subhead">Ítems mágicos</h3>
              <ul class="clean inventory-list magic-list">{render_list(magic_items, 'Sin ítems mágicos', 'inventory-entry')}</ul>
            </div>
          </div>
        </div>
      </article>

      <article id="hechiceria" class="panel span-12 spell-panel">
        <h2>Hechicería // Registro</h2>
        <div class="section-note">Registro arcano traducido y separado por datos de combate, slots y conjuros.</div>

        <div class="spell-layout">
          <div class="spell-dashboard-grid">{spell_dashboard_html}</div>

          <div class="spell-summary-grid">
            <div class="spell-summary-card">
              <span class="spell-summary-label">Atributo</span>
              <span class="spell-summary-value">{esc(ABILITIES.get(spell_ability_key, spell_ability_key))}</span>
            </div>
            <div class="spell-summary-card">
              <span class="spell-summary-label">CD conjuro</span>
              <span class="spell-summary-value">{esc(spell_dc)}</span>
            </div>
            <div class="spell-summary-card">
              <span class="spell-summary-label">Ataque conjuro</span>
              <span class="spell-summary-value">{esc(spell_attack)}</span>
            </div>
            <div class="spell-summary-card">
              <span class="spell-summary-label">CD alma</span>
              <span class="spell-summary-value">{esc(soul_dc)}</span>
            </div>
          </div>

          <div class="spell-slots-wrap">
            <h3 class="subhead">Slots disponibles</h3>
            <div class="spell-slots-grid">{spell_slots_html}</div>
          </div>

          <div class="table-wrap spell-table-wrap">
            <h3 class="subhead">Conjuros registrados</h3>
            <table>
              <thead><tr><th>Hechizo</th><th>Nivel</th><th>Escuela</th><th>Estado</th><th>Origen</th><th>Detalle</th></tr></thead>
              <tbody>{spells_html}</tbody>
            </table>
          </div>
        </div>
      </article>

      <article id="reglas" class="panel span-12 rules-panel">
        <h2>Reglas rápidas y validación</h2>
        <div class="section-note">Recordatorios de sistema y alertas relevantes antes de llevar la ficha a mesa.</div>

        <div class="rules-layout">
          <section class="rules-block">
            <h3 class="subhead">Reglas rápidas</h3>
            <div class="rules-grid">{render_rule_cards()}</div>
          </section>

          <section class="validation-block">
            <h3 class="subhead">Validación</h3>
            <div class="validation-summary-grid">{render_validation_summary()}</div>
            <div class="validation-grid">{render_validation_cards()}</div>
          </section>
        </div>
      </article>

      <article id="notas" class="panel span-12 notes-panel">
        <h2>Notas de campo</h2>
        <div class="section-note">Bitácora del personaje para pistas, objetivos, heridas narrativas y eventos de campaña.</div>
        <div class="notes-summary-grid">{render_notes_summary(notes_text)}</div>
        <div class="notes-log">{render_notes_log(notes_text)}</div>
      </article>
    </section>

    <div class="footer">Crystalpunk v44.3 local candidate · exportado {esc(exported_at)}</div>
  </main>
</body>
</html>"""
        return html

    def export_campaign_slug():
        return slugify_filename(campaign_tf.value or "default", fallback="default").replace(".json", "")

    def external_url(url):
        """Convierte /downloads/... en URL completa si PUBLIC_BASE_URL está configurado."""
        base_url = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
        if base_url and url.startswith("/"):
            return f"{base_url}{url}"
        return url

    def copy_export_to_assets(export_path: Path, kind: str):
        campaign = export_campaign_slug()
        asset_dir = ASSETS_DOWNLOAD_DIR / kind / campaign
        asset_dir.mkdir(parents=True, exist_ok=True)
        asset_path = asset_dir / export_path.name
        asset_path.write_bytes(export_path.read_bytes())
        return f"/downloads/{kind}/{campaign}/{export_path.name}", asset_path

    def launch_export_url(url):
        # En algunos navegadores el popup automático puede bloquearse.
        # Por eso además se muestra un enlace/botón clickeable.
        url = external_url(url)
        try:
            page.launch_url(url, web_window_name="_blank")
        except TypeError:
            try:
                page.launch_url(url)
            except Exception:
                pass
        except Exception:
            pass

    def update_export_link(url, label="archivo"):
        full_url = external_url(url)
        try:
            export_link_md.value = (
                f"**Archivo generado ({label})**\n\n"
                f"[Intentar abrir desde enlace Markdown]({full_url})"
            )
            export_url_text.value = f"URL directa para copiar y pegar:\n{full_url}"
        except Exception:
            pass

    def finish_export(kind_label, kind, export_path: Path):
        url, asset_path = copy_export_to_assets(export_path, kind)
        export_download_state["url"] = url
        export_download_state["path"] = str(export_path)
        export_download_state["kind"] = kind

        try:
            pdf_download_status.value = f"Último archivo generado: {kind_label}\nBackup: {export_path}\nEnlace web: {url}"
            pdf_open_btn.visible = True
            pdf_open_btn.content = "Intentar abrir último archivo"
            update_export_link(url, kind_label)
        except Exception:
            pass

        launch_export_url(url)
        page.snack_bar = ft.SnackBar(ft.Text(f"{kind_label} generado. Si no se abrió, usa 'Intentar abrir último archivo'."))
        page.snack_bar.open = True
        page.update()

    def export_character_html(_=None):
        """Exporta la nueva hoja HTML temática v21."""
        update_state_from_controls()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = campaign_export_dir() / f"{character_export_stem()}_{timestamp}.html"
        path.write_text(character_html(), encoding="utf-8")
        finish_export("HTML", "html", path)

    def export_character_readonly(_=None):
        """Exporta una ficha estática para consulta."""
        update_state_from_controls()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = campaign_export_dir() / f"{character_export_stem()}_{timestamp}_consulta.html"
        try:
            path.write_text(readonly_character_html(state), encoding="utf-8")
        except (OSError, ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(f"No se pudo exportar: {exc}"))
            page.snack_bar.open = True
            page.update()
            return
        finish_export("Ficha solo lectura HTML", "html", path)

    def export_character_md(_=None):
        md = character_markdown()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = campaign_export_dir() / f"{character_export_stem()}_{timestamp}.md"
        path.write_text(md, encoding="utf-8")
        finish_export("Markdown", "md", path)

    def export_character_txt(_=None):
        md = character_markdown()
        txt = re.sub(r"[*#`_>~-]", "", md)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = campaign_export_dir() / f"{character_export_stem()}_{timestamp}.txt"
        path.write_text(txt, encoding="utf-8")
        finish_export("TXT", "txt", path)

    def clean_pdf_text(value):
        text = str(value if value is not None else "")
        # Evita caracteres que a veces se ven mal en fuentes PDF básicas.
        replacements = {
            "—": "-",
            "–": "-",
            "“": '"',
            "”": '"',
            "‘": "'",
            "’": "'",
            "\u200b": "",
        }
        for old_char, new_char in replacements.items():
            text = text.replace(old_char, new_char)
        return text

    def pdf_para(value, style):
        return Paragraph(html_lib.escape(clean_pdf_text(value)).replace("\n", "<br/>"), style)

    def pdf_table(rows, col_widths=None, header=True):
        if not rows:
            rows = [["-"]]
            header = False

        table_data = [
            [
                pdf_para(
                    cell,
                    pdf_styles["TableHeader" if header and r == 0 else "TableCell"]
                )
                for cell in row
            ]
            for r, row in enumerate(rows)
        ]

        table = Table(
            table_data,
            colWidths=col_widths,
            hAlign="LEFT",
            repeatRows=1 if header else 0,
            spaceBefore=2,
            spaceAfter=8,
        )

        style_cmds = [
            # Card look
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFFFF")),
            ("BOX", (0, 0), (-1, -1), 0.55, colors.HexColor("#D8E2FF")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),

            # Soft spacing
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),

            # Row separation without spreadsheet grid
            ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#E5EBFF")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFF")]),
        ]

        if header:
            style_cmds.extend([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF0FF")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#24336A")),
                ("LINEBELOW", (0, 0), (-1, 0), 0.9, colors.HexColor("#9DB2EF")),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
            ])

        table.setStyle(TableStyle(style_cmds))
        return table

    def pdf_kv_cards(items, columns=2):
        """Muestra pares etiqueta/valor como tarjetas, no como tabla de grilla."""
        if not items:
            items = [("-", "-")]

        rows = []
        row = []
        for label, value in items:
            cell = pdf_para(
                f"<font color='#60708F' size='7'>{html_lib.escape(clean_pdf_text(label)).upper()}</font><br/>"
                f"<b>{html_lib.escape(clean_pdf_text(value))}</b>",
                pdf_styles["CardCell"],
            )
            row.append(cell)
            if len(row) == columns:
                rows.append(row)
                row = []
        if row:
            while len(row) < columns:
                row.append(pdf_para("", pdf_styles["CardCell"]))
            rows.append(row)

        usable_width = A4[0] - (3.5 * cm)
        gap = 0.25 * cm
        col_width = (usable_width - gap * (columns - 1)) / columns
        table = Table(rows, colWidths=[col_width] * columns, hAlign="LEFT", spaceBefore=2, spaceAfter=8)
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFFFF")),
            ("BOX", (0, 0), (-1, -1), 0.55, colors.HexColor("#D7E2FF")),
            ("INNERGRID", (0, 0), (-1, -1), gap, colors.white),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        return table

    def pdf_list_cards(items, title_key="name"):
        """Lista elementos como tarjetas verticales, sin apariencia de Excel."""
        if not items:
            items = [{"title": "-", "lines": ["-"]}]
        rows = []
        for item in items:
            title = item.get("title") or item.get(title_key) or "-"
            lines = item.get("lines", [])
            body = f"<b>{html_lib.escape(clean_pdf_text(title))}</b>"
            if lines:
                body += "<br/>" + "<br/>".join(
                    f"<font color='#374151'>{html_lib.escape(clean_pdf_text(x))}</font>"
                    for x in lines if clean_pdf_text(x)
                )
            rows.append([pdf_para(body, pdf_styles["ListCard"])])

        table = Table(rows, colWidths=[A4[0] - (3.5 * cm)], hAlign="LEFT", spaceBefore=2, spaceAfter=8)
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFFFF")),
            ("BOX", (0, 0), (-1, -1), 0.55, colors.HexColor("#D7E2FF")),
            ("INNERGRID", (0, 0), (-1, -1), 0.22 * cm, colors.white),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFF")]),
        ]))
        return table

    def pdf_page_decor(canvas, doc):
        canvas.saveState()

        # Fondo opcional para el PDF. Si existe APP_DIR/fondo.png, se usa en todas las páginas.
        try:
            if "_pdf_bg_reader" in globals() and globals()["_pdf_bg_reader"] is not None:
                canvas.drawImage(
                    globals()["_pdf_bg_reader"],
                    0,
                    0,
                    width=A4[0],
                    height=A4[1],
                    preserveAspectRatio=False,
                    mask="auto",
                )
        except Exception:
            pass

        # Encabezado sutil
        canvas.setStrokeColor(colors.HexColor("#A9B8E8"))
        canvas.setLineWidth(0.6)
        canvas.line(1.45 * cm, A4[1] - 1.05 * cm, A4[0] - 1.45 * cm, A4[1] - 1.05 * cm)

        # Pie de página
        canvas.setStrokeColor(colors.HexColor("#C7D2FE"))
        canvas.setLineWidth(0.4)
        canvas.line(1.45 * cm, 1.55 * cm, A4[0] - 1.45 * cm, 1.55 * cm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        canvas.drawString(1.55 * cm, 1.0 * cm, "Crystalpunk Character Sheet")
        canvas.drawRightString(A4[0] - 1.55 * cm, 1.0 * cm, f"Página {doc.page}")
        canvas.restoreState()

    def build_character_pdf(path: Path):
        """
        Exportación PDF v15:
        1) Genera una hoja HTML A4 con plantilla visual y CSS.
        2) Convierte el HTML a PDF usando Chromium/Playwright si está disponible.
        3) Si no existe Playwright/Chromium, deja un error claro con instalación.
        """
        update_state_from_controls()
        refresh_all()

        level = safe_int(str(state.get("level", 1)), 1)
        abilities = state.get("abilities", {})
        name = state.get("name") or "Personaje sin nombre"
        handle = state.get("handle") or "Sin handle"
        exported_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        campaign_name = campaign_tf.value or "default"

        selected_race = get_selected(races, race_dd.value) or {}
        selected_subrace = get_selected(selected_race.get("subraces", []), subrace_dd.value) or {}
        selected_class = get_selected(classes, class_dd.value) or {}
        class_features = active_features_for_selected_class() or []

        template_candidates = [
            APP_DIR / "plantilla_pdf.png",
            APP_DIR / "sheet_template.png",
            APP_DIR / "fondo.png",
        ]
        template_path = None
        for candidate in template_candidates:
            if candidate.exists():
                template_path = candidate
                break
        if template_path is None:
            raise RuntimeError("No existe plantilla_pdf.png ni fondo.png en la carpeta del proyecto.")

        def esc(value):
            return html_lib.escape(clean_pdf_text(value))

        def join_lines(values):
            return "<br>".join(esc(v) for v in values if clean_pdf_text(v))

        def stat_value(key, default=10):
            score = safe_int(str(abilities.get(key, default)), default)
            return score, fmt_mod(ability_modifier(score))

        # Datos preparados
        race_line = esc(state.get("race") or "-")
        if state.get("subrace"):
            race_line += f" <span class='muted'>/ {esc(state.get('subrace'))}</span>"

        class_line = esc(state.get("char_class") or "-")
        if state.get("subclass"):
            class_line += f" <span class='muted'>/ {esc(state.get('subclass'))}</span>"

        prof_saves = [ABILITIES.get(x, x) for x in state.get("proficient_saves", [])]
        prof_skills = list(state.get("proficient_skills", []) or [])
        skill_items = []
        if prof_saves:
            skill_items.append("TS: " + ", ".join(prof_saves))
        skill_items.extend(prof_skills)

        weapons = state.get("weapons", []) or []
        weapon_rows = []
        for w in weapons[:6]:
            ability = w.get("ability", "dex")
            mod = ability_modifier(safe_int(str(abilities.get(ability, 10)), 10))
            atk = mod + (proficiency_bonus(level) if w.get("proficient", True) else 0)
            weapon_rows.append({
                "name": w.get("name", "-"),
                "bonus": fmt_mod(atk),
                "damage": f"{w.get('damage', '—')} {fmt_mod(mod)}",
                "notes": w.get("notes", "—") or "—",
            })

        equipment = state.get("equipment", []) or []
        equipment_items = [f"{item.get('qty', 1)}x {item.get('name', '-')}" for item in equipment[:12]]

        spell_cd = spell_save_dc_text.value.replace("CD: ", "")
        spell_atk = spell_attack_text.value.replace("Ataque: ", "")
        spells = state.get("spells", []) or []
        spell_rows = []
        for sp in spells[:8]:
            lvl = "C" if safe_int(str(sp.get("level", 0)), 0) == 0 else str(sp.get("level", 0))
            cd_atk = spell_atk if lvl == "C" else spell_cd
            spell_rows.append({
                "name": sp.get("name", "-"),
                "level": lvl,
                "cdatk": cd_atk or "—",
                "detail": sp.get("duration") or sp.get("school") or "—",
            })

        race_traits = []
        for trait in selected_race.get("traits", []) or []:
            race_traits.append(str(trait))
        for trait in selected_subrace.get("traits", []) or []:
            race_traits.append(str(trait))
        feature_names = [str(f.get("name", "")) for f in class_features if f.get("name")]
        traits = (race_traits[:4] + feature_names[:4])[:8]

        attrs = {}
        for key in ["str", "dex", "con", "int", "wis", "cha"]:
            attrs[key] = stat_value(key)

        armor_class = state.get("armor_class", 10)
        hp = f"{state.get('current_hp', 0)}/{state.get('max_hp', 0)}"
        temp_hp = state.get("temp_hp", 0)
        speed = state.get("speed", 30)
        initiative = fmt_mod(ability_modifier(safe_int(str(abilities.get("dex", 10)), 10)))
        prof_bonus = fmt_mod(proficiency_bonus(level))
        hit_die = selected_class.get("hit_die") or "—"

        # HTML temporal junto al PDF exportado para conversión.
        # La imagen se incrusta en base64 para que el HTML funcione también al abrirlo desde el enlace web.
        html_path = path.with_suffix(".html")
        try:
            template_ext = template_path.suffix.lower().replace(".", "")
            if template_ext in ["jpg", "jpeg"]:
                template_mime = "image/jpeg"
            else:
                template_mime = "image/png"
            template_b64 = base64.b64encode(template_path.read_bytes()).decode("ascii")
            template_uri = f"data:{template_mime};base64,{template_b64}"
        except Exception:
            template_uri = template_path.resolve().as_uri()

        def li(items, empty="—"):
            if not items:
                return f"<li>{esc(empty)}</li>"
            return "".join(f"<li>{esc(x)}</li>" for x in items)

        weapon_html = ""
        if weapon_rows:
            for w in weapon_rows:
                weapon_html += (
                    "<tr>"
                    f"<td>{esc(w['name'])}</td>"
                    f"<td>{esc(w['bonus'])}</td>"
                    f"<td>{esc(w['damage'])}</td>"
                    f"<td>{esc(w['notes'])}</td>"
                    "</tr>"
                )
        else:
            weapon_html = "<tr><td colspan='4'>Sin armas registradas.</td></tr>"

        spell_html = ""
        if spell_rows:
            for sp in spell_rows:
                spell_html += (
                    "<tr>"
                    f"<td>{esc(sp['name'])}</td>"
                    f"<td>{esc(sp['level'])}</td>"
                    f"<td>{esc(sp['cdatk'])}</td>"
                    f"<td>{esc(sp['detail'])}</td>"
                    "</tr>"
                )
        else:
            spell_html = "<tr><td colspan='4'>Sin hechizos registrados.</td></tr>"

        notes_text = state.get("notes") or f"Exportado: {exported_at}"

        html = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Ficha {esc(name)}</title>
<style>
@page {{
  size: A4;
  margin: 0;
}}
* {{
  box-sizing: border-box;
}}
html, body {{
  margin: 0;
  padding: 0;
  width: 210mm;
  min-height: 297mm;
  background: #f8f7ff;
}}
body {{
  font-family: "Trebuchet MS", "Segoe UI", Arial, sans-serif;
  color: #182044;
}}
.sheet {{
  position: relative;
  width: 210mm;
  height: 297mm;
  overflow: hidden;
  background-image: url("{template_uri}");
  background-size: 210mm 297mm;
  background-repeat: no-repeat;
  background-position: center;
}}
.title {{
  position: absolute;
  left: 62mm;
  top: 17.5mm;
  width: 86mm;
  text-align: center;
  font-family: Georgia, "Times New Roman", serif;
  font-weight: 800;
  font-size: 21pt;
  letter-spacing: .5px;
  color: #253070;
  text-shadow:
    0 1px 0 rgba(255,255,255,.95),
    0 0 7px rgba(255,255,255,.95),
    0 0 3px rgba(70,70,150,.25);
}}
.subtitle {{
  position: absolute;
  left: 64mm;
  top: 31mm;
  width: 82mm;
  text-align: center;
  font-size: 8.5pt;
  font-weight: 700;
  color: #3e4c86;
  text-shadow: 0 1px 0 rgba(255,255,255,.9);
}}
.kv {{
  display: grid;
  grid-template-columns: 21mm 1fr;
  row-gap: 4.3mm;
  align-items: baseline;
}}
.label {{
  font-size: 6.8pt;
  font-weight: 900;
  color: #354078;
  text-transform: uppercase;
  letter-spacing: .3px;
}}
.value {{
  font-size: 8.4pt;
  font-weight: 800;
  color: #141a3b;
  line-height: 1.15;
}}
.muted {{
  color: #4d5a94;
  font-weight: 700;
}}
.identity {{
  position: absolute;
  left: 23mm;
  top: 58.8mm;
  width: 51mm;
  height: 48mm;
  padding: 2mm 1mm;
}}
.portrait {{
  position: absolute;
  left: 85mm;
  top: 74mm;
  width: 39mm;
  height: 31mm;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  color: #293579;
  font-family: Georgia, "Times New Roman", serif;
  font-weight: 800;
  font-size: 13pt;
  line-height: 1.25;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.combat-stat {{
  position: absolute;
  width: 12mm;
  height: 10mm;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #151a43;
  font-size: 12pt;
  font-weight: 900;
  text-align: center;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.ca {{ left: 140.8mm; top: 60.2mm; }}
.hp {{ left: 161.1mm; top: 60.2mm; }}
.temp {{ left: 181.6mm; top: 60.2mm; }}
.vel {{ left: 140.8mm; top: 79.8mm; }}
.ini {{ left: 161.1mm; top: 79.8mm; }}
.bonus {{ left: 181.6mm; top: 79.8mm; }}
.hitdie {{
  position: absolute;
  left: 144mm;
  top: 96.7mm;
  width: 48mm;
  text-align: center;
  color: #1a2251;
  font-size: 8pt;
  font-weight: 900;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.attr {{
  position: absolute;
  width: 15mm;
  height: 14mm;
  text-align: center;
  color: #182044;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.attr .score {{
  font-size: 16pt;
  font-weight: 950;
  line-height: 1;
}}
.attr .mod {{
  margin-top: 1mm;
  font-size: 8.5pt;
  font-weight: 900;
  color: #303a79;
}}
.fue {{ left: 25.5mm; top: 138.8mm; }}
.des {{ left: 56mm; top: 138.8mm; }}
.con {{ left: 86.5mm; top: 138.8mm; }}
.int {{ left: 117mm; top: 138.8mm; }}
.sab {{ left: 147.5mm; top: 138.8mm; }}
.car {{ left: 178mm; top: 138.8mm; }}
.skills {{
  position: absolute;
  left: 18mm;
  top: 170mm;
  width: 106mm;
  height: 48mm;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  column-gap: 2mm;
  row-gap: 1mm;
  padding: 2mm 2mm;
  color: #19214a;
  font-size: 7.4pt;
  font-weight: 750;
  line-height: 1.18;
  text-shadow: 0 1px 0 rgba(255,255,255,.95), 0 0 5px #fff;
}}
.skills ul,
.inventory ul,
.traits ul {{
  margin: 0;
  padding-left: 3mm;
}}
.skills li,
.inventory li,
.traits li {{
  margin-bottom: 1.2mm;
}}
.weapons {{
  position: absolute;
  left: 132mm;
  top: 170mm;
  width: 61mm;
  height: 50mm;
  padding: 11mm 2.5mm 2mm 2.5mm;
  color: #161d48;
  text-shadow: 0 1px 0 #fff;
}}
table {{
  width: 100%;
  border-collapse: collapse;
}}
td {{
  font-size: 6.9pt;
  line-height: 1.1;
  font-weight: 760;
  color: #151b43;
  padding: 1.1mm .6mm;
  vertical-align: top;
}}
td:nth-child(2),
td:nth-child(3) {{
  text-align: center;
  white-space: nowrap;
}}
.inventory {{
  position: absolute;
  left: 19mm;
  top: 232mm;
  width: 49mm;
  height: 48mm;
  padding: 2mm 2mm;
  color: #151b43;
  font-size: 7.6pt;
  font-weight: 750;
  line-height: 1.22;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.spells {{
  position: absolute;
  left: 80mm;
  top: 233mm;
  width: 54mm;
  height: 47mm;
  padding: 9.5mm 2mm 2mm 2mm;
  color: #151b43;
  text-shadow: 0 1px 0 #fff;
}}
.spells td {{
  font-size: 6.5pt;
  padding: 1mm .4mm;
}}
.traits {{
  position: absolute;
  left: 143mm;
  top: 232mm;
  width: 49mm;
  height: 30mm;
  padding: 2mm 2mm;
  font-size: 7.2pt;
  font-weight: 760;
  line-height: 1.15;
  color: #151b43;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.notes {{
  position: absolute;
  left: 143mm;
  top: 266.5mm;
  width: 49mm;
  height: 18mm;
  padding: 2mm 2mm;
  font-size: 7.2pt;
  font-weight: 750;
  color: #151b43;
  line-height: 1.15;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
}}
.footer {{
  position: absolute;
  right: 8mm;
  bottom: 5mm;
  color: #4d568c;
  font-size: 6pt;
  font-weight: 700;
}}
.detail-page {{
  page-break-before: always;
}}
.detail-box {{
  position: absolute;
  left: 19mm;
  top: 45mm;
  width: 172mm;
  height: 225mm;
  padding: 4mm 5mm;
  color: #151b43;
  font-size: 9pt;
  line-height: 1.25;
  font-weight: 750;
  text-shadow: 0 1px 0 #fff, 0 0 5px #fff;
  column-count: 2;
  column-gap: 10mm;
}}
.detail-box h2 {{
  break-after: avoid;
  color: #253070;
  font-family: Georgia, "Times New Roman", serif;
  font-size: 15pt;
  margin: 0 0 3mm 0;
}}
.detail-box ul {{
  margin-top: 0;
  padding-left: 5mm;
}}
</style>
</head>
<body>
<section class="sheet">
  <div class="title">{esc(name)}</div>
  <div class="subtitle">{esc(handle)} • {esc(campaign_name)} • Nivel {esc(level)}</div>

  <div class="identity kv">
    <div class="label">Handle</div><div class="value">{esc(handle)}</div>
    <div class="label">Raza</div><div class="value">{race_line}</div>
    <div class="label">Clase</div><div class="value">{class_line}</div>
    <div class="label">Origen</div><div class="value">{esc(state.get("background") or "-")}</div>
    <div class="label">Campaña</div><div class="value">{esc(campaign_name)}</div>
  </div>

  <div class="portrait">{race_line}<br>{class_line}<br>Nivel {esc(level)}</div>

  <div class="combat-stat ca">{esc(armor_class)}</div>
  <div class="combat-stat hp">{esc(hp)}</div>
  <div class="combat-stat temp">{esc(temp_hp)}</div>
  <div class="combat-stat vel">{esc(speed)}</div>
  <div class="combat-stat ini">{esc(initiative)}</div>
  <div class="combat-stat bonus">{esc(prof_bonus)}</div>
  <div class="hitdie">dado de golpe: {esc(hit_die)}</div>

  <div class="attr fue"><div class="score">{esc(attrs["str"][0])}</div><div class="mod">{esc(attrs["str"][1])}</div></div>
  <div class="attr des"><div class="score">{esc(attrs["dex"][0])}</div><div class="mod">{esc(attrs["dex"][1])}</div></div>
  <div class="attr con"><div class="score">{esc(attrs["con"][0])}</div><div class="mod">{esc(attrs["con"][1])}</div></div>
  <div class="attr int"><div class="score">{esc(attrs["int"][0])}</div><div class="mod">{esc(attrs["int"][1])}</div></div>
  <div class="attr sab"><div class="score">{esc(attrs["wis"][0])}</div><div class="mod">{esc(attrs["wis"][1])}</div></div>
  <div class="attr car"><div class="score">{esc(attrs["cha"][0])}</div><div class="mod">{esc(attrs["cha"][1])}</div></div>

  <div class="skills">
    <ul>{li(skill_items[:4], "Sin competencias")}</ul>
    <ul>{li(skill_items[4:8], "")}</ul>
    <ul>{li(skill_items[8:12], "")}</ul>
  </div>

  <div class="weapons">
    <table>{weapon_html}</table>
  </div>

  <div class="inventory">
    <ul>{li(equipment_items, "Inventario vacío")}</ul>
  </div>

  <div class="spells">
    <table>{spell_html}</table>
  </div>

  <div class="traits">
    <ul>{li(traits, "Sin rasgos destacados")}</ul>
  </div>

  <div class="notes">{esc(notes_text)}</div>
  <div class="footer">Exportado: {esc(exported_at)}</div>
</section>
"""

        overflow_needed = len(equipment) > 12 or len(spells) > 8 or len(weapons) > 6
        if overflow_needed:
            extra_equipment = [f"{it.get('qty', 1)}x {it.get('name', '-')}" for it in equipment[12:50]]
            extra_spells = []
            for sp in spells[8:50]:
                lvl = "Cantrip" if safe_int(str(sp.get("level", 0)), 0) == 0 else f"Nv.{sp.get('level', 0)}"
                extra_spells.append(f"{sp.get('name', '-')} ({lvl})")
            extra_weapons = [f"{w.get('name', '-')} — {w.get('damage', '—')}" for w in weapons[6:30]]
            resources = state.get("class_resources", {}) or {}
            extra_resources = [f"{k}: {v.get('current')}/{v.get('max')} ({v.get('reset', '-')})" for k, v in resources.items()]
            html += f"""
<section class="sheet detail-page">
  <div class="title">{esc(name)}</div>
  <div class="subtitle">Detalle adicional</div>
  <div class="detail-box">
    <h2>Inventario adicional</h2>
    <ul>{li(extra_equipment, "—")}</ul>
    <h2>Hechizos adicionales</h2>
    <ul>{li(extra_spells, "—")}</ul>
    <h2>Armas adicionales y recursos</h2>
    <ul>{li(extra_weapons + extra_resources, "—")}</ul>
  </div>
  <div class="footer">Exportado: {esc(exported_at)}</div>
</section>
"""

        html += "</body></html>"
        html_path.write_text(html, encoding="utf-8")

        # Conversión con Playwright/Chromium.
        try:
            from playwright.sync_api import sync_playwright
        except Exception as ex:
            raise RuntimeError(
                "Falta Playwright para convertir HTML a PDF. Ejecuta en el servidor: "
                "source .venv/bin/activate && pip install playwright && python -m playwright install chromium"
            ) from ex

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page_obj = browser.new_page(viewport={"width": 1240, "height": 1754}, device_scale_factor=2)
                page_obj.goto(html_path.resolve().as_uri(), wait_until="networkidle")
                page_obj.pdf(
                    path=str(path),
                    format="A4",
                    print_background=True,
                    margin={"top": "0mm", "right": "0mm", "bottom": "0mm", "left": "0mm"},
                    prefer_css_page_size=True,
                )
                browser.close()
        except Exception as ex:
            raise RuntimeError(
                "No se pudo convertir el HTML a PDF con Chromium. Prueba ejecutar: "
                "python -m playwright install chromium"
            ) from ex

    def open_last_pdf(_=None):
        url = export_download_state.get("url", "")
        if not url:
            page.snack_bar = ft.SnackBar(ft.Text("Primero genera un archivo exportado."))
            page.snack_bar.open = True
            page.update()
            return
        launch_export_url(url)
        page.snack_bar = ft.SnackBar(ft.Text(f"Archivo disponible en: {external_url(url)}"))
        page.snack_bar.open = True
        page.update()

    def export_character_pdf(_=None):
        update_state_from_controls()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        campaign = slugify_filename(campaign_tf.value or "default", fallback="default").replace(".json", "")
        filename = f"{character_export_stem()}_{timestamp}.pdf"

        export_pdf_dir = EXPORT_DIR / campaign / "pdf"
        asset_pdf_dir = ASSETS_DOWNLOAD_DIR / "pdf" / campaign
        export_pdf_dir.mkdir(parents=True, exist_ok=True)
        asset_pdf_dir.mkdir(parents=True, exist_ok=True)

        export_path = export_pdf_dir / filename
        asset_path = asset_pdf_dir / filename

        try:
            build_character_pdf(export_path)
            asset_path.write_bytes(export_path.read_bytes())

            # Si build_character_pdf generó un HTML temporal, dejar también una copia descargable.
            generated_html = export_path.with_suffix(".html")
            if generated_html.exists():
                html_asset_dir = ASSETS_DOWNLOAD_DIR / "html_from_pdf" / campaign
                html_asset_dir.mkdir(parents=True, exist_ok=True)
                (html_asset_dir / generated_html.name).write_bytes(generated_html.read_bytes())
        except Exception as ex:
            page.snack_bar = ft.SnackBar(ft.Text(f"No se pudo generar PDF: {ex}"))
            page.snack_bar.open = True
            page.update()
            return

        url = f"/downloads/pdf/{campaign}/{filename}"
        export_download_state["url"] = url
        export_download_state["path"] = str(export_path)
        export_download_state["kind"] = "pdf"

        pdf_download_status.value = f"Último archivo generado: PDF\nBackup: exports/{campaign}/pdf/{filename}\nEnlace web: {url}"
        pdf_open_btn.visible = True
        pdf_open_btn.content = "Intentar abrir último archivo"
        update_export_link(url, "PDF")

        launch_export_url(url)

        page.snack_bar = ft.SnackBar(ft.Text("PDF generado. Si no se abrió, usa 'Intentar abrir último archivo'."))
        page.snack_bar.open = True
        page.update()

    def refresh_character_selector(_=None):
        campaign = campaign_dir().name
        entries = []
        seen = set()

        # Primero muestra personajes guardados en MySQL/RDS, si está activado.
        if db_enabled():
            try:
                for row in db_list_characters(campaign):
                    filename = row.get("filename") or ""
                    if not filename:
                        continue
                    seen.add(filename)
                    label_name = row.get("character_name") or filename.replace("_", " ").replace(".json", "").title()
                    cls = row.get("character_class") or ""
                    lvl = row.get("level") or ""
                    suffix = f" — {cls} Nv.{lvl}" if cls or lvl else ""
                    entries.append({
                        "filename": filename,
                        "label": f"{label_name}{suffix} [DB]",
                        "source": "db",
                    })
            except Exception as ex:
                entries.append({
                    "filename": "",
                    "label": f"DB no disponible: {ex}",
                    "source": "error",
                })

        # También muestra backups locales que no estén en DB.
        for p in list_character_files():
            if p.name in seen:
                continue
            entries.append({
                "filename": p.name,
                "label": f"{p.stem.replace('_', ' ').title()} [local]",
                "source": "file",
            })

        character_select_dd.options = [
            dd_option(e["filename"], e["label"])
            for e in entries
            if e.get("filename")
        ]

        current = character_file_tf.value
        if current and not current.endswith(".json"):
            current = slugify_filename(current)

        filenames = [e["filename"] for e in entries if e.get("filename")]
        if current in filenames:
            character_select_dd.value = current
        elif filenames:
            character_select_dd.value = filenames[0]
        else:
            character_select_dd.value = None
        return entries

    def on_character_select(_=None):
        if character_select_dd.value:
            character_file_tf.value = character_select_dd.value
            # Al seleccionar un personaje guardado, lo cargamos de inmediato.
            # Así no se exporta por accidente la hoja vacía o el personaje anterior.
            try:
                load_character()
                return
            except Exception as ex:
                page.snack_bar = ft.SnackBar(ft.Text(f"No se pudo cargar automáticamente: {ex}"))
                page.snack_bar.open = True
        page.update()

    def save_character(_=None):
        update_state_from_controls()
        path = current_character_path()
        campaign = campaign_dir().name
        character_file_tf.value = path.name
        state["_meta"] = {
            "app": "Crystalpunk Character Sheet",
            "schema": "save_load_v3_mysql_optional",
            "schema_version": 1,
            "campaign": campaign,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "storage": "mysql+local_backup" if db_enabled() else "local_files",
        }

        # Escritura atomica con retencion de hasta cinco versiones anteriores.
        ensure_campaign(CAMPAIGNS_DIR, campaign)
        state.update(migrate_character(state))
        try:
            previous = read_character_json(path) if path.exists() else None
            record_change(state, previous, source="guardado")
            write_character_json(path, state, keep_backups=5)
        except (OSError, ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(f"No se pudo guardar: {exc}"))
            page.snack_bar.open = True
            page.update()
            return

        message = f"Backup local guardado: characters/{campaign}/{path.name}"

        if db_enabled():
            try:
                db_save_character(campaign, path.name, state)
                message = f"Personaje guardado en MySQL/RDS y backup local: {campaign}/{path.name}"
            except Exception as ex:
                message = f"No se pudo guardar en MySQL/RDS ({ex}). Se guardó backup local: {campaign}/{path.name}"

        refresh_character_selector()
        page.snack_bar = ft.SnackBar(ft.Text(message))
        page.snack_bar.open = True
        page.update()

    def save_character_as(_=None):
        if not character_file_tf.value:
            character_file_tf.value = suggested_character_filename()
        save_character()

    def load_character(_=None):
        nonlocal state
        filename = character_select_dd.value or character_file_tf.value
        filename = slugify_filename(filename, fallback="personaje_actual")
        campaign = campaign_dir().name
        loaded = None
        source = ""

        if db_enabled():
            try:
                loaded = db_load_character(campaign, filename)
                if loaded:
                    source = "MySQL/RDS"
            except Exception as ex:
                page.snack_bar = ft.SnackBar(ft.Text(f"No se pudo leer desde MySQL/RDS ({ex}). Intentando backup local."))
                page.snack_bar.open = True

        if loaded is None:
            path = campaign_dir() / filename

            # Compatibilidad con la versión vieja.
            if not path.exists() and SAVE_FILE.exists():
                path = SAVE_FILE

            if not path.exists():
                page.snack_bar = ft.SnackBar(ft.Text("No hay personaje guardado para cargar en esta campaña."))
                page.snack_bar.open = True
                page.update()
                return

            loaded = read_character_json(path)
            source = "archivo local"
            filename = path.name

        try:
            loaded = migrate_character(loaded)
        except (ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(f"Ficha incompatible o dañada: {exc}"))
            page.snack_bar.open = True
            page.update()
            return
        state = deep_merge_defaults(loaded, default_character())
        character_file_tf.value = filename
        apply_state_to_controls()
        refresh_character_selector()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"Personaje cargado desde {source}: {filename}"))
        page.snack_bar.open = True
        page.update()

    def clear_character(_=None):
        nonlocal state
        previous_campaign = campaign_tf.value
        state = default_character()
        apply_state_to_controls()
        campaign_tf.value = previous_campaign
        character_file_tf.value = ""
        character_select_dd.value = None
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Hoja limpia. El próximo guardado usará el nombre nuevo del personaje."))
        page.snack_bar.open = True
        page.update()

    # Gestión local de personajes y respaldo. Nunca borrar sin confirmación escrita.
    def notify_character_storage(message):
        page.snack_bar = ft.SnackBar(ft.Text(str(message)))
        page.snack_bar.open = True
        page.update()

    def duplicate_selected_character(_=None):
        path = campaign_dir() / slugify_filename(
            character_select_dd.value or character_file_tf.value, fallback="personaje"
        )
        try:
            duplicated = duplicate_character(path)
        except (OSError, ValueError, TypeError) as exc:
            notify_character_storage(f"No se pudo duplicar: {exc}")
            return
        refresh_character_selector()
        notify_character_storage(f"Copia creada: {duplicated.name}")

    def trash_selected_character(_=None):
        if character_delete_confirmation_tf.value != "ELIMINAR":
            notify_character_storage("Para enviar a papelera escribe ELIMINAR y vuelve a pulsar.")
            return
        path = campaign_dir() / slugify_filename(
            character_select_dd.value or character_file_tf.value, fallback="personaje"
        )
        try:
            deleted = send_character_to_trash(path)
        except (OSError, ValueError) as exc:
            notify_character_storage(f"No se pudo retirar: {exc}")
            return
        character_delete_confirmation_tf.value = ""
        clear_character()
        refresh_character_selector()
        notify_character_storage(f"Ficha movida a _papelera/: {deleted.name}")

    def restore_character_backup(_=None):
        path = campaign_dir() / slugify_filename(
            character_select_dd.value or character_file_tf.value, fallback="personaje"
        )
        try:
            restore_latest_character_backup(path)
        except (OSError, ValueError, TypeError) as exc:
            notify_character_storage(f"No se pudo recuperar: {exc}")
            return
        character_select_dd.value = path.name
        load_character()
        notify_character_storage(f"Versión anterior restaurada: {path.name}")

    def export_selected_json(_=None):
        path = campaign_dir() / slugify_filename(
            character_select_dd.value or character_file_tf.value, fallback="personaje"
        )
        if not path.is_file():
            notify_character_storage("Guarda primero el personaje.")
            return
        try:
            exported = export_character_json(path, campaign_export_dir())
        except (OSError, ValueError, TypeError) as exc:
            notify_character_storage(f"No se pudo exportar JSON: {exc}")
            return
        notify_character_storage(f"JSON exportado en {exported}")

    def import_json_from_path(_=None):
        try:
            imported = import_character_json(character_import_path_tf.value or "", campaign_dir())
        except (OSError, ValueError, TypeError) as exc:
            notify_character_storage(f"No se pudo importar JSON: {exc}")
            return
        refresh_character_selector()
        character_select_dd.value = imported.name
        load_character()
        notify_character_storage(f"Ficha importada: {imported.name}")

    def export_campaign_archive(_=None):
        campaign = campaign_dir().name
        config = ensure_campaign(CAMPAIGNS_DIR, campaign)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        export_path = campaign_export_dir() / f"campana-{campaign}-{stamp}.zip"
        try:
            create_campaign_zip(campaign_dir(), config, export_path)
        except (OSError, ValueError, TypeError) as exc:
            notify_character_storage(f"No se pudo crear ZIP: {exc}")
            return
        notify_character_storage(f"Respaldo ZIP creado en {export_path}")

    def import_campaign_archive(_=None):
        desired = character_restore_name_tf.value or f"{campaign_tf.value or 'campana'}-restaurada"
        try:
            new_name = restore_campaign_zip(
                character_import_path_tf.value or "", CHAR_DIR, CAMPAIGNS_DIR, desired
            )
        except (OSError, ValueError, TypeError, KeyError) as exc:
            notify_character_storage(f"No se pudo restaurar el ZIP: {exc}")
            return
        campaign_tf.value = new_name
        refresh_character_selector()
        notify_character_storage(f"Campaña restaurada como {new_name}; no se sobrescribió la anterior.")

    # Save/Load v2 controls
    campaign_tf = ft.TextField(label="Campaña", value="default", width=190)
    character_select_dd = ft.Dropdown(label="Personajes guardados", options=[], width=260)
    character_file_tf = ft.TextField(label="Archivo", value="", width=260, hint_text="felipe_runner.json")
    character_import_path_tf = ft.TextField(
        label="Ruta local al JSON o ZIP de origen", value="", width=420,
        hint_text="C:/Users/.../ficha.json o /home/.../campana.zip",
    )
    character_restore_name_tf = ft.TextField(label="Nombre para campaña restaurada", width=260)
    character_delete_confirmation_tf = ft.TextField(
        label="Escribe ELIMINAR para mover una ficha a la papelera", width=360,
    )

    try:
        character_select_dd.on_select = on_character_select
    except Exception:
        pass
    try:
        character_select_dd.on_change = on_character_select
    except Exception:
        pass
    try:
        campaign_tf.on_change = lambda e: (refresh_character_selector(), page.update())
    except Exception:
        pass

    # Header
    header = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Text("CRYSTALPUNK", size=30, weight=ft.FontWeight.BOLD, color="#00E5FF"),
                                ft.Text("Hoja de personaje personalizada - MVP | Crystalpunk v44.3 local candidate", size=14, color="#FF3B7F"),
                            ],
                            spacing=0,
                        ),
                        ft.Container(expand=True),
                        ft.Button(content="Guardar", on_click=save_character),
                        ft.Button(content="Guardar como", on_click=save_character_as),
                        ft.Button(content="Exportar HTML", on_click=export_character_html),
                        ft.Button(content="Exportar PDF", on_click=export_character_pdf),
                        ft.Button(content="Cargar", on_click=load_character),
                        ft.Button(content="Limpiar hoja", on_click=clear_character),
                    ]
                ),
                ft.Row(
                    [
                        campaign_tf,
                        character_select_dd,
                        character_file_tf,
                        ft.Button(content="Actualizar lista", on_click=lambda e: (refresh_character_selector(), page.update())),
                    ],
                    wrap=True,
                ),
                ft.Row([
                    ft.Button(content="Duplicar", on_click=duplicate_selected_character),
                    ft.Button(content="Restaurar copia anterior", on_click=restore_character_backup),
                    ft.Button(content="Exportar JSON", on_click=export_selected_json),
                    ft.Button(content="Respaldar campaña ZIP", on_click=export_campaign_archive),
                ], wrap=True),
                ft.Row([
                    character_import_path_tf,
                    ft.Button(content="Importar JSON", on_click=import_json_from_path),
                    character_restore_name_tf,
                    ft.Button(content="Restaurar ZIP en nueva campaña", on_click=import_campaign_archive),
                ], wrap=True),
                ft.Row([
                    character_delete_confirmation_tf,
                    ft.Button(content="Mover ficha a papelera", on_click=trash_selected_character),
                ], wrap=True),
            ],
            spacing=10,
        ),
        padding=16,
        border_radius=16,
        bgcolor="#101522",
    )

    def darken_control_tree(control):
        """Best-effort dark styling for Flet Desktop widgets that may inherit gray OS surfaces."""
        try:
            if isinstance(control, ft.TextField):
                control.bgcolor = "#111827"
                control.color = "#E7EEF7"
                control.border_color = control.border_color or "#1E4558"
                control.focused_border_color = "#00E5FF"
                control.cursor_color = "#00E5FF"
            elif isinstance(control, ft.Dropdown):
                control.bgcolor = "#111827"
                control.color = "#E7EEF7"
                control.border_color = "#1E4558"
                control.focused_border_color = "#00E5FF"
            elif isinstance(control, ft.DataTable):
                control.bgcolor = "#0B1220"
                control.border_radius = 10
            elif isinstance(control, ft.Container):
                if control.bgcolor is None:
                    control.bgcolor = "#0B1020"
        except Exception:
            pass

        for attr in ["controls"]:
            try:
                children = getattr(control, attr, None)
                if children:
                    for child in children:
                        darken_control_tree(child)
            except Exception:
                pass
        try:
            child = getattr(control, "content", None)
            if child:
                darken_control_tree(child)
        except Exception:
            pass


    def panel(title, controls, expand=False):
        return ft.Container(
            content=ft.Column(
                [ft.Text(title, size=17, weight=ft.FontWeight.BOLD, color="#00E5FF")] + controls,
                spacing=8,
                scroll=ft.ScrollMode.AUTO if expand else None,
            ),
            padding=14,
            border_radius=14,
            bgcolor="#0B1020",
            expand=expand,
        )

    # Identity controls
    name_tf = ft.TextField(label="Nombre", border_color="#00E5FF")
    handle_tf = ft.TextField(label="Handle / apodo callejero", border_color="#FF3B7F")
    level_dd = ft.Dropdown(
        label="Nivel",
        options=[dd_option(str(i)) for i in range(1, 21)],
        value="1",
        width=130,
    )
    race_dd = ft.Dropdown(label="Raza", options=[dd_option(x) for x in option_names(races)], expand=True)
    subrace_dd = ft.Dropdown(label="Subraza / variante", options=[], expand=True, visible=False)
    class_dd = ft.Dropdown(label="Clase", options=[dd_option(x) for x in option_names(classes)], expand=True)
    subclass_dd = ft.Dropdown(label="Subclase", options=[], expand=True)
    background_dd = ft.Dropdown(label="Background", options=[dd_option(x) for x in option_names(backgrounds)], expand=True)

    pb_text = ft.Text("Bonus de competencia: +2", size=20, color="#FFFFFF")
    race_info = ft.Markdown("", selectable=True)
    class_info = ft.Markdown("", selectable=True)
    background_info = ft.Markdown("", selectable=True)

    # Sprint 2: Mesa, estado persistente en el JSON del personaje.
    tabletop_status = ft.Text("", selectable=True, color="#00E5FF")
    tabletop_dice_expression = ft.TextField(label="Dados", value="1d20", width=150)
    tabletop_roll_mode = ft.Dropdown(label="Tipo de tirada", width=170, value="normal", options=[
        dd_option("normal", "Normal"), dd_option("ventaja", "Ventaja"),
        dd_option("desventaja", "Desventaja"),
    ])
    tabletop_dice_result = ft.Text("—", selectable=True)
    tabletop_dice_history = ft.Column(spacing=4)
    tabletop_hp_amount = ft.TextField(label="PV para daño/curación", value="1", width=185)
    tabletop_condition = ft.Dropdown(label="Condición", width=185,
                                     options=[dd_option(x) for x in CONDITIONS])
    tabletop_conditions_list = ft.Column(spacing=4)
    tabletop_death_status = ft.Text("")
    tabletop_hit_dice_status = ft.Text("")
    tabletop_rest_confirm = ft.Checkbox(label="Confirmo cinco días en lugar seguro", value=False)
    tabletop_short_rest_status = ft.Text("")
    tabletop_gems_amount = ft.TextField(label="Gem pieces", value="1", width=140)
    tabletop_gems_note = ft.TextField(label="Concepto", width=220)
    tabletop_money_status = ft.Text("")
    tabletop_money_history = ft.Column(spacing=4)

    # Sprint 3: progresión en pasos. Previsualizar no modifica datos.
    progression_hp_method = ft.Dropdown(
        label="PV al subir", value="average", width=195,
        options=[dd_option("average", "Promedio + CON"),
                 dd_option("dice", "Resultado de dado + CON"),
                 dd_option("manual", "Incremento final manual")],
    )
    progression_hp_roll = ft.TextField(
        label="Tirada / incremento (si procede)", value="", width=240,
    )
    progression_preview_text = ft.Markdown(
        "Selecciona clase y pulsa «Vista previa» para subir un nivel.", selectable=True,
    )
    progression_confirm = ft.Checkbox(
        label="Confirmo aplicar el nivel y los PV mostrados", value=False,
    )
    progression_note_tf = ft.TextField(
        label="Registrar elección de rasgo, dote o hechizo (manual)", width=490,
    )
    progression_log_column = ft.Column(spacing=5)
    progression_preview = {"value": None}

    # Stats controls
    ability_fields = {}
    ability_mod_text = {}
    save_checks = {}
    for key, label in ABILITIES.items():
        ability_fields[key] = ft.TextField(label=label, value="10", width=130, text_align=ft.TextAlign.CENTER)
        ability_mod_text[key] = ft.Text("+0", size=24, weight=ft.FontWeight.BOLD, color="#00E5FF")
        save_checks[key] = ft.Checkbox(label=f"Salv. {label}", value=False)

    # Asistente de atributos. Es un borrador; jamás modifica la ficha al cambiar opciones.
    ability_method_dd = ft.Dropdown(
        label="Método de atributos",
        value="manual",
        width=280,
        options=[
            dd_option("manual", "Manual (valores actuales)"),
            dd_option("standard", "Arreglo estándar · 15, 14, 13, 12, 10, 8"),
            dd_option("dice", "Tiradas · 4d6, descartar el menor"),
        ],
    )
    ability_roll_button = ft.Button(content="Tirar seis veces (4d6)", visible=False)
    ability_apply_button = ft.Button(content="Aplicar valores a la ficha", visible=False)
    ability_generator_help = ft.Text(
        "Elige un método. Los resultados se asignan antes de aplicarlos al personaje.",
        size=12, color="#8EA3B0", selectable=True,
    )
    ability_generator_rolls = ft.Text("", size=12, color="#FFD36E", selectable=True)
    ability_generator_summary = ft.Text("", size=13, color="#00E5FF", selectable=True)
    ability_race_status = ft.Text("", size=12, color="#FFD36E", selectable=True)
    ability_pick_dd = {
        k: ft.Dropdown(label=label, width=155, visible=False, options=[])
        for k, label in ABILITIES.items()
    }
    ability_draft = {"rolls": [], "assignment": {k: i for i, k in enumerate(ABILITIES)}}

    ac_tf = ft.TextField(label="CA", value="10", width=110)
    armor_dd = ft.Dropdown(label="Armadura", options=[dd_option("", "Sin armadura")] + [dd_option(x["name"]) for x in armor_db if x.get("type") != "shield"], width=220)
    shield_dd = ft.Dropdown(label="Escudo", options=[dd_option("", "Sin escudo")] + [dd_option(x["name"]) for x in armor_db if x.get("type") == "shield"], width=180)
    armor_info = ft.Markdown("", selectable=True)
    speed_tf = ft.TextField(label="Velocidad", value="30", width=130)
    hp_max_tf = ft.TextField(label="PV Máx.", value="0", width=120)
    hp_current_tf = ft.TextField(label="PV Actuales", value="0", width=140)
    hp_temp_tf = ft.TextField(label="PV Temp.", value="0", width=120)
    initiative_text = ft.Text("Iniciativa: +0", size=18, color="#FFFFFF")

    # Skills
    skill_checks = {}
    skill_values = {}
    skill_rows = []
    for skill_name, ability in SKILLS:
        chk = ft.Checkbox(label=skill_name, value=False)
        val = ft.Text("+0", width=55, color="#00E5FF", weight=ft.FontWeight.BOLD)
        skill_checks[skill_name] = chk
        skill_values[skill_name] = val
        skill_rows.append(ft.Row([chk, ft.Text(ABILITIES[ability], width=100, color="#8EA3B0"), val], alignment=ft.MainAxisAlignment.SPACE_BETWEEN))

    # Asistente de habilidades: no altera la grilla manual ni deshabilita opciones.
    guided_skill_status = ft.Text(
        "Elige raza, clase y trasfondo para consultar las competencias documentadas.",
        size=12, color="#8EA3B0", selectable=True,
    )
    guided_skill_cards = ft.Column(spacing=6)

    # Weapons
    weapon_quick_dd = ft.Dropdown(label="Arma desde lista", options=[dd_option(x["name"]) for x in weapons_db], expand=True)
    weapon_name = ft.TextField(label="Arma", expand=True)
    weapon_ability = ft.Dropdown(
        label="Atributo",
        options=[dd_option(k, ABILITIES[k]) for k in ABILITIES],
        value="dex",
        width=160,
    )
    weapon_damage = ft.TextField(label="Daño base", hint_text="ej: 1d8", width=140)
    weapon_prof = ft.Checkbox(label="Competente", value=True)
    weapon_notes = ft.TextField(label="Propiedades / notas", width=520, bgcolor="#101827", color="#E7EEF7", border_color="#1E4558")
    weapons_table = ft.DataTable(
        columns=[
            ft.DataColumn(label=ft.Text("Arma")),
            ft.DataColumn(label=ft.Text("Ataque")),
            ft.DataColumn(label=ft.Text("Daño")),
            ft.DataColumn(label=ft.Text("Notas")),
        ],
        rows=[],
    )
    weapon_cards_list = ft.Column(expand=True, spacing=8, scroll=ft.ScrollMode.AUTO)
    weapon_catalog_search = ft.TextField(label="Buscar arma", width=240)
    weapon_catalog_list = ft.Column(expand=True, spacing=8, scroll=ft.ScrollMode.AUTO)
    weapon_catalog_status = ft.Text("Catálogo de armas: —", size=16, color="#00E5FF")

    # Equipment
    gear_name = ft.TextField(label="Equipo", expand=True)
    gear_qty = ft.TextField(label="Cant.", value="1", width=90)
    gear_notes = ft.TextField(label="Notas breves", width=520, bgcolor="#101827", color="#E7EEF7", border_color="#1E4558")
    gear_quick_dd = ft.Dropdown(label="Añadir desde lista", options=[dd_option(x["name"]) for x in gear_db], expand=True)
    equipment_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)

    # Equipment Automation v2 controls
    equipment_auto_info = ft.Markdown("", selectable=True)
    equipment_validation_info = ft.Markdown("", selectable=True)
    equipment_weapon_1_dd = ft.Dropdown(label="Arma inicial 1", options=[dd_option(x["name"]) for x in weapons_db], width=280)
    equipment_weapon_2_dd = ft.Dropdown(label="Arma inicial 2 / escudo", options=[dd_option("", "—")] + [dd_option(x["name"]) for x in weapons_db] + [dd_option("Tactical Shield")], width=280)
    equipment_focus_dd = ft.Dropdown(
        label="Foco / herramienta de caster",
        options=[dd_option("", "—")] + [dd_option(x["name"]) for x in gear_db if x.get("category") in ["focus", "holy focus", "instrument", "spellbook"]],
        width=300,
    )
    equipment_money_roll_tf = ft.TextField(label="Gem case", value="1d100 x 5 gp", width=180)
    equipment_pack_status = ft.Text("Gear packs: —", size=16, color="#00E5FF")
    equipment_armor_suggestion = ft.Text("Armadura sugerida: —", size=16, color="#00E5FF")

    # Spells
    spellcasting_ability = ft.Dropdown(
        label="Atributo de lanzamiento",
        options=[dd_option(k, ABILITIES[k]) for k in ABILITIES],
        value="cha",
        width=220,
    )
    spell_save_dc_text = ft.Text("CD: 10", size=20, color="#FFFFFF")
    spell_attack_text = ft.Text("Ataque: +2", size=20, color="#FFFFFF")
    spell_filter_class_dd = ft.Dropdown(
        label="Filtrar por clase",
        options=[dd_option("Todas")] + [dd_option(x) for x in ["Bard", "Cleric", "Druid", "Paladin", "Ranger", "Sorcerer", "Warlock", "Wizard", "Soulshaper"]],
        value="Todas",
        width=220,
    )
    spell_filter_level_dd = ft.Dropdown(
        label="Filtrar por nivel",
        options=[dd_option("Todos")] + [dd_option(str(i)) for i in range(0, 10)],
        value="Todos",
        width=160,
    )
    spell_dd = ft.Dropdown(label="Hechizo", options=[dd_option(s["name"]) for s in spells_db], expand=True)
    spell_level_dd = ft.Dropdown(label="Nivel", options=[dd_option(str(i)) for i in range(0, 10)], value="0", width=100)
    spell_info = ft.Markdown("", selectable=True)
    spell_selected_detail = ft.Markdown("Presiona **Ver** en un hechizo para mostrar aquí su detalle.", selectable=True)
    spells_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)

    # Spellcasting v2 controls
    spellcasting_auto_info = ft.Markdown("", selectable=True)
    spell_slots_list = ft.ListView(expand=True, spacing=4, height=300)
    spell_prepared_chk = ft.Checkbox(label="Preparado / activo", value=True)
    spell_source_dd = ft.Dropdown(
        label="Origen",
        options=[dd_option(x) for x in ["Manual", "Clase", "Background", "Discipline", "Racial", "Item"]],
        value="Manual",
        width=180,
    )
    spell_show_prepared_only = ft.Checkbox(label="Mostrar solo preparados", value=False)
    spell_slot_level_dd = ft.Dropdown(label="Slot", options=[dd_option(str(i)) for i in range(1, 10)], value="1", width=100)
    spell_slot_max_tf = ft.TextField(label="Máx.", value="1", width=90)
    spell_slots_status = ft.Text("Slots: —", size=16, color="#00E5FF")
    spell_known_status = ft.Text("Conjuros conocidos/preparados: —", size=16, color="#FF3B7F")
    spell_data_status = ft.Text(f"Hechizos cargados desde JSON: {len(spells_db)}", size=16, color="#00E5FF")
    spell_catalog_search = ft.TextField(label="Buscar hechizo", width=260)
    spell_catalog_list = ft.Column(expand=True, spacing=8, scroll=ft.ScrollMode.AUTO)

    notes_tf = ft.TextField(label="Notas / historia / contactos / deudas", multiline=True, min_lines=14, max_lines=20, expand=True)

    builder_summary = ft.Markdown("", selectable=True)
    builder_pending = ft.Markdown("", selectable=True)
    builder_status = ft.Text("Constructor listo.", size=16, color="#00E5FF")

    # Character Creation Flow v1 controls
    creation_step_title = ft.Text("Paso 1: Identidad", size=22, weight=ft.FontWeight.BOLD, color="#00E5FF")
    creation_step_info = ft.Markdown("", selectable=True)
    creation_checklist_info = ft.Markdown("", selectable=True)
    creation_progress_text = ft.Text("Progreso: 0/8", size=16, color="#FF3B7F")

    # Builder v2 controls
    builder_asi_ability_dd = ft.Dropdown(
        label="ASI manual",
        options=[dd_option(k, ABILITIES[k]) for k in ABILITIES],
        value="str",
        width=190,
    )
    builder_asi_amount_dd = ft.Dropdown(
        label="Bonif.",
        options=[dd_option("1", "+1"), dd_option("2", "+2")],
        value="1",
        width=100,
    )
    builder_skill_dd = ft.Dropdown(
        label="Skill a aplicar",
        options=[dd_option(name) for name, _ in SKILLS],
        width=260,
    )
    builder_language_dd = ft.Dropdown(
        label="Idioma",
        options=[dd_option(x) for x in [
            "Common", "Celestial", "Dwarvish", "Elvish", "Imperial", "Infernal", "Orcish", "Runic", "Wild",
            "Ancient", "Draconic", "Eternal", "Giant", "Gnomish", "Goblin", "Halfling", "Nomadic", "Primordial", "Sylvan"
        ]],
        width=220,
    )
    builder_language_custom = ft.TextField(label="Idioma personalizado", width=230)
    builder_tool_dd = ft.Dropdown(
        label="Herramienta",
        options=[dd_option(x) for x in [
            "Alchemist’s Supplies", "Armorer’s Supplies", "Artist’s Tools", "Chemist's Tools", "Runetech Tools",
            "Tinker’s Tools", "Cosmetics Kit", "Disguise Kit", "Performer’s Kit", "Poisoner’s Kit", "Thieves’ Tools",
            "Land vehicles", "Water vehicles", "Air vehicles"
        ]],
        width=260,
    )
    builder_tool_custom = ft.TextField(label="Herramienta personalizada", width=260)
    builder_optional_spell_dd = ft.Dropdown(
        label="Cantrip/hechizo opcional",
        options=[dd_option(s["name"]) for s in spells_db],
        width=300,
    )
    builder_choices_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)

    # Pending Choices v2 controls
    pending_actions_status = ft.Text("Pendientes accionables: —", size=16, color="#00E5FF")
    pending_actions_list = ft.Column(expand=True, spacing=8, scroll=ft.ScrollMode.AUTO)

    # Final Validation v1 controls
    validation_summary = ft.Markdown("", selectable=True)
    validation_next_actions = ft.Markdown("", selectable=True)
    validation_detail_md = ft.Markdown("", selectable=True)
    validation_list = ft.Column(expand=True, spacing=8, scroll=ft.ScrollMode.AUTO)
    validation_status = ft.Text("Validación: sin revisar", size=16, color="#00E5FF")
    validation_show_ok_chk = ft.Checkbox(label="Mostrar OK", value=False)

    # Class Automation v2 controls
    class_auto_info = ft.Markdown("", selectable=True)
    class_resources_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    class_resource_name = ft.TextField(label="Recurso manual", width=230)
    class_resource_current = ft.TextField(label="Actual", value="1", width=90)
    class_resource_max = ft.TextField(label="Máx.", value="1", width=90)
    class_resource_reset = ft.Dropdown(
        label="Recupera",
        options=[dd_option(x) for x in ["Short Rest", "Long Rest", "Manual", "Special"]],
        value="Long Rest",
        width=160,
    )
    class_feature_filter_dd = ft.Dropdown(
        label="Mostrar rasgos hasta nivel",
        options=[dd_option(str(i)) for i in range(1, 21)],
        value="1",
        width=180,
    )

    # Evolutionist Module v1 controls
    evo_info = ft.Markdown("", selectable=True)
    evo_aug_dd = ft.Dropdown(
        label="Augmentation",
        options=[dd_option(x["name"]) for x in evolutionist_db.get("augmentations", [])],
        width=230,
    )
    evo_upgrade_dd = ft.Dropdown(label="Upgrade elegible", options=[], width=320)
    evo_ignition_dd = ft.Dropdown(
        label="Ignite",
        options=[dd_option(x["name"]) for x in evolutionist_db.get("augmentations", [])],
        width=210,
    )
    evo_dual_ignition_chk = ft.Checkbox(label="Relentless / doble ignition", value=False)
    evo_aug_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    evo_dev_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    evo_active_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    evo_ignition_status = ft.Text("Ignition: inactiva", size=18, color="#00E5FF")
    evo_undying_status = ft.Text("Undying DC: 10", size=18, color="#FF3B7F")

    # Soulshaper Module v1 controls
    soul_info = ft.Markdown("", selectable=True)
    soul_aspect_dd = ft.Dropdown(label="Emotional Aspect", options=[dd_option(x["name"]) for x in soulshaper_db.get("aspects", [])], width=270)
    soul_second_aspect_dd = ft.Dropdown(label="Segundo Aspecto Nv.20", options=[dd_option("", "—")] + [dd_option(x["name"]) for x in soulshaper_db.get("aspects", [])], width=270)
    soul_damage_type_dd = ft.Dropdown(label="Daño Soul Surge", options=[dd_option(x) for x in ["force", "radiant", "necrotic"]], value="force", width=180)
    soul_path_dd = ft.Dropdown(label="Reaper / Guardian", options=[dd_option(x) for x in ["Reaper", "Guardian"]], value="Reaper", width=190)
    soul_surge_status = ft.Text("Soul Surge: —", size=18, color="#00E5FF")
    soul_spectral_status = ft.Text("Spectral Sight: —", size=18, color="#00E5FF")
    soul_meditation_status = ft.Text("Spiritual Meditation: —", size=18, color="#FF3B7F")
    soul_path_status = ft.Text("Reaper/Guardian: —", size=18, color="#FF3B7F")
    soul_discipline_info = ft.Markdown("", selectable=True)
    soul_resources_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)

    rules_info = ft.Markdown("", selectable=True)
    magic_slots_text = ft.Text("Magic Item Slots: 3", size=20, color="#FFFFFF")
    magic_items_summary = ft.Markdown("", selectable=True)
    magic_item_name = ft.TextField(label="Magic item", expand=True)
    magic_item_rarity = ft.Dropdown(label="Rareza", options=[dd_option(x) for x in ["Common", "Uncommon", "Rare", "Very Rare", "Legendary"]], value="Common", width=180)
    magic_item_attunement = ft.Checkbox(label="Requiere attunement", value=False)
    magic_items_list = ft.Column(expand=True, spacing=4, scroll=ft.ScrollMode.AUTO)
    magic_item_charges_input = ft.TextField(label="Cargas máximas (opcional)", width=200)
    magic_item_awaken_input = ft.Checkbox(label="Despertar inmediatamente", value=True)
    magic_item_ritual_confirmation = ft.Checkbox(
        label="Confirmo descanso largo y ritual de recarga", value=False)
    magic_item_warnings = ft.Text("", size=12, color="#FFD36E")
    rule_toggle_controls = {
        key: ft.Checkbox(label={
            "crystalpunk_rests": "Descansos extendidos Crystalpunk",
            "crystalpunk_magic_item_slots": "Espacios mágicos Crystalpunk",
            "edge_die": "Edge Die (regla opcional)",
            "resurrection_optional": "Resurrección y alma cercenada",
            "blaze_of_glory": "Blaze of Glory (opcional)",
        }[key], value=enabled)
        for key, enabled in CAMPAIGN_DEFAULTS.items()
    }
    campaign_rules_status = ft.Text("", size=12, color="#8EA3B0")

    # Dark wrappers to avoid GTK/Flet light-gray surfaces in large empty areas
    weapon_cards_box = ft.Container(content=weapon_cards_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)
    weapon_catalog_box = ft.Container(content=weapon_catalog_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)
    equipment_list_box = ft.Container(content=equipment_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)
    spell_catalog_box = ft.Container(content=spell_catalog_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)
    spells_list_box = ft.Container(content=spells_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)
    validation_list_box = ft.Container(content=validation_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)
    magic_items_list_box = ft.Container(content=magic_items_list, bgcolor="#080D18", border_radius=10, padding=8, expand=True)

    revivals_tf = ft.TextField(label="Revives previos", value="0", width=160)
    severed_penalty_tf = ft.TextField(label="Penalización extra DC", value="0", width=180)
    severed_dc_text = ft.Text("Severed Soul DC: 10", size=20, color="#FF3B7F")
    edge_roll_tf = ft.TextField(label="Tirada base", value="10", width=140)
    edge_has_chk = ft.Checkbox(label="Tienes edge", value=False)
    edge_enemy_chk = ft.Checkbox(label="El rival tiene edge", value=False)
    edge_result = ft.Text("Resultado base: 10.", size=18, color="#00E5FF")

    def safe_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def ability_generator_pool():
        if ability_method_dd.value == "standard":
            return list(STANDARD_ARRAY)
        if ability_method_dd.value == "dice" and is_valid_rolls(ability_draft["rolls"]):
            return [item["total"] for item in ability_draft["rolls"]]
        return []

    def refresh_ability_generator():
        method = ability_method_dd.value or "manual"
        pool = ability_generator_pool()
        ability_roll_button.visible = method == "dice"
        ability_apply_button.visible = bool(pool)
        for key, control in ability_pick_dd.items():
            control.visible = bool(pool)
            control.options = [dd_option(str(i), f"Valor {i+1}: {value}") for i, value in enumerate(pool)]
            control.value = str(ability_draft["assignment"][key]) if pool else None

        if method == "dice":
            if pool:
                ability_generator_rolls.value = " | ".join(
                    f"#{i+1}: ({', '.join(map(str, x['dice']))}) → {x['total']}"
                    for i, x in enumerate(ability_draft["rolls"])
                )
                ability_generator_help.value = (
                    "Cada valor se obtiene tirando 4d6 y descartando el menor. "
                    "Los valores repetidos se identifican por número de tirada."
                )
            else:
                ability_generator_rolls.value = "Pulsa «Tirar seis veces» para generar los atributos."
                ability_generator_help.value = "Las tiradas aún no se han generado."
        elif method == "standard":
            ability_generator_rolls.value = "Arreglo estándar: 15, 14, 13, 12, 10, 8."
            ability_generator_help.value = "Cada valor debe usarse una vez. Elegir uno ya ocupado intercambia las asignaciones."
        else:
            ability_generator_rolls.value = ""
            ability_generator_help.value = "Manual: puedes editar directamente los seis campos de estadísticas."

        if pool:
            assigned = assigned_base_scores(pool, ability_draft["assignment"])
            ability_generator_summary.value = " · ".join(
                f"{ABILITIES[k]} {assigned[k]}" for k in ABILITIES
            )
        else:
            ability_generator_summary.value = ""

    def change_ability_method(_=None):
        # No altera el personaje ni genera tiradas a escondidas.
        refresh_ability_generator()
        page.update()

    def roll_abilities(_=None):
        ability_method_dd.value = "dice"
        ability_draft["rolls"] = roll_six_scores()
        ability_draft["assignment"] = {k: i for i, k in enumerate(ABILITIES)}
        refresh_ability_generator()
        page.update()

    def change_ability_assignment(key):
        chosen = ability_pick_dd[key].value
        if chosen is None or not str(chosen).isdigit():
            return
        requested = int(chosen)
        if requested not in range(6):
            return
        assignment = ability_draft["assignment"]
        prior = assignment[key]
        if requested == prior:
            return
        other = next((k for k, i in assignment.items() if k != key and i == requested), None)
        if other is not None:
            assignment[other] = prior
        assignment[key] = requested
        refresh_ability_generator()
        page.update()

    def apply_generated_abilities(_=None):
        method = ability_method_dd.value
        pool = ability_generator_pool()
        if method not in ("standard", "dice") or not pool:
            return
        try:
            base = assigned_base_scores(pool, ability_draft["assignment"])
        except ValueError as exc:
            page.snack_bar = ft.SnackBar(ft.Text(str(exc)))
            page.snack_bar.open = True
            page.update()
            return
        # Los campos de v42 contienen valores FINALES: raza y ASI manual ya sumados.
        fixed, _pending = combined_fixed_asi()
        expected_key = current_race_asi_key()
        previous_key = state.get("race_asi_applied")
        race_already_applied = bool(expected_key) and previous_key == expected_key
        if race_already_applied:
            saved_bonuses = bonuses_for_applied_key(races, previous_key, state.get("race_asi_snapshot"))
            if saved_bonuses is None:
                page.snack_bar = ft.SnackBar(ft.Text("No se reconocen las bonificaciones guardadas. No se modificaron los atributos."))
                page.snack_bar.open = True
                page.update()
                return
            fixed = saved_bonuses
        try:
            finished = final_scores(
                base, fixed_race=fixed, applied_race=race_already_applied,
                manual_asi=state.get("manual_asi_choices", []),
            )
            if any(not 1 <= x <= 30 for x in finished.values()):
                raise ValueError("Hay atributos fuera del rango 1 a 30.")
        except (ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(f"No se aplicaron los atributos: {exc}"))
            page.snack_bar.open = True
            page.update()
            return
        # El nuevo arreglo sustituye valores base, no debe conservar un bono
        # marcado para una raza distinta que ya no está reflejado en el resultado.
        if previous_key and previous_key != expected_key:
            state.pop("race_asi_applied", None)
            state["race_asi_snapshot"] = {}
        for key, score in finished.items():
            ability_fields[key].value = str(score)
        state["abilities_base"] = dict(base)
        update_state_from_controls()
        refresh_all()
        message = "Atributos aplicados. " + (
            "Bonificaciones raciales fijas ya aplicadas conservadas. " if race_already_applied else ""
        ) + ("Mejoras ASI manuales conservadas. " if state.get("manual_asi_choices") else "") + (
            "Raza cambiada: aplica ahora el nuevo perfil racial." if previous_key and previous_key != expected_key else ""
        )
        page.snack_bar = ft.SnackBar(ft.Text(message))
        page.snack_bar.open = True
        page.update()

    ability_method_dd.on_change = change_ability_method
    ability_method_dd.on_select = change_ability_method
    ability_roll_button.on_click = roll_abilities
    ability_apply_button.on_click = apply_generated_abilities
    for _key, _ctrl in ability_pick_dd.items():
        _ctrl.on_change = lambda e, a=_key: change_ability_assignment(a)
        _ctrl.on_select = lambda e, a=_key: change_ability_assignment(a)
    refresh_ability_generator()

    def update_state_from_controls():
        state["name"] = name_tf.value or ""
        state["handle"] = handle_tf.value or ""
        state["level"] = safe_int(level_dd.value, 1)
        state["race"] = race_dd.value or ""
        state["subrace"] = subrace_dd.value or ""
        state["char_class"] = class_dd.value or ""
        state["subclass"] = subclass_dd.value or ""
        state["background"] = background_dd.value or ""
        state["armor_class"] = safe_int(ac_tf.value, 10)
        state["armor_equipped"] = armor_dd.value or ""
        state["shield_equipped"] = shield_dd.value or ""
        state["speed"] = safe_int(speed_tf.value, 30)
        state["max_hp"] = safe_int(hp_max_tf.value, 0)
        state["current_hp"] = safe_int(hp_current_tf.value, 0)
        state["temp_hp"] = safe_int(hp_temp_tf.value, 0)
        state["abilities"] = {k: safe_int(field.value, 10) for k, field in ability_fields.items()}
        state["ability_generation"] = {
            "method": ability_method_dd.value or "manual",
            "rolls": [dict(x) for x in ability_draft["rolls"]],
            "assignment": dict(ability_draft["assignment"]),
        }
        state["proficient_saves"] = [k for k, chk in save_checks.items() if chk.value]
        state["proficient_skills"] = [name for name, chk in skill_checks.items() if chk.value]
        state["revivals"] = safe_int(revivals_tf.value, 0)
        state["severed_soul_penalty"] = safe_int(severed_penalty_tf.value, 0)
        state["notes"] = notes_tf.value or ""

    def apply_state_to_controls():
        name_tf.value = state.get("name", "")
        handle_tf.value = state.get("handle", "")
        level_dd.value = str(state.get("level", 1))
        race_dd.value = state.get("race", "")
        update_subrace_options()
        subrace_dd.value = state.get("subrace", "") or None
        class_dd.value = state.get("char_class", "")
        update_subclass_options()
        subclass_dd.value = state.get("subclass", "")
        background_dd.value = state.get("background", "")
        ac_tf.value = str(state.get("armor_class", 10))
        armor_dd.value = state.get("armor_equipped", "")
        shield_dd.value = state.get("shield_equipped", "")
        speed_tf.value = str(state.get("speed", 30))
        hp_max_tf.value = str(state.get("max_hp", 0))
        hp_current_tf.value = str(state.get("current_hp", 0))
        hp_temp_tf.value = str(state.get("temp_hp", 0))
        for k, field in ability_fields.items():
            field.value = str(state.get("abilities", {}).get(k, 10))
        saved_gen = state.get("ability_generation", {}) or {}
        ability_method_dd.value = saved_gen.get("method", "manual")
        if ability_method_dd.value not in ("manual", "standard", "dice"):
            ability_method_dd.value = "manual"
        saved_rolls = saved_gen.get("rolls", [])
        ability_draft["rolls"] = saved_rolls if is_valid_rolls(saved_rolls) else []
        saved_assignment = saved_gen.get("assignment", {})
        valid_assignment = (
            isinstance(saved_assignment, dict)
            and set(saved_assignment) == set(ABILITIES)
            and sorted(saved_assignment.values()) == list(range(6))
        )
        ability_draft["assignment"] = (
            dict(saved_assignment) if valid_assignment
            else {k: i for i, k in enumerate(ABILITIES)}
        )
        refresh_ability_generator()
        for k, chk in save_checks.items():
            chk.value = k in state.get("proficient_saves", [])
        for name, chk in skill_checks.items():
            chk.value = name in state.get("proficient_skills", [])
        revivals_tf.value = str(state.get("revivals", 0))
        severed_penalty_tf.value = str(state.get("severed_soul_penalty", 0))
        notes_tf.value = state.get("notes", "")

    def get_selected(items, name):
        return next((x for x in items if x["name"] == name), None)

    def skill_guidance_groups():
        return choice_groups(
            get_selected(backgrounds, background_dd.value),
            get_selected(classes, class_dd.value),
            skill_to_ui_name, skill_checks.keys(),
        )

    def current_skill_ledger():
        value = state.get("guided_skill_choices", {})
        return value if isinstance(value, dict) else {}

    def skill_guide_toggle(group_id, skill):
        update_state_from_controls()
        groups = skill_guidance_groups()
        target = next((g for g in groups if g["id"] == group_id), None)
        if not target:
            return
        # Las decisiones guardadas para una clase/trasfondo anterior se preservan,
        # pero no pueden ocupar cupos de la selección actual.
        active_ids = {g["id"] for g in groups}
        active_ledger = {k: v for k, v in current_skill_ledger().items() if k in active_ids}
        fixed = fixed_background_skills(
            get_selected(backgrounds, background_dd.value), skill_to_ui_name, skill_checks,
        )
        new_ledger, action = toggle_choice(active_ledger, target, skill, fixed)
        notices = {
            "full": "Cupo completo. Quita una elección de este origen para reemplazarla.",
            "duplicate": "Esta habilidad ya fue asignada a otro origen del asistente.",
            "fixed": "Esta habilidad ya se obtiene de forma fija por el trasfondo.",
            "invalid": "Esta habilidad no está documentada como elegible para ese origen.",
        }
        if action in notices:
            page.snack_bar = ft.SnackBar(ft.Text(notices[action]))
            page.snack_bar.open = True
            page.update()
            return
        full_ledger = dict(current_skill_ledger())
        full_ledger.update(new_ledger)
        state["guided_skill_choices"] = full_ledger
        auto_added = set(state.get("guided_skill_auto_checked") or [])
        if action == "added" and skill in skill_checks:
            if not skill_checks[skill].value:
                auto_added.add(skill)
            skill_checks[skill].value = True
        elif action == "removed" and skill in skill_checks:
            if (skill in auto_added
                and not is_selected_elsewhere(active_ledger | {group_id: new_ledger[group_id]}, group_id, skill)
                and skill not in fixed):
                skill_checks[skill].value = False
                auto_added.discard(skill)
        state["guided_skill_auto_checked"] = sorted(auto_added)
        update_state_from_controls()
        refresh_all()
        page.update()

    def refresh_skill_guide():
        groups = skill_guidance_groups()
        guided_skill_cards.controls.clear()
        bg = get_selected(backgrounds, background_dd.value)
        fixed = fixed_background_skills(bg, skill_to_ui_name, skill_checks)
        if fixed:
            guided_skill_cards.controls.append(ft.Text(
                "Competencias fijas del trasfondo: " + ", ".join(fixed) + ". Pulsa 'Aplicar background' para activarlas.",
                color="#8EA3B0", size=12, selectable=True,
            ))
        if not groups:
            guided_skill_status.value = (
                "No hay elecciones estructuradas para esta combinación en el catálogo local. "
                "Las habilidades de las clases base se conservan en edición manual."
            )
            return
        guided_skill_status.value = (
            "Selecciones con cupos por origen. Pulsa una habilidad para asignarla "
            "y vuelve a pulsarla para liberarla. La lista manual sigue disponible."
        )
        active = set(state.get("proficient_skills") or [])
        ledger = current_skill_ledger()
        for group in groups:
            chosen = group_selections(ledger, group)
            remaining = remaining_choices(ledger, group, active)
            if group["id"] not in ledger:
                counter_note = " (estimación inicial sin origen registrado)"
            else:
                counter_note = ""
            items = [
                ft.Text(
                    f"{group['title']} · {len(chosen) if group['id'] in ledger else group['count']-remaining}/{group['count']} "
                    f"· faltan {remaining}{counter_note}",
                    color="#00E5FF", size=13, weight=ft.FontWeight.BOLD,
                )
            ]
            if group['options']:
                items.append(ft.Row([
                    ft.Button(
                        content=("✓ " if skill in chosen else "") + skill,
                        on_click=lambda e, gid=group['id'], selected=skill: skill_guide_toggle(gid, selected),
                    )
                    for skill in group['options']
                ], wrap=True, spacing=4, run_spacing=4))
            if group['unrecognized']:
                items.append(ft.Text(
                    "Opción no estructurada en el catálogo: " + "; ".join(group['unrecognized'])
                    + ". Resuélvela manualmente con el director de juego.",
                    color="#FFD36E", size=12, selectable=True,
                ))
            guided_skill_cards.controls.append(ft.Container(
                content=ft.Column(items, spacing=5),
                padding=9, bgcolor="#101827", border_radius=9,
            ))
        guided_skill_cards.controls.append(ft.Text(
            "Las habilidades previas y los cambios de raza, clase o trasfondo no se borran "
            "automáticamente. Revisa las casillas manuales tras cambiar de origen.",
            color="#8EA3B0", size=12, selectable=True,
        ))

    def ability_key_from_name(name):
        mapping = {
            "Strength": "str", "Fuerza": "str", "str": "str",
            "Dexterity": "dex", "Destreza": "dex", "dex": "dex",
            "Constitution": "con", "Constitución": "con", "Constitucion": "con", "con": "con",
            "Intelligence": "int", "Inteligencia": "int", "int": "int",
            "Wisdom": "wis", "Sabiduría": "wis", "wis": "wis",
            "Charisma": "cha", "Carisma": "cha", "cha": "cha",
        }
        return mapping.get(str(name), str(name).lower()[:3])

    def fixed_asi_from_obj(obj):
        bonuses = {k: 0 for k in ABILITIES}
        pending = []
        if not obj:
            return bonuses, pending
        asi = obj.get("asi", {}) or {}
        for key, value in asi.items():
            if key in ABILITIES and isinstance(value, int):
                bonuses[key] += value
            elif key == "choice":
                pending.append(f"+{value} a un atributo a elección")
            elif key == "another_choice":
                pending.append(f"+{value} a otro atributo a elección")
            elif key == "choice_wis_or_cha":
                pending.append(f"+{value} a Sabiduría o Carisma")
            else:
                pending.append(f"ASI pendiente: {key} = {value}")
        return bonuses, pending

    def combined_fixed_asi():
        race = get_selected(races, race_dd.value)
        subrace = get_selected_subrace()
        total = {k: 0 for k in ABILITIES}
        pending = []
        for obj in [race, subrace]:
            bonuses, pend = fixed_asi_from_obj(obj)
            for k, v in bonuses.items():
                total[k] += v
            pending.extend(pend)
        return total, pending

    def is_choice_text(value):
        value = str(value or "").lower()
        return (
            "choice" in value
            or value.startswith("any")
            or value.startswith("one")
            or value.startswith("two")
            or " of your choice" in value
            or "your choice" in value
        )

    def choice_count_from_text(value):
        value = str(value or "").lower()
        if "two" in value or "any two" in value:
            return 2
        if "three" in value:
            return 3
        if "one" in value or "any one" in value or "choice" in value:
            return 1
        return 0

    def add_unique_state_list(key, value):
        value = str(value or "").strip()
        if not value:
            return False
        state.setdefault(key, [])
        if value not in state[key]:
            state[key].append(value)
            return True
        return False

    def add_fixed_languages_from_obj(obj):
        added = []
        if not obj:
            return added
        for lang in obj.get("languages", []) or []:
            if is_choice_text(lang):
                continue
            if add_unique_state_list("languages", lang):
                added.append(lang)
        return added

    def add_fixed_tools_from_background(bg):
        added = []
        if not bg:
            return added
        for tool in bg.get("tool_proficiencies", []) or []:
            if is_choice_text(tool) or " or " in str(tool).lower():
                continue
            if add_unique_state_list("tools", tool):
                added.append(tool)
        return added

    def apply_manual_asi_choice(_=None):
        update_state_from_controls()
        key = builder_asi_ability_dd.value or "str"
        amount = safe_int(builder_asi_amount_dd.value, 1)
        ability_fields[key].value = str(safe_int(ability_fields[key].value, 10) + amount)
        state.setdefault("manual_asi_choices", []).append({"ability": key, "amount": amount})
        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"ASI aplicado: {ABILITIES.get(key, key)} +{amount}."))
        page.snack_bar.open = True
        page.update()

    def apply_builder_skill_choice(_=None):
        update_state_from_controls()
        skill = builder_skill_dd.value
        if skill in skill_checks:
            skill_checks[skill].value = True
        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"Skill aplicada: {skill}."))
        page.snack_bar.open = True
        page.update()

    def add_builder_language(_=None):
        update_state_from_controls()
        lang = builder_language_custom.value or builder_language_dd.value
        added = add_unique_state_list("languages", lang)
        state.setdefault("manual_language_choices", [])
        if lang and lang not in state["manual_language_choices"]:
            state["manual_language_choices"].append(lang)
        builder_language_custom.value = ""
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"Idioma {'añadido' if added else 'ya existía'}: {lang}."))
        page.snack_bar.open = True
        page.update()

    def add_builder_tool(_=None):
        update_state_from_controls()
        tool = builder_tool_custom.value or builder_tool_dd.value
        added = add_unique_state_list("tools", tool)
        state.setdefault("manual_tool_choices", [])
        if tool and tool not in state["manual_tool_choices"]:
            state["manual_tool_choices"].append(tool)
        builder_tool_custom.value = ""
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"Herramienta {'añadida' if added else 'ya existía'}: {tool}."))
        page.snack_bar.open = True
        page.update()

    def add_builder_optional_spell(_=None):
        update_state_from_controls()
        selected = get_selected(spells_db, builder_optional_spell_dd.value)
        if not selected:
            return
        # Evita duplicados exactos por nombre.
        if any(sp.get("name") == selected.get("name") for sp in state.get("spells", [])):
            page.snack_bar = ft.SnackBar(ft.Text("Ese hechizo/cantrip ya está en la lista."))
            page.snack_bar.open = True
            page.update()
            return
        state["spells"].append({
            "name": selected.get("name", ""),
            "level": selected.get("level", 0),
            "school": selected.get("school", ""),
            "classes": selected.get("classes", []),
            "casting_time": selected.get("casting_time", ""),
            "range": selected.get("range", ""),
            "duration": selected.get("duration", ""),
            "notes": f"Opcional Builder | {selected.get('summary', '')}",
        })
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"Añadido: {selected.get('name')}."))
        page.snack_bar.open = True
        page.update()

    def remove_builder_language(idx):
        update_state_from_controls()
        if 0 <= idx < len(state.get("languages", [])):
            removed = state["languages"].pop(idx)
            if removed in state.get("manual_language_choices", []):
                state["manual_language_choices"].remove(removed)
        refresh_all()
        page.update()

    def remove_builder_tool(idx):
        update_state_from_controls()
        if 0 <= idx < len(state.get("tools", [])):
            removed = state["tools"].pop(idx)
            if removed in state.get("manual_tool_choices", []):
                state["manual_tool_choices"].remove(removed)
        refresh_all()
        page.update()

    def refresh_builder_choices_list():
        update_state_from_controls()
        builder_choices_list.controls.clear()
        builder_choices_list.controls.append(ft.Text("Idiomas", size=16, color="#FF3B7F"))
        if state.get("languages"):
            for i, lang in enumerate(state.get("languages", [])):
                builder_choices_list.controls.append(
                    ft.Row([
                        ft.Text(lang, expand=True),
                        ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar", on_click=lambda e, idx=i: remove_builder_language(idx)),
                    ])
                )
        else:
            builder_choices_list.controls.append(ft.Text("—", color="#8EA3B0"))

        builder_choices_list.controls.append(ft.Divider())
        builder_choices_list.controls.append(ft.Text("Herramientas", size=16, color="#FF3B7F"))
        if state.get("tools"):
            for i, tool in enumerate(state.get("tools", [])):
                builder_choices_list.controls.append(
                    ft.Row([
                        ft.Text(tool, expand=True),
                        ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar", on_click=lambda e, idx=i: remove_builder_tool(idx)),
                    ])
                )
        else:
            builder_choices_list.controls.append(ft.Text("—", color="#8EA3B0"))

        builder_choices_list.controls.append(ft.Divider())
        builder_choices_list.controls.append(ft.Text("ASI manual aplicado", size=16, color="#FF3B7F"))
        if state.get("manual_asi_choices"):
            for item in state.get("manual_asi_choices", []):
                builder_choices_list.controls.append(ft.Text(f"{ABILITIES.get(item.get('ability'), item.get('ability'))} +{item.get('amount')}"))
        else:
            builder_choices_list.controls.append(ft.Text("—", color="#8EA3B0"))

    def current_race_asi_key():
        if not get_selected(races, race_dd.value):
            return None
        return f"{race_dd.value}|{subrace_dd.value}|ASI"

    def apply_race_asi_fixed_safely():
        """Aplica o reemplaza el ASI fijo, con reversión de la raza anterior.

        Se conserva el valor final editable históricamente. Los bonos previos
        deben ser recuperables del snapshot o de la versión del catálogo.
        """
        new_key = current_race_asi_key()
        if not new_key:
            raise ValueError("Selecciona primero una raza válida.")
        old_key = state.get("race_asi_applied")
        if old_key == new_key:
            prior = bonuses_for_applied_key(races, old_key, state.get("race_asi_snapshot"))
            if prior is not None and not state.get("race_asi_snapshot"):
                state["race_asi_snapshot"] = {"key": old_key, "bonuses": prior}
            return "ASI fijo de esta raza ya aplicado"
        old_bonus = bonuses_for_applied_key(
            races, old_key, state.get("race_asi_snapshot"),
        )
        new_bonus = selected_bonuses(races, race_dd.value, subrace_dd.value)
        current = {k: safe_int(ability_fields[k].value, 10) for k in ABILITIES}
        updated = replace_fixed_bonuses(current, old_bonus, new_bonus)
        for key, score in updated.items():
            ability_fields[key].value = str(score)
        state["race_asi_applied"] = new_key
        state["race_asi_snapshot"] = {"key": new_key, "bonuses": new_bonus}
        details = []
        if old_key:
            details.append("Bonificación anterior retirada")
        details.extend(f"{ABILITIES[k]} +{new_bonus[k]}" for k in ABILITIES if new_bonus[k])
        if not any(new_bonus.values()):
            details.append("Sin bonificaciones fijas en catálogo")
        return ", ".join(details)

    def apply_race_profile(_=None):
        update_state_from_controls()
        race = get_selected(races, race_dd.value)
        subrace = get_selected_subrace()
        _bonuses, pending = combined_fixed_asi()
        try:
            changed = apply_race_asi_fixed_safely()
        except ValueError as exc:
            page.snack_bar = ft.SnackBar(ft.Text(f"No se aplicó la raza: {exc}"))
            page.snack_bar.open = True
            page.update()
            return
        added_langs = []
        added_langs.extend(add_fixed_languages_from_obj(race))
        added_langs.extend(add_fixed_languages_from_obj(subrace))
        apply_effective_race_speed()
        update_state_from_controls()
        refresh_all()
        message = "Raza aplicada. "
        if changed:
            message += "ASI: " + changed + ". "
        if added_langs:
            message += "Idiomas: " + ", ".join(added_langs) + ". "
        if pending:
            message += "Pendiente: " + "; ".join(pending) + "."
        page.snack_bar = ft.SnackBar(ft.Text(message))
        page.snack_bar.open = True
        page.update()

    def hit_die_value(hit_die):
        try:
            return int(str(hit_die).lower().replace("d", ""))
        except Exception:
            return 0

    def average_hp_after_first(hit_die):
        return {6: 4, 8: 5, 10: 6, 12: 7}.get(hit_die, max(1, (hit_die // 2) + 1 if hit_die else 0))

    def class_save_defaults(class_name):
        mapping = {
            "Barbarian": ["str", "con"],
            "Bard": ["dex", "cha"],
            "Cleric": ["wis", "cha"],
            "Druid": ["int", "wis"],
            "Fighter": ["str", "con"],
            "Monk": ["str", "dex"],
            "Paladin": ["wis", "cha"],
            "Ranger": ["str", "dex"],
            "Rogue": ["dex", "int"],
            "Sorcerer": ["con", "cha"],
            "Warlock": ["wis", "cha"],
            "Wizard": ["int", "wis"],
            "Evolutionist": ["con", "cha"],
            "Soulshaper": ["wis", "cha"],
        }
        return mapping.get(class_name, [])

    def ability_mod_from_key(key):
        return ability_modifier(safe_int(ability_fields.get(key, ft.TextField(value="10")).value, 10))

    def class_profile_key():
        return f"{class_dd.value}|{subclass_dd.value}|{level_dd.value}"

    def rage_uses(level):
        if level >= 20:
            return "∞"
        if level >= 17:
            return 6
        if level >= 12:
            return 5
        if level >= 6:
            return 4
        if level >= 3:
            return 3
        return 2

    def bardic_die(level):
        if level >= 15:
            return "d12"
        if level >= 10:
            return "d10"
        if level >= 5:
            return "d8"
        return "d6"

    def channel_divinity_uses(level):
        if level >= 18:
            return 3
        if level >= 6:
            return 2
        return 1

    def indomitable_uses(level):
        if level >= 17:
            return 3
        if level >= 13:
            return 2
        if level >= 9:
            return 1
        return 0

    def class_resource_templates(class_name, level):
        pb = proficiency_bonus(level)
        cha_mod = ability_mod_from_key("cha")
        wis_mod = ability_mod_from_key("wis")
        templates = []

        def add(name, maximum, reset="Long Rest", notes=""):
            templates.append({
                "name": name,
                "current": maximum,
                "max": maximum,
                "reset": reset,
                "notes": notes,
            })

        if class_name == "Barbarian":
            add("Rage", rage_uses(level), "Long Rest", "Usos de Rage según nivel.")
        elif class_name == "Bard":
            add("Bardic Inspiration", max(1, cha_mod), "Long Rest" if level < 5 else "Short Rest", f"Dado: {bardic_die(level)}.")
        elif class_name == "Cleric":
            if level >= 2:
                add("Channel Divinity", channel_divinity_uses(level), "Short Rest", "Usos de Channel Divinity.")
            if level >= 10:
                add("Divine Intervention", 1, "Long Rest", "Revisar probabilidad/uso según reglas de 5e.")
        elif class_name == "Druid":
            if level >= 2:
                add("Wild Shape", 2, "Short Rest", "También puede alimentar rasgos de Circle.")
        elif class_name == "Fighter":
            add("Second Wind", 1, "Short Rest", "Recuperación rápida.")
            if level >= 2:
                add("Action Surge", 2 if level >= 17 else 1, "Short Rest", "Acción adicional en el turno.")
            ind = indomitable_uses(level)
            if ind:
                add("Indomitable", ind, "Long Rest", "Repetir una salvación fallida.")
        elif class_name == "Monk":
            if level >= 2:
                add("Ki / Focus", level, "Short Rest", "Puntos de monk según nivel.")
        elif class_name == "Paladin":
            add("Lay on Hands Pool", level * 5, "Long Rest", "Pool total de curación.")
            add("Divine Sense", max(1, 1 + cha_mod), "Long Rest", "Usos según Carisma.")
            if level >= 3:
                add("Channel Divinity", 1, "Short Rest", "Usos de juramento.")
        elif class_name == "Ranger":
            add("Favored / Tactical Resource", pb, "Long Rest", "Marcador genérico para rasgos opcionales o de arquetipo.")
        elif class_name == "Rogue":
            add("Sneak Attack", "1/turn", "Manual", "Recordatorio: una vez por turno si cumple condiciones.")
        elif class_name == "Sorcerer":
            if level >= 2:
                add("Sorcery Points", level, "Long Rest", "Puntos de metamagia.")
        elif class_name == "Warlock":
            add("Pact Magic Slots", "ver slots", "Short Rest", "Se automatizará en Spellcasting v2.")
        elif class_name == "Wizard":
            add("Arcane Recovery", 1, "Long Rest", "En Crystalpunk, vuelve tras long rest.")
        elif class_name == "Evolutionist":
            add("Metabolic Ignition", "manual", "Manual", "Controla PV gastados y augmentations encendidas manualmente.")
            add("Undying", "manual", "Long Rest", "Registrar intentos/DC si se usa.")
            if level >= 2:
                add("Active Upgrades", "manual", "Long Rest", "Se automatizará en Evolutionist Module.")
        elif class_name == "Soulshaper":
            add("Soul Surge", "manual", "Long Rest", "Usos exactos y aspectos se automatizarán en Soulshaper Module.")
            add("Spectral Sight", "manual", "Long Rest", "Desde nivel 14 puede ser ilimitado.")
            if level >= 6:
                add("Spiritual Meditation", "manual", "Long Rest", "Curación/reparto por descanso.")
        return templates

    def sync_class_resources(reset=False):
        update_state_from_controls()
        selected_class = get_selected(classes, class_dd.value)
        if not selected_class:
            return
        level = safe_int(level_dd.value, 1)
        templates = class_resource_templates(selected_class.get("name"), level)
        current_resources = state.setdefault("class_resources", {})
        profile = class_profile_key()
        profile_changed = state.get("class_resource_profile") != profile

        for res in templates:
            name = res["name"]
            old = current_resources.get(name)
            if reset or profile_changed or not old:
                current_resources[name] = dict(res)
            else:
                old["max"] = res["max"]
                old["reset"] = res["reset"]
                old["notes"] = res["notes"]
                current_resources[name] = old

        state["class_resource_profile"] = profile

    def add_manual_class_resource(_=None):
        update_state_from_controls()
        name = (class_resource_name.value or "").strip()
        if not name:
            return
        current = class_resource_current.value or "0"
        maximum = class_resource_max.value or current
        state.setdefault("class_resources", {})[name] = {
            "name": name,
            "current": current,
            "max": maximum,
            "reset": class_resource_reset.value or "Manual",
            "notes": "Recurso manual.",
        }
        class_resource_name.value = ""
        refresh_class_automation()
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def adjust_class_resource(name, delta):
        update_state_from_controls()
        res = state.get("class_resources", {}).get(name)
        if not res:
            return
        cur = res.get("current")
        maxv = res.get("max")
        try:
            cur_int = int(cur)
            max_int = int(maxv)
            cur_int = max(0, min(max_int, cur_int + delta))
            res["current"] = cur_int
        except Exception:
            res["current"] = str(cur)
        refresh_class_automation()
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def reset_class_resources(_=None):
        sync_class_resources(reset=True)
        refresh_class_automation()
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.snack_bar = ft.SnackBar(ft.Text("Recursos de clase reiniciados según nivel actual."))
        page.snack_bar.open = True
        page.update()

    def active_features_for_selected_class():
        selected_class = get_selected(classes, class_dd.value)
        if not selected_class:
            return []
        max_level = safe_int(class_feature_filter_dd.value or level_dd.value, safe_int(level_dd.value, 1))
        feats = []
        for feat in selected_class.get("features", []) or []:
            if safe_int(str(feat.get("level", 0)), 0) <= max_level:
                feats.append({**feat, "source": selected_class.get("name")})
        details = selected_class.get("subclass_details", {})
        sub = details.get(subclass_dd.value or "")
        if sub:
            for feat in sub.get("features", []) or []:
                if safe_int(str(feat.get("level", 0)), 0) <= max_level:
                    feats.append({**feat, "source": subclass_dd.value})
        return sorted(feats, key=lambda x: safe_int(str(x.get("level", 0)), 0))

    def refresh_class_automation(e=None):
        update_state_from_controls()
        sync_class_resources(reset=False)
        selected_class = get_selected(classes, class_dd.value)
        if not selected_class:
            class_auto_info.value = "Selecciona una clase."
            return

        level = safe_int(level_dd.value, 1)
        class_feature_filter_dd.value = class_feature_filter_dd.value or str(level)
        features = active_features_for_selected_class()
        md = []
        md.append(f"## {selected_class.get('name')} — Automatización")
        md.append(f"**Nivel:** {level}  ")
        md.append(f"**Hit Die:** {selected_class.get('hit_die', '—')}  ")
        md.append(f"**Salvaciones:** {', '.join(selected_class.get('saving_throws') or class_save_defaults(selected_class.get('name')))}")
        if selected_class.get("recommended_abilities"):
            md.append(f"**Atributos recomendados:** {', '.join(selected_class.get('recommended_abilities'))}")
        if selected_class.get("spellcasting_ability"):
            md.append(f"**Atributo de conjuros:** {selected_class.get('spellcasting_ability')}")
        if selected_class.get("optional_features"):
            md.append("")
            md.append("### Opciones Crystalpunk")
            for opt in selected_class.get("optional_features", []):
                lvl = opt.get("level")
                lvl_txt = f"Nivel {lvl}: " if lvl else ""
                md.append(f"- **{lvl_txt}{opt.get('name')}** — {opt.get('summary','')}")
        md.append("")
        md.append(f"### Rasgos activos hasta nivel {class_feature_filter_dd.value}")
        if features:
            for feat in features:
                md.append(f"- **Nv. {feat.get('level')}: {feat.get('name')}** ({feat.get('source')}) — {feat.get('summary','')}")
        else:
            md.append("- Sin rasgos cargados para ese rango.")
        if selected_class.get("needs_app_modules"):
            md.append("")
            md.append("### Módulos pendientes")
            for item in selected_class.get("needs_app_modules", []):
                md.append(f"- {item}")
        class_auto_info.value = "\n".join(md)

        class_resources_list.controls.clear()
        resources = state.get("class_resources", {})
        if not resources:
            class_resources_list.controls.append(ft.Text("Sin recursos automáticos.", color="#8EA3B0"))
        for name, res in resources.items():
            class_resources_list.controls.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(name, expand=True, weight=ft.FontWeight.BOLD),
                            ft.Text(f"{res.get('current')}/{res.get('max')}", color="#00E5FF", width=90),
                            ft.IconButton(icon=ft.Icons.REMOVE, tooltip="-1", on_click=lambda e, n=name: adjust_class_resource(n, -1)),
                            ft.IconButton(icon=ft.Icons.ADD, tooltip="+1", on_click=lambda e, n=name: adjust_class_resource(n, 1)),
                        ]),
                        ft.Text(f"Recupera: {res.get('reset','—')} | {res.get('notes','')}", color="#8EA3B0", size=12),
                    ]),
                    padding=8,
                    border_radius=8,
                    bgcolor="#101827",
                )
            )

    def apply_class_profile(_=None):
        update_state_from_controls()
        selected_class = get_selected(classes, class_dd.value)
        if not selected_class:
            return
        saves = selected_class.get("saving_throws") or class_save_defaults(selected_class.get("name"))
        for key in saves:
            ab = ability_key_from_name(key)
            if ab in save_checks:
                save_checks[ab].value = True
        if selected_class.get("spellcasting_ability"):
            spellcasting_ability.value = ability_key_from_name(selected_class.get("spellcasting_ability"))
        hd = hit_die_value(selected_class.get("hit_die"))
        level = safe_int(level_dd.value, 1)
        con_mod = ability_modifier(safe_int(ability_fields["con"].value, 10))
        if hd:
            hp = hd + con_mod
            if level > 1:
                hp += (level - 1) * (average_hp_after_first(hd) + con_mod)
            hp = max(level, hp)
            hp_max_tf.value = str(hp)
            if safe_int(hp_current_tf.value, 0) <= 0:
                hp_current_tf.value = str(hp)
        sync_class_resources(reset=False)
        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Clase aplicada: salvaciones, atributo de conjuros, PV y recursos calculados."))
        page.snack_bar.open = True
        page.update()

    def apply_background_silent():
        bg = get_selected(backgrounds, background_dd.value)
        if not bg:
            return []
        applied = []
        for sk in bg.get("skill_proficiencies", []):
            ui_name = skill_to_ui_name(sk)
            if ui_name in skill_checks:
                skill_checks[ui_name].value = True
                applied.append(ui_name)
        existing = {(x.get("name", ""), x.get("notes", "")) for x in state.get("equipment", [])}
        for pack in bg.get("gear_packs", []):
            p_lower = pack.lower()
            if "choice" in p_lower or "one other" in p_lower or "two of your choice" in p_lower:
                continue
            item = {"name": pack, "qty": 1, "notes": f"Background: {bg['name']}"}
            key = (item["name"], item["notes"])
            if key not in existing:
                state["equipment"].append(item)
                existing.add(key)
        if "Casual Gear" in bg.get("gear_packs", []):
            item = {"name": "Casual Gear", "qty": 1, "notes": f"Background: {bg['name']}"}
            key = (item["name"], item["notes"])
            if key not in existing:
                state["equipment"].append(item)
        add_fixed_languages_from_obj(bg)
        add_fixed_tools_from_background(bg)
        return applied

    def apply_builder_all(_=None):
        update_state_from_controls()
        # Do not double-apply ASI if the user presses repeatedly; we mark current race/subrace application.
        if current_race_asi_key():
            try:
                apply_race_asi_fixed_safely()
            except ValueError as exc:
                page.snack_bar = ft.SnackBar(ft.Text(f"No se aplicó el constructor: {exc}"))
                page.snack_bar.open = True
                page.update()
                return
        apply_effective_race_speed()
        add_fixed_languages_from_obj(get_selected(races, race_dd.value))
        add_fixed_languages_from_obj(get_selected_subrace())
        selected_class = get_selected(classes, class_dd.value)
        if selected_class:
            saves = selected_class.get("saving_throws") or class_save_defaults(selected_class.get("name"))
            for key in saves:
                ab = ability_key_from_name(key)
                if ab in save_checks:
                    save_checks[ab].value = True
            if selected_class.get("spellcasting_ability"):
                spellcasting_ability.value = ability_key_from_name(selected_class.get("spellcasting_ability"))
            hd = hit_die_value(selected_class.get("hit_die"))
            level = safe_int(level_dd.value, 1)
            con_mod = ability_modifier(safe_int(ability_fields["con"].value, 10))
            if hd:
                hp = hd + con_mod + max(0, level - 1) * (average_hp_after_first(hd) + con_mod)
                hp = max(level, hp)
                hp_max_tf.value = str(hp)
                hp_current_tf.value = str(hp)
        apply_background_silent()
        ac_tf.value = str(calculate_armor_class())
        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Constructor aplicado. Revisa elecciones pendientes en la pestaña Builder."))
        page.snack_bar.open = True
        page.update()

    def builder_pending_items():
        update_state_from_controls()
        pending = []
        race = get_selected(races, race_dd.value)
        _, asi_pending = combined_fixed_asi()
        manual_asi_count = len(state.get("manual_asi_choices", []))
        if state.get("race") and state.get("race_asi_applied") != current_race_asi_key():
            pending.append("Raza: aplica o actualiza el perfil racial; los bonos fijos no están sincronizados.")
        if len(asi_pending) > manual_asi_count:
            pending.extend([f"ASI: {x}" for x in asi_pending[manual_asi_count:]])

        if race and race.get("needs_review"):
            pending.extend([f"Raza: revisar {x}" for x in race.get("needs_review", [])])

        bg = get_selected(backgrounds, background_dd.value)
        if bg:
            for group in [g for g in skill_guidance_groups() if g['scope'] == 'background']:
                remaining = remaining_choices(
                    current_skill_ledger(), group, state.get("proficient_skills", []),
                )
                if remaining:
                    pending.append(
                        f"{group['title']}: faltan {remaining}; elige de "
                        + ", ".join(group['options'] or ["elección manual según especialidad"])
                    )

            needed_langs = 0
            for lang in bg.get("languages", []) or []:
                if is_choice_text(lang):
                    needed_langs += choice_count_from_text(lang)
            manual_langs = len(state.get("manual_language_choices", []))
            if needed_langs and manual_langs < needed_langs:
                pending.append(f"Background idioma: faltan {needed_langs - manual_langs} elección(es).")

            needed_tools = 0
            for tool in bg.get("tool_proficiencies", []) or []:
                if is_choice_text(tool) or " or " in str(tool).lower():
                    needed_tools += 1
            manual_tools = len(state.get("manual_tool_choices", []))
            if needed_tools and manual_tools < needed_tools:
                pending.append(f"Herramienta: falta(n) {needed_tools - manual_tools} elección(es).")

            if bg.get("optional_cantrips"):
                owned = {s.get("name") for s in state.get("spells", [])}
                missing = [x.replace("*", "") for x in bg.get("optional_cantrips", []) if x.replace("*", "") not in owned and x not in owned]
                if missing:
                    pending.append("Cantrips opcionales: " + ", ".join(bg.get("optional_cantrips", [])))
            if bg.get("optional_spells"):
                pending.append("Hechizos opcionales: " + ", ".join(bg.get("optional_spells", [])))
            if bg.get("specialties"):
                pending.append("Spellworker: elegir especialidad si corresponde")

        selected_class = get_selected(classes, class_dd.value)
        for group in [g for g in skill_guidance_groups() if g['scope'] == 'class']:
            remaining = remaining_choices(current_skill_ledger(), group, state.get("proficient_skills", []))
            if remaining:
                pending.append(
                    f"{group['title']}: faltan {remaining}; elige de " + ", ".join(group['options'])
                )

        if selected_class and selected_class.get("needs_app_modules"):
            pending.extend([f"Módulo futuro: {x}" for x in selected_class.get("needs_app_modules", [])])
        return pending

    def pending_choice_model():
        update_state_from_controls()
        items = []

        # ASI choices from race/subrace.
        _bonuses, asi_pending = combined_fixed_asi()
        asi_remaining = max(0, len(asi_pending) - len(state.get("manual_asi_choices", [])))
        for i in range(asi_remaining):
            items.append({
                "type": "asi",
                "title": f"ASI pendiente #{i + 1}",
                "description": asi_pending[i] if i < len(asi_pending) else "Elige un atributo para aumentar.",
            })

        # Cuotas de habilidades según origen; origen documentado por grupo.
        bg = get_selected(backgrounds, background_dd.value)
        selected_class = get_selected(classes, class_dd.value)
        for group in skill_guidance_groups():
            remaining = remaining_choices(
                current_skill_ledger(), group, state.get("proficient_skills", []),
            )
            if remaining:
                selected = group_selections(current_skill_ledger(), group)
                # Para fichas antiguas sin trazabilidad, no forzamos cambios.
                legacy = group["id"] not in current_skill_ledger()
                used = set(selected) if not legacy else set(state.get("proficient_skills", []))
                items.append({
                    "type": "skill",
                    "group_id": group["id"],
                    "title": f"{group['title']}: faltan {remaining}",
                    "description": "Elige entre: " + ", ".join(group["options"])
                        if group["options"] else "Elección no estructurada: revisar manualmente.",
                    "options": [x for x in group["options"] if x not in used],
                })

        # Languages.
        needed_langs = 0
        if bg:
            for lang in bg.get("languages", []) or []:
                if is_choice_text(lang):
                    needed_langs += choice_count_from_text(lang)
        manual_langs = len(state.get("manual_language_choices", []))
        if needed_langs and manual_langs < needed_langs:
            items.append({
                "type": "language",
                "title": f"Idioma pendiente: faltan {needed_langs - manual_langs}",
                "description": "Añade un idioma desde los botones rápidos o desde el selector manual.",
                "options": ["Common", "Imperial", "Runic", "Wild", "Infernal", "Celestial", "Draconic", "Elvish", "Dwarvish"],
            })

        # Tools.
        needed_tools = 0
        raw_tools = []
        if bg:
            for tool in bg.get("tool_proficiencies", []) or []:
                if is_choice_text(tool) or " or " in str(tool).lower():
                    needed_tools += 1
                    raw_tools.append(str(tool))
        manual_tools = len(state.get("manual_tool_choices", []))
        if needed_tools and manual_tools < needed_tools:
            items.append({
                "type": "tool",
                "title": f"Herramienta pendiente: faltan {needed_tools - manual_tools}",
                "description": "; ".join(raw_tools) if raw_tools else "Elige una herramienta.",
                "options": ["Alchemist’s Supplies", "Armorer’s Supplies", "Artist’s Tools", "Chemist's Tools", "Runetech Tools", "Tinker’s Tools", "Cosmetics Kit", "Disguise Kit", "Performer’s Kit", "Poisoner’s Kit", "Thieves’ Tools", "Land vehicles", "Water vehicles", "Air vehicles"],
            })

        # Optional spells / cantrips.
        owned_spells = {s.get("name") for s in state.get("spells", [])}
        if bg:
            spell_options = []
            for name in (bg.get("optional_cantrips", []) or []) + (bg.get("optional_spells", []) or []):
                clean = str(name).replace("*", "")
                if clean not in owned_spells and name not in owned_spells:
                    spell_options.append(clean)
            if spell_options:
                items.append({
                    "type": "spell",
                    "title": "Cantrips/hechizos opcionales",
                    "description": "Opciones del background o rasgo seleccionado.",
                    "options": spell_options,
                })

        # Class modules.
        if selected_class and selected_class.get("needs_app_modules"):
            items.append({
                "type": "module",
                "title": "Módulo de clase pendiente",
                "description": "Revisa la pestaña Módulo Clase: " + ", ".join(selected_class.get("needs_app_modules", [])),
                "options": [],
            })

        return items

    def pending_card(title, description, controls):
        return ft.Container(
            content=ft.Column(
                [
                    ft.Text(title, weight=ft.FontWeight.BOLD, color="#FF3B7F"),
                    ft.Text(description, color="#8EA3B0", size=12),
                    ft.Row(controls, wrap=True) if controls else ft.Text("Revisar manualmente.", color="#8EA3B0"),
                ],
                spacing=6,
            ),
            padding=10,
            border_radius=10,
            bgcolor="#101827",
        )

    def apply_pending_asi(ability, amount=1):
        builder_asi_ability_dd.value = ability
        builder_asi_amount_dd.value = str(amount)
        apply_manual_asi_choice()

    def apply_pending_skill(skill, group_id=None):
        if group_id:
            skill_guide_toggle(group_id, skill)
        else:
            builder_skill_dd.value = skill
            apply_builder_skill_choice()

    def apply_pending_language(lang):
        builder_language_custom.value = ""
        builder_language_dd.value = lang
        add_builder_language()

    def apply_pending_tool(tool):
        builder_tool_custom.value = ""
        builder_tool_dd.value = tool
        add_builder_tool()

    def apply_pending_spell(name):
        # Busca por nombre exacto o por coincidencia sin asterisco.
        clean = str(name).replace("*", "")
        names = [s.get("name") for s in spells_db]
        if clean in names:
            builder_optional_spell_dd.value = clean
            add_builder_optional_spell()
            return
        # Si no existe en la base local, lo añade como placeholder.
        update_state_from_controls()
        if not any(sp.get("name") == clean for sp in state.get("spells", [])):
            state.setdefault("spells", []).append({
                "name": clean,
                "level": "",
                "school": "",
                "classes": [],
                "casting_time": "",
                "range": "",
                "duration": "",
                "prepared": True,
                "source": "Background",
                "notes": "Pendiente agregado como placeholder; revisar manualmente.",
            })
        refresh_all()
        page.update()

    def refresh_pending_actions(e=None):
        update_state_from_controls()
        pending_actions_list.controls.clear()
        items = pending_choice_model()
        pending_actions_status.value = f"Pendientes accionables: {len(items)}"

        if not items:
            pending_actions_list.controls.append(
                ft.Container(
                    content=ft.Text("No hay pendientes accionables detectados.", color="#00E5FF"),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )
            return

        for item in items:
            controls = []
            if item["type"] == "asi":
                for ability in ["str", "dex", "con", "int", "wis", "cha"]:
                    controls.append(
                        ft.Button(
                            content=f"{ABILITIES[ability]} +1",
                            on_click=lambda e, a=ability: apply_pending_asi(a, 1),
                        )
                    )
            elif item["type"] == "skill":
                for skill in item.get("options", [])[:10]:
                    controls.append(
                        ft.Button(
                            content=skill,
                            on_click=lambda e, s=skill, gid=item.get("group_id"): apply_pending_skill(s, gid),
                        )
                    )
            elif item["type"] == "language":
                for lang in item.get("options", [])[:12]:
                    controls.append(
                        ft.Button(
                            content=lang,
                            on_click=lambda e, l=lang: apply_pending_language(l),
                        )
                    )
            elif item["type"] == "tool":
                for tool in item.get("options", [])[:12]:
                    controls.append(
                        ft.Button(
                            content=tool,
                            on_click=lambda e, t=tool: apply_pending_tool(t),
                        )
                    )
            elif item["type"] == "spell":
                for spell in item.get("options", [])[:12]:
                    controls.append(
                        ft.Button(
                            content=spell,
                            on_click=lambda e, s=spell: apply_pending_spell(s),
                        )
                    )
            elif item["type"] == "module":
                controls.append(ft.Text("Ve a Módulo Clase.", color="#8EA3B0"))

            pending_actions_list.controls.append(
                pending_card(item["title"], item["description"], controls)
            )

    CREATION_STEPS = [
        {
            "title": "Identidad",
            "tab": "Identidad",
            "goal": "Define nombre, handle, nivel y una primera idea del personaje.",
            "checks": [
                ("name", "Nombre escrito"),
                ("handle", "Handle/apodo escrito"),
                ("level", "Nivel seleccionado"),
            ],
            "actions": ["refresh_identity"],
        },
        {
            "title": "Raza",
            "tab": "Identidad",
            "goal": "Elige raza y subraza/variante si corresponde. Luego aplica la raza.",
            "checks": [
                ("race", "Raza seleccionada"),
                ("race_applied", "Raza aplicada"),
            ],
            "actions": ["apply_race"],
        },
        {
            "title": "Clase",
            "tab": "Identidad / Clase",
            "goal": "Elige clase, subclase y aplica HP, salvaciones, recursos y atributo de conjuros.",
            "checks": [
                ("class", "Clase seleccionada"),
                ("class_applied", "Clase aplicada"),
            ],
            "actions": ["apply_class"],
        },
        {
            "title": "Background",
            "tab": "Identidad / Builder",
            "goal": "Elige background y aplica equipo/skills fijos. Las elecciones quedan en pendientes.",
            "checks": [
                ("background", "Background seleccionado"),
                ("background_applied", "Background aplicado"),
            ],
            "actions": ["apply_background"],
        },
        {
            "title": "Stats y elecciones",
            "tab": "Builder / Stats",
            "goal": "Revisa atributos y resuelve ASI, skills, idiomas, herramientas y opciones pendientes.",
            "checks": [
                ("abilities", "Atributos revisados"),
                ("pending", "Pendientes revisados"),
            ],
            "actions": ["refresh_builder"],
        },
        {
            "title": "Equipo",
            "tab": "Equipo",
            "goal": "Autorellena armas, aplica equipo inicial, valida competencias y calcula CA.",
            "checks": [
                ("equipment", "Equipo inicial aplicado"),
                ("armor_class", "CA calculada"),
            ],
            "actions": ["autofill_weapons", "apply_equipment"],
        },
        {
            "title": "Hechizos",
            "tab": "Hechizos",
            "goal": "Filtra por clase, añade cantrips/hechizos, sincroniza slots y marca preparados.",
            "checks": [
                ("spellcasting", "Spellcasting revisado"),
                ("spells", "Hechizos añadidos o confirmado sin hechizos"),
            ],
            "actions": ["sync_spells"],
        },
        {
            "title": "Revisión final",
            "tab": "Builder / Notas",
            "goal": "Revisa resumen, pendientes, recursos, guarda y exporta si quieres.",
            "checks": [
                ("summary", "Resumen revisado"),
                ("saved", "Personaje guardado"),
            ],
            "actions": ["copy_summary"],
        },
    ]

    def creation_step_index():
        return max(0, min(len(CREATION_STEPS) - 1, safe_int(str(state.get("creation_step", 0)), 0)))

    def set_creation_step(idx):
        update_state_from_controls()
        state["creation_step"] = max(0, min(len(CREATION_STEPS) - 1, idx))
        refresh_creation_flow()
        page.update()

    def next_creation_step(_=None):
        set_creation_step(creation_step_index() + 1)

    def prev_creation_step(_=None):
        set_creation_step(creation_step_index() - 1)

    def creation_check_status(key):
        update_state_from_controls()
        pending = builder_pending_items()
        if key == "name":
            return bool(state.get("name"))
        if key == "handle":
            return bool(state.get("handle"))
        if key == "level":
            return safe_int(str(state.get("level", 1)), 1) >= 1
        if key == "race":
            return bool(state.get("race"))
        if key == "race_applied":
            return bool(state.get("speed")) and bool(
                current_race_asi_key() and state.get("race_asi_applied") == current_race_asi_key()
            )
        if key == "class":
            return bool(state.get("char_class"))
        if key == "class_applied":
            return bool(state.get("max_hp")) and bool(state.get("proficient_saves"))
        if key == "background":
            return bool(state.get("background"))
        if key == "background_applied":
            return any("Background:" in str(item.get("notes", "")) or "Gear Pack de background" in str(item.get("notes", "")) for item in state.get("equipment", [])) or bool(state.get("proficient_skills"))
        if key == "abilities":
            return all(safe_int(str(v), 0) > 0 for v in state.get("abilities", {}).values())
        if key == "pending":
            return len(pending) == 0
        if key == "equipment":
            return bool(state.get("equipment"))
        if key == "armor_class":
            return safe_int(str(state.get("armor_class", 0)), 0) >= 10
        if key == "spellcasting":
            return bool(state.get("spellcasting_profile")) or class_dd.value in ["Barbarian", "Fighter", "Monk", "Rogue"]
        if key == "spells":
            profile = state.get("spellcasting_profile", {})
            if profile.get("type") in ["none", None] or class_dd.value in ["Barbarian", "Fighter", "Monk", "Rogue"]:
                return True
            return bool(state.get("spells")) or bool(state.get("spell_slots"))
        if key == "summary":
            return bool(builder_summary.value)
        if key == "saved":
            return bool(state.get("_meta", {}).get("saved_at"))
        return bool(state.get("creation_checklist", {}).get(key))

    def creation_progress():
        checks = []
        for step in CREATION_STEPS:
            for key, _label in step["checks"]:
                checks.append(creation_check_status(key))
        done = sum(1 for x in checks if x)
        total = len(checks)
        return done, total

    def build_button_explanation():
        return (
            "### ¿Qué hace “Construir todo”?\\n"
            "Es un botón de aplicación rápida. Toma lo que ya elegiste en Identidad y ejecuta varias acciones juntas:\\n\\n"
            "- aplica raza: velocidad, ASI fijo e idiomas fijos;\\n"
            "- aplica clase: PV, salvaciones, atributo de conjuros y recursos;\\n"
            "- aplica background: skills fijas, gear packs y equipo fijo;\\n"
            "- recalcula CA, resumen y pendientes.\\n\\n"
            "**Importante:** no decide por ti las elecciones abiertas. Por ejemplo, si una raza dice “elige +1 a un atributo”, "
            "o si una clase/background te deja elegir skills, eso queda en el panel de pendientes para resolverlo manualmente.\\n\\n"
            "En resumen: **Construir todo no crea el personaje completo desde cero; aplica automáticamente lo que ya seleccionaste**."
        )

    def refresh_creation_flow(e=None):
        update_state_from_controls()
        idx = creation_step_index()
        step = CREATION_STEPS[idx]
        creation_step_title.value = f"Paso {idx + 1}: {step['title']}"
        done, total = creation_progress()
        creation_progress_text.value = f"Progreso: {done}/{total}"

        md = []
        md.append(f"## {step['title']}")
        md.append(f"**Dónde trabajar:** {step['tab']}")
        md.append("")
        md.append(step["goal"])
        md.append("")
        md.append("### Estado del paso")
        for key, label in step["checks"]:
            md.append(f"- {'✅' if creation_check_status(key) else '⬜'} {label}")
        md.append("")
        if idx == 7:
            md.append("### Pendientes actuales")
            md.append("También puedes resolverlos con botones en **Builder → Pendientes accionables**.")
            pending = builder_pending_items()
            if pending:
                for item in pending:
                    md.append(f"- {item}")
            else:
                md.append("- No hay pendientes detectados.")
        if idx == 2:
            md.append("")
            md.append("### Nota")
            md.append("Para Evolutionist o Soulshaper, el módulo especial se activa en la pestaña **Módulo Clase**.")
        creation_step_info.value = "\n".join(md)

        checklist = []
        checklist.append("## Checklist general")
        for i, st in enumerate(CREATION_STEPS):
            step_done = all(creation_check_status(k) for k, _ in st["checks"])
            marker = "✅" if step_done else "⬜"
            current = " ← actual" if i == idx else ""
            checklist.append(f"- {marker} Paso {i + 1}: {st['title']}{current}")
        checklist.append("")
        checklist.append(build_button_explanation())
        creation_checklist_info.value = "\n".join(checklist)

    def run_creation_step_action(action):
        if action == "refresh_identity":
            refresh_identity()
        elif action == "apply_race":
            apply_race_profile()
        elif action == "apply_class":
            apply_class_profile()
        elif action == "apply_background":
            apply_background()
        elif action == "refresh_builder":
            refresh_builder()
        elif action == "autofill_weapons":
            autofill_weapon_selection()
        elif action == "apply_equipment":
            apply_starting_equipment()
        elif action == "sync_spells":
            sync_spellcasting(False)
            refresh_spellcasting_panel()
        elif action == "copy_summary":
            copy_summary_to_notes()
        refresh_creation_flow()
        page.update()

    def run_current_creation_actions(_=None):
        idx = creation_step_index()
        for action in CREATION_STEPS[idx].get("actions", []):
            run_creation_step_action(action)

    def build_all_explained(_=None):
        apply_builder_all()
        refresh_creation_flow()
        page.snack_bar = ft.SnackBar(ft.Text("Construir todo aplicado. Revisa Builder para resolver elecciones pendientes."))
        page.snack_bar.open = True
        page.update()


    def character_summary_markdown():
        update_state_from_controls()
        selected_class = get_selected(classes, class_dd.value) or {}
        mods = {k: ability_modifier(v) for k, v in state.get("abilities", {}).items()}
        lines = []
        lines.append(f"## {state.get('name') or 'Personaje sin nombre'}")
        if state.get("handle"):
            lines.append(f"**Handle:** {state.get('handle')}")
        race_text = state.get("race") or "—"
        if state.get("subrace"):
            race_text += f" ({state.get('subrace')})"
        class_text = state.get("char_class") or "—"
        if state.get("subclass"):
            class_text += f" — {state.get('subclass')}"
        lines.append(f"**Nivel:** {state.get('level', 1)} | **PB:** {fmt_mod(proficiency_bonus(state.get('level', 1)))}")
        lines.append(f"**Raza:** {race_text}")
        lines.append(f"**Clase:** {class_text}")
        lines.append(f"**Background:** {state.get('background') or '—'}")
        lines.append(f"**CA:** {state.get('armor_class')} | **PV:** {state.get('current_hp')}/{state.get('max_hp')} | **Velocidad:** {state.get('speed')} pies")
        lines.append("")
        lines.append("### Atributos")
        lines.append(", ".join([f"{ABILITIES[k]} {state['abilities'][k]} ({fmt_mod(mods[k])})" for k in ABILITIES]))
        if state.get("proficient_saves"):
            lines.append("**Salvaciones:** " + ", ".join(ABILITIES.get(k, k) for k in state.get("proficient_saves", [])))
        if state.get("proficient_skills"):
            lines.append("**Skills:** " + ", ".join(state.get("proficient_skills", [])))
        if state.get("languages"):
            lines.append("**Idiomas:** " + ", ".join(state.get("languages", [])))
        if state.get("tools"):
            lines.append("**Herramientas:** " + ", ".join(state.get("tools", [])))
        if state.get("weapons"):
            lines.append("### Armas")
            for w in state.get("weapons", []):
                lines.append(f"- {w.get('name')} | {w.get('damage')} | {w.get('notes','')}")
        if state.get("spells"):
            lines.append("### Hechizos")
            for sp in state.get("spells", []):
                lvl = "Cantrip" if sp.get("level") == 0 else f"Nv. {sp.get('level')}"
                lines.append(f"- {lvl}: {sp.get('name')}")
        return "\n".join(lines)

    def refresh_builder(e=None):
        builder_summary.value = character_summary_markdown()
        pending = builder_pending_items()
        builder_pending.value = "## Elecciones pendientes\n" + ("\n".join([f"- {x}" for x in pending]) if pending else "- Sin pendientes importantes detectados.")
        builder_status.value = f"Pendientes detectados: {len(pending)}"
        refresh_builder_choices_list()

    def copy_summary_to_notes(_=None):
        notes_tf.value = character_summary_markdown() + "\n\n" + (notes_tf.value or "")
        update_state_from_controls()
        page.snack_bar = ft.SnackBar(ft.Text("Resumen copiado al campo de notas."))
        page.snack_bar.open = True
        page.update()

    def evo_state():
        state.setdefault("evolutionist", {})
        evo = state["evolutionist"]
        evo.setdefault("augmentations", [])
        evo.setdefault("developed_upgrades", [])
        evo.setdefault("active_upgrades", [])
        evo.setdefault("ignition_active", False)
        evo.setdefault("ignited_augmentation", "")
        evo.setdefault("hp_spent_ignition", 0)
        evo.setdefault("undying_dc", 10)
        evo.setdefault("applied_profile", "")
        return evo

    def evo_is_selected():
        return (class_dd.value or "") == "Evolutionist"

    def evo_limits():
        level = safe_int(level_dd.value, 1)
        row = next((x for x in evolutionist_db.get("table", []) if x.get("level") == level), None)
        aug_max = 2 + (1 if level >= 6 else 0)
        return {
            "augmentations": aug_max,
            "developed": row.get("upgrades_developed", 0) if row else 0,
            "active": row.get("active_upgrades", 0) if row else 0,
        }

    def evo_upgrade_save_dc():
        return 8 + proficiency_bonus(safe_int(level_dd.value, 1)) + ability_mod_from_key("con")

    def evo_ignition_cost():
        level = safe_int(level_dd.value, 1)
        # Innovation level 13 reduces base cost to PB.
        if subclass_dd.value == "Method of Innovation" and level >= 13:
            base = proficiency_bonus(level)
        else:
            base = 2 + proficiency_bonus(level)
        if evo_dual_ignition_chk.value and level >= 6:
            base *= 2
        return base

    def evo_eligible_upgrades():
        evo = evo_state()
        level = safe_int(level_dd.value, 1)
        augs = set(evo.get("augmentations", []))
        result = []
        for up in evolutionist_db.get("upgrades", []):
            if level < up.get("min_level", 0):
                continue
            if any(req not in augs for req in up.get("requires", [])):
                continue
            result.append(up)
        return result

    def refresh_evo_upgrade_dropdown():
        eligible = evo_eligible_upgrades()
        names = [u["name"] for u in eligible if u["name"] not in evo_state().get("developed_upgrades", [])]
        evo_upgrade_dd.options = [dd_option(name) for name in names]
        if evo_upgrade_dd.value not in names:
            evo_upgrade_dd.value = names[0] if names else None

    def evo_item_row(name, note, remove_fn=None, activate_fn=None, deactivate_fn=None):
        buttons = []
        if activate_fn:
            buttons.append(ft.IconButton(icon=ft.Icons.CHECK, tooltip="Activar", on_click=activate_fn))
        if deactivate_fn:
            buttons.append(ft.IconButton(icon=ft.Icons.CLOSE, tooltip="Desactivar", on_click=deactivate_fn))
        if remove_fn:
            buttons.append(ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar", on_click=remove_fn))
        return ft.Container(
            content=ft.Column([
                ft.Row([ft.Text(name, expand=True, weight=ft.FontWeight.BOLD)] + buttons),
                ft.Text(note or "", color="#8EA3B0", size=12),
            ]),
            padding=8,
            border_radius=8,
            bgcolor="#101827",
        )

    def add_evo_augmentation(_=None):
        update_state_from_controls()
        if not evo_is_selected():
            page.snack_bar = ft.SnackBar(ft.Text("Este módulo se usa cuando la clase seleccionada es Evolutionist."))
            page.snack_bar.open = True
            page.update()
            return
        evo = evo_state()
        limits = evo_limits()
        name = evo_aug_dd.value
        if not name:
            return
        if name in evo["augmentations"]:
            msg = "Esa augmentation ya está agregada."
        elif len(evo["augmentations"]) >= limits["augmentations"]:
            msg = f"Límite de augmentations alcanzado: {limits['augmentations']}."
        else:
            evo["augmentations"].append(name)
            msg = f"Augmentation agregada: {name}."
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.snack_bar = ft.SnackBar(ft.Text(msg))
        page.snack_bar.open = True
        page.update()

    def remove_evo_augmentation(name):
        evo = evo_state()
        if name in evo["augmentations"]:
            evo["augmentations"].remove(name)
        # Quita upgrades que ya no cumplen requisitos.
        allowed = {u["name"] for u in evo_eligible_upgrades()}
        evo["developed_upgrades"] = [u for u in evo["developed_upgrades"] if u in allowed or not get_selected(evolutionist_db.get("upgrades", []), u)]
        evo["active_upgrades"] = [u for u in evo["active_upgrades"] if u in evo["developed_upgrades"]]
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def add_evo_upgrade(_=None):
        update_state_from_controls()
        evo = evo_state()
        limits = evo_limits()
        name = evo_upgrade_dd.value
        if not name:
            return
        if name in evo["developed_upgrades"]:
            msg = "Ese upgrade ya está desarrollado."
        elif len(evo["developed_upgrades"]) >= limits["developed"]:
            msg = f"Límite de upgrades desarrollados alcanzado: {limits['developed']}."
        else:
            evo["developed_upgrades"].append(name)
            msg = f"Upgrade desarrollado: {name}."
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.snack_bar = ft.SnackBar(ft.Text(msg))
        page.snack_bar.open = True
        page.update()

    def remove_evo_upgrade(name):
        evo = evo_state()
        if name in evo["developed_upgrades"]:
            evo["developed_upgrades"].remove(name)
        if name in evo["active_upgrades"]:
            evo["active_upgrades"].remove(name)
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def activate_evo_upgrade(name):
        evo = evo_state()
        limits = evo_limits()
        if name not in evo["developed_upgrades"]:
            return
        if name in evo["active_upgrades"]:
            return
        if len(evo["active_upgrades"]) >= limits["active"]:
            page.snack_bar = ft.SnackBar(ft.Text(f"Límite de active upgrades alcanzado: {limits['active']}."))
            page.snack_bar.open = True
            page.update()
            return
        evo["active_upgrades"].append(name)
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def deactivate_evo_upgrade(name):
        evo = evo_state()
        if name in evo["active_upgrades"]:
            evo["active_upgrades"].remove(name)
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def apply_evo_static_benefits(_=None):
        update_state_from_controls()
        if not evo_is_selected():
            page.snack_bar = ft.SnackBar(ft.Text("Selecciona Evolutionist como clase antes de aplicar beneficios."))
            page.snack_bar.open = True
            page.update()
            return
        evo = evo_state()
        level = safe_int(level_dd.value, 1)
        profile = f"{level}|{','.join(evo.get('augmentations', []))}"
        messages = []
        if evo.get("applied_profile") == profile:
            messages.append("Beneficios estáticos ya estaban aplicados para este perfil.")
        else:
            if "Core" in evo["augmentations"]:
                hp_max_tf.value = str(safe_int(hp_max_tf.value, 0) + level)
                hp_current_tf.value = str(safe_int(hp_current_tf.value, 0) + level)
                messages.append(f"Core: PV +{level}.")
            if "Leg" in evo["augmentations"]:
                speed_tf.value = str(safe_int(speed_tf.value, 30) + 10)
                messages.append("Leg: velocidad +10.")
            if "Head" in evo["augmentations"] and "Percepción" in skill_checks:
                skill_checks["Percepción"].value = True
                messages.append("Head: Percepción marcada.")
            if "Exterior" in evo["augmentations"] and not armor_dd.value:
                ac_tf.value = str(13 + ability_mod_from_key("con") + (2 if shield_dd.value else 0))
                messages.append("Exterior: CA = 13 + CON.")
            if "Arm" in evo["augmentations"] or "Growth" in evo["augmentations"]:
                if not any(w.get("name") == "Evolutionary Weapon" for w in state.get("weapons", [])):
                    state["weapons"].append({
                        "name": "Evolutionary Weapon",
                        "ability": "str",
                        "damage": "1d10",
                        "damage_type": "bludgeoning/piercing/slashing",
                        "category": "evolutionist",
                        "requirement": None,
                        "properties": ["finesse"],
                        "proficient": True,
                        "notes": "Evolutionist. Puede usar STR o DEX por finesse; mágico desde nivel 6."
                    })
                    messages.append("Evolutionary Weapon añadida.")
            evo["applied_profile"] = profile
        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(" ".join(messages) if messages else "Sin cambios."))
        page.snack_bar.open = True
        page.update()

    def start_evo_ignition(_=None):
        update_state_from_controls()
        evo = evo_state()
        if not evo_is_selected():
            page.snack_bar = ft.SnackBar(ft.Text("Selecciona Evolutionist como clase."))
            page.snack_bar.open = True
            page.update()
            return
        aug = evo_ignition_dd.value
        if not aug:
            return
        if aug not in evo.get("augmentations", []):
            page.snack_bar = ft.SnackBar(ft.Text("Solo puedes ignitar una augmentation que tengas."))
            page.snack_bar.open = True
            page.update()
            return
        cost = evo_ignition_cost()
        hp = safe_int(hp_current_tf.value, 0)
        hp_current_tf.value = str(max(0, hp - cost))
        evo["hp_spent_ignition"] = safe_int(str(evo.get("hp_spent_ignition", 0)), 0) + cost
        evo["ignition_active"] = True
        evo["ignited_augmentation"] = aug + (" + otra" if evo_dual_ignition_chk.value else "")
        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"Ignition iniciada: -{cost} PV."))
        page.snack_bar.open = True
        page.update()

    def continue_evo_ignition(_=None):
        update_state_from_controls()
        evo = evo_state()
        if not evo.get("ignition_active"):
            return
        cost = evo_ignition_cost()
        hp = safe_int(hp_current_tf.value, 0)
        hp_current_tf.value = str(max(0, hp - cost))
        evo["hp_spent_ignition"] = safe_int(str(evo.get("hp_spent_ignition", 0)), 0) + cost
        update_state_from_controls()
        refresh_all()
        page.update()

    def end_evo_ignition(_=None):
        evo = evo_state()
        evo["ignition_active"] = False
        evo["ignited_augmentation"] = ""
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def use_evo_undying(_=None):
        evo = evo_state()
        evo["undying_dc"] = safe_int(str(evo.get("undying_dc", 10)), 10) + 5
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def reset_evo_undying(_=None):
        evo = evo_state()
        evo["undying_dc"] = 10
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()
        page.update()

    def refresh_evolutionist_module(e=None):
        update_state_from_controls()
        evo = evo_state()

        if not evo_is_selected():
            evo_info.value = (
                "## Evolutionist Module\n"
                "Este módulo se activa cuando seleccionas **Evolutionist** como clase.\n\n"
                "Mientras uses otra clase, ignora esta pestaña. Más adelante lo moveremos a una vista de módulos activos."
            )
            evo_aug_list.controls.clear()
            evo_aug_list.controls.append(ft.Text("Módulo inactivo.", color="#8EA3B0"))
            evo_dev_list.controls.clear()
            evo_dev_list.controls.append(ft.Text("Módulo inactivo.", color="#8EA3B0"))
            evo_active_list.controls.clear()
            evo_active_list.controls.append(ft.Text("Módulo inactivo.", color="#8EA3B0"))
            evo_ignition_status.value = "Ignition: módulo inactivo"
            evo_undying_status.value = "Undying DC: módulo inactivo"
            return

        refresh_evo_upgrade_dropdown()
        level = safe_int(level_dd.value, 1)
        limits = evo_limits()
        selected_method = subclass_dd.value or "—"
        method = get_selected(evolutionist_db.get("methods", []), selected_method)
        method_features = []
        if method:
            method_features = [f for f in method.get("features", []) if safe_int(str(f.get("level", 0)), 0) <= level]

        md = []
        md.append("## Evolutionist Module v1")
        md.append(f"**Nivel:** {level}")
        md.append(f"**Upgrade save DC:** {evo_upgrade_save_dc()}")
        md.append(f"**Augmentations:** {len(evo.get('augmentations', []))}/{limits['augmentations']}")
        md.append(f"**Upgrades desarrollados:** {len(evo.get('developed_upgrades', []))}/{limits['developed']}")
        md.append(f"**Active upgrades:** {len(evo.get('active_upgrades', []))}/{limits['active']}")
        md.append(f"**Costo ignition actual:** {evo_ignition_cost()} PV por inicio/turno")
        md.append("")
        md.append("### Evolutionary weapons")
        md.append("- Proficient, 1d10 bludgeoning/piercing/slashing + ability modifier, finesse.")
        md.append("- +1 CA si tienes al menos una y no empuñaste arma/escudo desde el inicio de tu último turno.")
        md.append("- Desde nivel 6 cuentan como mágicas.")
        if method_features:
            md.append("")
            md.append(f"### {selected_method}")
            for f in method_features:
                md.append(f"- **Nv. {f.get('level')}: {f.get('name')}** — {f.get('summary')}")
        evo_info.value = "\n".join(md)

        evo_aug_list.controls.clear()
        if evo.get("augmentations"):
            for name in evo["augmentations"]:
                aug = get_selected(evolutionist_db.get("augmentations", []), name)
                note = (aug or {}).get("summary", "")
                evo_aug_list.controls.append(
                    evo_item_row(name, note, remove_fn=lambda e, n=name: remove_evo_augmentation(n))
                )
        else:
            evo_aug_list.controls.append(ft.Text("Sin augmentations.", color="#8EA3B0"))

        evo_dev_list.controls.clear()
        if evo.get("developed_upgrades"):
            for name in evo["developed_upgrades"]:
                up = get_selected(evolutionist_db.get("upgrades", []), name)
                note = f"{(up or {}).get('category','')} | Nv. {(up or {}).get('min_level','?')} | {(up or {}).get('summary','')}"
                evo_dev_list.controls.append(
                    evo_item_row(
                        name,
                        note,
                        remove_fn=lambda e, n=name: remove_evo_upgrade(n),
                        activate_fn=None if name in evo.get("active_upgrades", []) else (lambda e, n=name: activate_evo_upgrade(n)),
                    )
                )
        else:
            evo_dev_list.controls.append(ft.Text("Sin upgrades desarrollados.", color="#8EA3B0"))

        evo_active_list.controls.clear()
        if evo.get("active_upgrades"):
            for name in evo["active_upgrades"]:
                up = get_selected(evolutionist_db.get("upgrades", []), name)
                note = (up or {}).get("summary", "")
                evo_active_list.controls.append(
                    evo_item_row(name, note, deactivate_fn=lambda e, n=name: deactivate_evo_upgrade(n))
                )
        else:
            evo_active_list.controls.append(ft.Text("Sin active upgrades.", color="#8EA3B0"))

        status = "activa" if evo.get("ignition_active") else "inactiva"
        ignited = evo.get("ignited_augmentation") or "—"
        evo_ignition_status.value = f"Ignition: {status} | {ignited} | PV gastados: {evo.get('hp_spent_ignition', 0)}"
        evo_undying_status.value = f"Undying DC: {evo.get('undying_dc', 10)}"


    def soul_state():
        state.setdefault("soulshaper", {})
        soul = state["soulshaper"]
        soul.setdefault("aspect", "")
        soul.setdefault("second_aspect", "")
        soul.setdefault("surge_current", 0)
        soul.setdefault("surge_active", False)
        soul.setdefault("surge_damage_type", "force")
        soul.setdefault("spectral_sight_current", 0)
        soul.setdefault("meditation_used", False)
        soul.setdefault("path", "Reaper")
        soul.setdefault("path_uses_current", 0)
        soul.setdefault("soul_fragments", 0)
        soul.setdefault("manifestation_active", False)
        soul.setdefault("soulblades_active", 0)
        soul.setdefault("overdrive_active", False)
        soul.setdefault("discipline_spells_applied", False)
        soul.setdefault("applied_profile", "")
        return soul

    def soul_is_selected():
        return (class_dd.value or "") == "Soulshaper"

    def soul_row():
        level = safe_int(level_dd.value, 1)
        return next((x for x in soulshaper_db.get("table", []) if x.get("level") == level), soulshaper_db.get("table", [{}])[0] if soulshaper_db.get("table") else {})

    def soul_surge_max():
        return safe_int(str(soul_row().get("soul_surge_uses", 0)), 0)

    def soul_spectral_sight_max():
        level = safe_int(level_dd.value, 1)
        if level < 2:
            return 0
        if level >= 14:
            return "∞"
        return max(1, ability_mod_from_key("wis"))

    def soul_path_uses_max():
        return 3 if safe_int(level_dd.value, 1) >= 11 else 0

    def soul_spell_slots_text():
        row = soul_row()
        slots = row.get("slots", {})
        parts = []
        for lvl in ["1", "2", "3", "4", "5"]:
            value = safe_int(str(slots.get(lvl, 0)), 0)
            if value:
                parts.append(f"{lvl}°:{value}")
        return ", ".join(parts) if parts else "—"

    def soul_spell_save_dc():
        return 8 + proficiency_bonus(safe_int(level_dd.value, 1)) + ability_mod_from_key("wis")

    def soul_spell_attack():
        return proficiency_bonus(safe_int(level_dd.value, 1)) + ability_mod_from_key("wis")

    def soul_surge_damage():
        return f"2d10 + {safe_int(level_dd.value, 1)} {soul_damage_type_dd.value or 'force'}"

    def current_soul_discipline():
        return get_selected(soulshaper_db.get("disciplines", []), subclass_dd.value)

    def soul_discipline_spells_for_level():
        level = safe_int(level_dd.value, 1)
        disc = current_soul_discipline()
        if not disc:
            return []
        result = []
        for lvl_text, names in (disc.get("spells") or {}).items():
            req = safe_int(lvl_text, 99)
            if level >= req:
                for name in names:
                    result.append({"required_level": req, "name": name})
        return result

    def add_spell_by_name_for_soul(name, note):
        if any((sp.get("name") or "").lower() == name.lower() for sp in state.get("spells", [])):
            return False
        selected = next((s for s in spells_db if (s.get("name") or "").lower() == name.lower()), None)
        if selected:
            state["spells"].append({
                "name": selected.get("name", name),
                "level": selected.get("level", 0),
                "school": selected.get("school", ""),
                "classes": selected.get("classes", []),
                "casting_time": selected.get("casting_time", ""),
                "range": selected.get("range", ""),
                "duration": selected.get("duration", ""),
                "notes": note + " | " + selected.get("summary", ""),
            })
        else:
            state["spells"].append({
                "name": name,
                "level": "",
                "school": "",
                "classes": ["Soulshaper"],
                "casting_time": "",
                "range": "",
                "duration": "",
                "notes": note + " | Placeholder: spell not in local spell database.",
            })
        return True

    def apply_soulshaper_profile(_=None):
        update_state_from_controls()
        soul = soul_state()
        if not soul_is_selected():
            page.snack_bar = ft.SnackBar(ft.Text("Selecciona Soulshaper como clase antes de aplicar este módulo."))
            page.snack_bar.open = True
            page.update()
            return

        soul["aspect"] = soul_aspect_dd.value or soul.get("aspect") or ""
        soul["second_aspect"] = soul_second_aspect_dd.value or ""
        soul["surge_damage_type"] = soul_damage_type_dd.value or "force"
        soul["path"] = soul_path_dd.value or "Reaper"

        spellcasting_ability.value = "wis"
        if not armor_dd.value and not shield_dd.value:
            ac_tf.value = str(10 + ability_mod_from_key("dex") + ability_mod_from_key("wis"))

        profile = f"{level_dd.value}|{subclass_dd.value}|{soul.get('aspect')}|{soul.get('path')}"
        if soul.get("applied_profile") != profile:
            soul["surge_current"] = soul_surge_max()
            max_sight = soul_spectral_sight_max()
            soul["spectral_sight_current"] = max_sight if max_sight != "∞" else "∞"
            soul["path_uses_current"] = soul_path_uses_max()
            soul["meditation_used"] = False
            soul["applied_profile"] = profile

        sync_soulshaper_class_resources()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Soulshaper aplicado: CA mística, WIS casting y recursos sincronizados."))
        page.snack_bar.open = True
        page.update()

    def sync_soulshaper_class_resources():
        if not soul_is_selected():
            return
        soul = soul_state()
        resources = state.setdefault("class_resources", {})
        level = safe_int(level_dd.value, 1)

        def set_res(name, current, maximum, reset, notes):
            resources[name] = {"name": name, "current": current, "max": maximum, "reset": reset, "notes": notes}

        if level >= 3:
            set_res("Soul Surge", soul.get("surge_current", soul_surge_max()), soul_surge_max(), "Long Rest", f"Damage: {soul_surge_damage()}; DC {soul_spell_save_dc()}.")
        if level >= 2:
            max_sight = soul_spectral_sight_max()
            set_res("Spectral Sight", soul.get("spectral_sight_current", max_sight), max_sight, "Long Rest", "Emotions / Capabilities / Secrets.")
        if level >= 6:
            pool = level * 3
            used = "usado" if soul.get("meditation_used") else "disponible"
            set_res("Spiritual Meditation", used, "1", "Long Rest", f"HP max pool: {pool}.")
        if level >= 11:
            set_res("Reaper/Guardian", soul.get("path_uses_current", soul_path_uses_max()), soul_path_uses_max(), "Long Rest", soul.get("path", "Reaper"))

    def use_soul_surge(_=None):
        update_state_from_controls()
        soul = soul_state()
        current = soul.get("surge_current", soul_surge_max())
        try:
            current = int(current)
            if current > 0:
                soul["surge_current"] = current - 1
                soul["surge_active"] = True
        except Exception:
            pass
        if soul_aspect_dd.value:
            soul["aspect"] = soul_aspect_dd.value
        soul["surge_damage_type"] = soul_damage_type_dd.value or "force"
        sync_soulshaper_class_resources()
        refresh_all()
        page.update()

    def end_soul_surge(_=None):
        soul_state()["surge_active"] = False
        refresh_soulshaper_module()
        page.update()

    def reset_soul_long_rest(_=None):
        soul = soul_state()
        soul["surge_current"] = soul_surge_max()
        max_sight = soul_spectral_sight_max()
        soul["spectral_sight_current"] = max_sight if max_sight != "∞" else "∞"
        soul["meditation_used"] = False
        soul["path_uses_current"] = soul_path_uses_max()
        soul["soul_fragments"] = 0
        soul["overdrive_active"] = False
        sync_soulshaper_class_resources()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Soulshaper reiniciado como long rest."))
        page.snack_bar.open = True
        page.update()

    def use_spectral_sight(_=None):
        soul = soul_state()
        cur = soul.get("spectral_sight_current", soul_spectral_sight_max())
        if cur == "∞":
            pass
        else:
            try:
                cur = int(cur)
                if cur > 0:
                    soul["spectral_sight_current"] = cur - 1
            except Exception:
                pass
        sync_soulshaper_class_resources()
        refresh_all()
        page.update()

    def use_spiritual_meditation(_=None):
        soul_state()["meditation_used"] = True
        sync_soulshaper_class_resources()
        refresh_all()
        page.update()

    def use_reaper_guardian(_=None):
        soul = soul_state()
        cur = soul.get("path_uses_current", soul_path_uses_max())
        try:
            cur = int(cur)
            if cur > 0:
                soul["path_uses_current"] = cur - 1
        except Exception:
            pass
        sync_soulshaper_class_resources()
        refresh_all()
        page.update()

    def add_soul_fragment(_=None):
        soul = soul_state()
        soul["soul_fragments"] = safe_int(str(soul.get("soul_fragments", 0)), 0) + 1
        refresh_soulshaper_module()
        page.update()

    def spend_soul_fragment(_=None):
        soul = soul_state()
        soul["soul_fragments"] = max(0, safe_int(str(soul.get("soul_fragments", 0)), 0) - 1)
        refresh_soulshaper_module()
        page.update()

    def toggle_manifestation(_=None):
        soul = soul_state()
        soul["manifestation_active"] = not bool(soul.get("manifestation_active"))
        refresh_soulshaper_module()
        page.update()

    def conjure_soulblade(_=None):
        soul = soul_state()
        soul["soulblades_active"] = min(2, safe_int(str(soul.get("soulblades_active", 0)), 0) + 1)
        refresh_soulshaper_module()
        page.update()

    def clear_soulblades(_=None):
        soul_state()["soulblades_active"] = 0
        refresh_soulshaper_module()
        page.update()

    def toggle_soulblade_overdrive(_=None):
        soul = soul_state()
        soul["overdrive_active"] = not bool(soul.get("overdrive_active"))
        refresh_soulshaper_module()
        page.update()

    def add_soulblade_weapon(_=None):
        update_state_from_controls()
        if not any(w.get("name") == "Soulblade" for w in state.get("weapons", [])):
            state["weapons"].append({
                "name": "Soulblade",
                "ability": "wis",
                "damage": "según arma",
                "damage_type": soul_damage_type_dd.value or "force/radiant/necrotic",
                "category": "soulshaper",
                "requirement": None,
                "properties": ["soulblade"],
                "proficient": True,
                "notes": "Conjure Soulblades: usa WIS para ataque y daño; daño force/radiant/necrotic."
            })
        refresh_all()
        page.update()

    def add_soul_discipline_spells(_=None):
        update_state_from_controls()
        added = []
        for item in soul_discipline_spells_for_level():
            if add_spell_by_name_for_soul(item["name"], f"Discipline spell Nv.{item['required_level']}"):
                added.append(item["name"])
        soul_state()["discipline_spells_applied"] = True
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Discipline spells añadidos: " + (", ".join(added) if added else "ninguno nuevo.")))
        page.snack_bar.open = True
        page.update()

    def soul_aspect_summary(name):
        obj = get_selected(soulshaper_db.get("aspects", []), name)
        return obj.get("effect", "") if obj else ""

    def soul_strike_damage():
        level = safe_int(level_dd.value, 1)
        if level >= 15:
            return "2d10 + WIS"
        if level >= 10:
            return "2d8 + WIS"
        return "2d6 + WIS"

    def refresh_soulshaper_module(e=None):
        update_state_from_controls()
        soul = soul_state()

        if not soul_is_selected():
            soul_info.value = (
                "## Soulshaper Module\n"
                "Este módulo se activa cuando seleccionas **Soulshaper** como clase.\n\n"
                "Mientras uses otra clase, ignora esta pestaña. Más adelante lo moveremos a una vista de módulos activos."
            )
            soul_discipline_info.value = "Selecciona **Soulshaper** para ver disciplinas."
            soul_resources_list.controls.clear()
            soul_resources_list.controls.append(ft.Text("Módulo inactivo.", color="#8EA3B0"))
            soul_surge_status.value = "Soul Surge: módulo inactivo"
            soul_spectral_status.value = "Spectral Sight: módulo inactivo"
            soul_meditation_status.value = "Spiritual Meditation: módulo inactivo"
            soul_path_status.value = "Reaper/Guardian: módulo inactivo"
            return

        if soul_aspect_dd.value:
            soul["aspect"] = soul_aspect_dd.value
        soul["second_aspect"] = soul_second_aspect_dd.value or ""
        soul["surge_damage_type"] = soul_damage_type_dd.value or "force"
        soul["path"] = soul_path_dd.value or soul.get("path", "Reaper")

        level = safe_int(level_dd.value, 1)
        row = soul_row()
        disc = current_soul_discipline()
        spells = soul_discipline_spells_for_level()

        md = []
        md.append("## Soulshaper Module v1")
        md.append(f"**Nivel:** {level}")
        md.append(f"**Spell Save DC:** {soul_spell_save_dc()}  ")
        md.append(f"**Spell Attack:** {fmt_mod(soul_spell_attack())}  ")
        md.append(f"**Cantrips conocidos:** {row.get('cantrips_known', '—')}  ")
        md.append(f"**Spells conocidos:** {row.get('spells_known', '—')}  ")
        md.append(f"**Spell slots:** {soul_spell_slots_text()}")
        md.append(f"**Soul Surge:** {soul.get('surge_current', soul_surge_max())}/{soul_surge_max()} | Daño {soul_surge_damage()} | {'activa' if soul.get('surge_active') else 'inactiva'}")
        if soul.get("aspect"):
            md.append(f"**Aspecto:** {soul.get('aspect')} — {soul_aspect_summary(soul.get('aspect'))}")
        if level >= 20 and soul.get("second_aspect"):
            md.append(f"**Segundo aspecto:** {soul.get('second_aspect')} — {soul_aspect_summary(soul.get('second_aspect'))}")
        md.append("")
        md.append("### Spectral Sight")
        for opt in soulshaper_db.get("spectral_sight_options", []):
            md.append(f"- **{opt.get('name')}**: {opt.get('summary')}")
        soul_info.value = "\n".join(md)

        dmd = []
        dmd.append(f"## {subclass_dd.value or 'Sin disciplina'}")
        if disc:
            if spells:
                dmd.append("### Discipline spells disponibles")
                for s in spells:
                    dmd.append(f"- Nv. {s['required_level']}: {s['name']}")
            dmd.append("### Rasgos de disciplina")
            for feat in disc.get("features", []):
                if safe_int(str(feat.get("level", 0)), 0) <= level:
                    dmd.append(f"- **Nv. {feat.get('level')}: {feat.get('name')}** — {feat.get('summary')}")
        else:
            dmd.append("Elige una disciplina Soulshaper como subclase.")
        soul_discipline_info.value = "\n".join(dmd)

        soul_surge_status.value = f"Soul Surge: {soul.get('surge_current', soul_surge_max())}/{soul_surge_max()} | {'activa' if soul.get('surge_active') else 'inactiva'}"
        soul_spectral_status.value = f"Spectral Sight: {soul.get('spectral_sight_current', soul_spectral_sight_max())}/{soul_spectral_sight_max()}"
        pool = level * 3 if level >= 6 else 0
        soul_meditation_status.value = f"Spiritual Meditation: {'usada' if soul.get('meditation_used') else 'disponible'} | pool {pool} HP max"
        soul_path_status.value = f"{soul.get('path','Reaper')}: {soul.get('path_uses_current', soul_path_uses_max())}/{soul_path_uses_max()} | fragmentos: {soul.get('soul_fragments', 0)}"

        soul_resources_list.controls.clear()
        if subclass_dd.value == "Discipline of Manifestation":
            soul_resources_list.controls.append(ft.Text(f"Manifest Soul: {'activa' if soul.get('manifestation_active') else 'inactiva'}", color="#00E5FF"))
            soul_resources_list.controls.append(ft.Text(f"Soul Strike: ataque {fmt_mod(soul_spell_attack())}, daño {soul_strike_damage()} force/radiant/necrotic", color="#8EA3B0"))
        if subclass_dd.value == "Discipline of Soulblades":
            soul_resources_list.controls.append(ft.Text(f"Soulblades activas: {soul.get('soulblades_active', 0)}/2", color="#00E5FF"))
            soul_resources_list.controls.append(ft.Text(f"Overdrive: {'activo' if soul.get('overdrive_active') else 'inactivo'}", color="#8EA3B0"))
        if subclass_dd.value == "Discipline of Witchcraft":
            soul_resources_list.controls.append(ft.Text("Spectral Brand: usa class resource para trackear uso activo.", color="#00E5FF"))
        if subclass_dd.value == "Discipline of Soothsaying":
            soul_resources_list.controls.append(ft.Text("Spiritual Visions: 3 visiones por seance, short/long rest.", color="#00E5FF"))


    def available_magic_item_slots(level=None):
        level = safe_int(level_dd.value, 1) if level is None else level
        return 2 + level

    def magic_item_required_slots(rarity, requires_attunement=False):
        table = {
            "Common": 1,
            "Uncommon": 2,
            "Rare": 4,
            "Very Rare": 6,
            "Legendary": 8,
        }
        return table.get(rarity, 0) + (1 if requires_attunement else 0)

    def severed_soul_dc():
        update_state_from_controls()
        return 10 + (5 * safe_int(str(state.get("revivals", 0)), 0)) + safe_int(str(state.get("severed_soul_penalty", 0)), 0)

    def edge_result_text(roll, has_edge, opponent_edge):
        try:
            roll = int(roll)
        except Exception:
            roll = 0
        if has_edge and opponent_edge:
            return f"Resultado base: {roll}. Edge cancelado."
        if has_edge:
            return f"Resultado: {roll} + 1d4."
        if opponent_edge:
            return f"Resultado: {roll} - 1d4."
        return f"Resultado base: {roll}."

    def rules_markdown():
        if not rules_db:
            return "No hay reglas cargadas."
        md = []
        md.append("## Crystalpunk Rules v1")
        md.append("### Skills")
        for r in rules_db.get("skills", {}).get("replacements", []):
            md.append(f"- **{r.get('old')} → {r.get('new')}**: {r.get('summary')}")
        for a in rules_db.get("skills", {}).get("adjustments", []):
            md.append(f"- **{a.get('skill')}**: {a.get('summary')}")
        md.append("")
        md.append("### Resting")
        sr = rules_db.get("resting", {}).get("short_rest", {})
        lr = rules_db.get("resting", {}).get("long_rest", {})
        md.append(f"- **Short rest:** {sr.get('duration')}; usos antes de long rest: {sr.get('uses_before_long_rest')}.")
        md.append(f"- **Long rest:** {lr.get('duration')} en zona civilizada/segura; recupera {lr.get('hit_dice_recovered')} y agotamiento queda en 0.")
        md.append("")
        md.append("### Magic Item Slots")
        md.append(f"- Slots disponibles: **2 + nivel**. En este personaje: **{available_magic_item_slots()}**.")
        for item in rules_db.get("magic_item_slots", {}).get("slot_requirements", []):
            pre = item.get("prerequisite") or "sin requisito"
            md.append(f"- **{item.get('rarity')}**: {item.get('slots_required')} slots, {pre}. +1 si requiere attunement.")
        md.append("- Utility slot inicial: meeting stone, bag of holding y un common non-consumable.")
        md.append("")
        md.append("### Resurrection")
        md.append(f"- Severed Soul DC actual: **{severed_soul_dc()}**.")
        md.append("- Soul Exchange y Blaze of Glory quedan como reglas opcionales visibles, no automatizadas del todo todavía.")
        md.append("")
        md.append("### Edge Die")
        md.append("- Edge Die: **d4**. Se suma si tienes edge; se resta si el rival tiene edge; si ambos tienen edge, se cancela.")
        return "\n".join(md)

    def get_filtered_spells():
        cls = spell_filter_class_dd.value or "Todas"
        lvl = spell_filter_level_dd.value or "Todos"
        result = []
        for sp in spells_db:
            if cls != "Todas" and cls not in sp.get("classes", []):
                continue
            if lvl != "Todos" and safe_int(lvl, -1) != sp.get("level"):
                continue
            result.append(sp)
        return result

    def refresh_spell_dropdown(e=None):
        filtered = get_filtered_spells()
        valid_names = [sp["name"] for sp in filtered]
        spell_dd.options = [dd_option(name) for name in valid_names]
        if spell_dd.value not in valid_names:
            spell_dd.value = valid_names[0] if valid_names else None
        selected = get_selected(spells_db, spell_dd.value)
        if selected:
            spell_level_dd.value = str(selected.get("level", 0))
        refresh_spell_info()

    def full_caster_slots(level):
        table = {
            1: [2],
            2: [3],
            3: [4, 2],
            4: [4, 3],
            5: [4, 3, 2],
            6: [4, 3, 3],
            7: [4, 3, 3, 1],
            8: [4, 3, 3, 2],
            9: [4, 3, 3, 3, 1],
            10: [4, 3, 3, 3, 2],
            11: [4, 3, 3, 3, 2, 1],
            12: [4, 3, 3, 3, 2, 1],
            13: [4, 3, 3, 3, 2, 1, 1],
            14: [4, 3, 3, 3, 2, 1, 1],
            15: [4, 3, 3, 3, 2, 1, 1, 1],
            16: [4, 3, 3, 3, 2, 1, 1, 1],
            17: [4, 3, 3, 3, 2, 1, 1, 1, 1],
            18: [4, 3, 3, 3, 3, 1, 1, 1, 1],
            19: [4, 3, 3, 3, 3, 2, 1, 1, 1],
            20: [4, 3, 3, 3, 3, 2, 2, 1, 1],
        }
        values = table.get(max(1, min(20, level)), [])
        return {str(i + 1): values[i] for i in range(len(values)) if values[i]}

    def half_caster_slots(level):
        table = {
            1: [],
            2: [2],
            3: [3],
            4: [3],
            5: [4, 2],
            6: [4, 2],
            7: [4, 3],
            8: [4, 3],
            9: [4, 3, 2],
            10: [4, 3, 2],
            11: [4, 3, 3],
            12: [4, 3, 3],
            13: [4, 3, 3, 1],
            14: [4, 3, 3, 1],
            15: [4, 3, 3, 2],
            16: [4, 3, 3, 2],
            17: [4, 3, 3, 3, 1],
            18: [4, 3, 3, 3, 1],
            19: [4, 3, 3, 3, 2],
            20: [4, 3, 3, 3, 2],
        }
        values = table.get(max(1, min(20, level)), [])
        return {str(i + 1): values[i] for i in range(len(values)) if values[i]}

    def warlock_pact_slots(level):
        level = max(1, min(20, level))
        if level == 1:
            return {"pact": {"slot_level": 1, "max": 1}}
        if level == 2:
            return {"pact": {"slot_level": 1, "max": 2}}
        if level <= 4:
            return {"pact": {"slot_level": 2, "max": 2}}
        if level <= 6:
            return {"pact": {"slot_level": 3, "max": 2}}
        if level <= 8:
            return {"pact": {"slot_level": 4, "max": 2}}
        if level <= 10:
            return {"pact": {"slot_level": 5, "max": 2}}
        if level <= 16:
            return {"pact": {"slot_level": 5, "max": 3}}
        return {"pact": {"slot_level": 5, "max": 4}}

    def soulshaper_slots_from_table():
        row = soul_row() if "soul_row" in globals() or True else {}
        slots = {}
        try:
            for lvl, amount in (row.get("slots", {}) or {}).items():
                amount = safe_int(str(amount), 0)
                if amount:
                    slots[str(lvl)] = amount
        except Exception:
            pass
        return slots

    def spellcasting_class_profile():
        cls = class_dd.value or ""
        sub = subclass_dd.value or ""
        level = safe_int(level_dd.value, 1)
        profiles = {
            "Bard": {"type": "full", "ability": "cha", "mode": "known", "cantrips": 2 + (1 if level >= 4 else 0) + (1 if level >= 10 else 0), "known": None},
            "Cleric": {"type": "full", "ability": "wis", "mode": "prepared", "cantrips": 3 + (1 if level >= 4 else 0) + (1 if level >= 10 else 0), "known": "all prepared list"},
            "Druid": {"type": "full", "ability": "wis", "mode": "prepared", "cantrips": 2 + (1 if level >= 4 else 0) + (1 if level >= 10 else 0), "known": "all prepared list"},
            "Paladin": {"type": "half", "ability": "cha", "mode": "prepared", "cantrips": 0, "known": "prepared list"},
            "Ranger": {"type": "half", "ability": "wis", "mode": "known", "cantrips": 0, "known": None},
            "Sorcerer": {"type": "full", "ability": "cha", "mode": "known", "cantrips": 4 + (1 if level >= 4 else 0) + (1 if level >= 10 else 0), "known": None},
            "Warlock": {"type": "pact", "ability": "cha", "mode": "known", "cantrips": 2 + (1 if level >= 4 else 0) + (1 if level >= 10 else 0), "known": None},
            "Wizard": {"type": "full", "ability": "int", "mode": "prepared", "cantrips": 3 + (1 if level >= 4 else 0) + (1 if level >= 10 else 0), "known": "spellbook"},
            "Soulshaper": {"type": "soulshaper", "ability": "wis", "mode": "known", "cantrips": soul_row().get("cantrips_known", 0), "known": soul_row().get("spells_known", 0)},
        }
        if cls == "Evolutionist" and sub == "Method of Infusion":
            return {"type": "manual", "ability": "cha", "mode": "known", "cantrips": "manual", "known": "manual", "note": "Method of Infusion usa lanzamiento parcial; por ahora deja slots manuales si tu mesa lo requiere."}
        return profiles.get(cls, {"type": "none", "ability": spellcasting_ability.value or "cha", "mode": "none", "cantrips": 0, "known": 0})

    def spell_slot_maxes():
        profile = spellcasting_class_profile()
        level = safe_int(level_dd.value, 1)
        t = profile.get("type")
        if t == "full":
            return full_caster_slots(level)
        if t == "half":
            return half_caster_slots(level)
        if t == "pact":
            return warlock_pact_slots(level)
        if t == "soulshaper":
            return soulshaper_slots_from_table()
        return {}

    def sync_spellcasting(reset=False):
        update_state_from_controls()
        profile = spellcasting_class_profile()
        spellcasting_ability.value = profile.get("ability", spellcasting_ability.value or "cha")
        state["spellcasting_profile"] = profile

        maxes = spell_slot_maxes()
        key = f"{class_dd.value}|{subclass_dd.value}|{level_dd.value}|{profile.get('type')}"
        slots = state.setdefault("spell_slots", {})
        changed = state.get("spell_slot_profile") != key

        if profile.get("type") == "pact":
            pact = maxes.get("pact", {})
            old = slots.get("pact", {})
            slots.clear()
            slots["pact"] = {
                "current": pact.get("max", 0) if reset or changed else old.get("current", pact.get("max", 0)),
                "max": pact.get("max", 0),
                "slot_level": pact.get("slot_level", 1),
                "kind": "pact",
            }
        else:
            # Preserve manually added slots if maxes doesn't include them.
            for lvl, maxv in maxes.items():
                old = slots.get(str(lvl), {})
                slots[str(lvl)] = {
                    "current": maxv if reset or changed else old.get("current", maxv),
                    "max": maxv,
                    "kind": "normal",
                }
            for lvl in list(slots.keys()):
                if lvl not in maxes and slots.get(lvl, {}).get("kind") != "manual":
                    slots.pop(lvl, None)

        state["spell_slot_profile"] = key

    def add_manual_spell_slot(_=None):
        update_state_from_controls()
        lvl = str(spell_slot_level_dd.value or "1")
        maxv = max(0, safe_int(spell_slot_max_tf.value, 1))
        state.setdefault("spell_slots", {})[lvl] = {"current": maxv, "max": maxv, "kind": "manual"}
        refresh_spellcasting_panel()
        page.update()

    def adjust_spell_slot(lvl, delta):
        update_state_from_controls()
        slot = state.setdefault("spell_slots", {}).get(str(lvl))
        if not slot:
            return
        cur = safe_int(str(slot.get("current", 0)), 0)
        maxv = safe_int(str(slot.get("max", 0)), 0)
        slot["current"] = max(0, min(maxv, cur + delta))
        refresh_spellcasting_panel()
        page.update()

    def reset_spell_slots(_=None):
        sync_spellcasting(reset=True)
        refresh_spellcasting_panel()
        page.snack_bar = ft.SnackBar(ft.Text("Spell slots reiniciados."))
        page.snack_bar.open = True
        page.update()

    def use_current_class_filter(_=None):
        current = class_dd.value or "Todas"
        if current in ["Barbarian", "Fighter", "Monk", "Rogue", "Evolutionist"]:
            current = "Todas" if current != "Evolutionist" or subclass_dd.value != "Method of Infusion" else "Sorcerer"
        spell_filter_class_dd.value = current if current else "Todas"
        refresh_spell_options()
        page.update()

    def filtered_spell_db():
        class_filter = spell_filter_class_dd.value or "Todas"
        level_filter = spell_filter_level_dd.value or "Todos"
        result = []
        for spell in spells_db:
            if class_filter != "Todas" and class_filter not in spell.get("classes", []):
                continue
            if level_filter != "Todos" and safe_int(str(spell.get("level", 0)), 0) != safe_int(level_filter, 0):
                continue
            result.append(spell)
        return sorted(result, key=lambda s: (safe_int(str(s.get("level", 0)), 0), s.get("name", "")))

    def refresh_spell_options(e=None):
        spells = filtered_spell_db()
        old = spell_dd.value
        spell_dd.options = [dd_option(s["name"]) for s in spells]
        if old in [s["name"] for s in spells]:
            spell_dd.value = old
        else:
            spell_dd.value = spells[0]["name"] if spells else None
        selected = get_selected(spells_db, spell_dd.value)
        if selected:
            spell_level_dd.value = str(selected.get("level", 0))
        spell_data_status.value = f"Hechizos cargados desde JSON: {len(spells_db)} | visibles con filtro: {len(spells)}"
        refresh_spell_info()
        refresh_spell_catalog()

    def show_all_spells(_=None):
        spell_filter_class_dd.value = "Todas"
        spell_filter_level_dd.value = "Todos"
        spell_catalog_search.value = ""
        refresh_spell_options()
        page.update()

    def spell_catalog_items():
        query = (spell_catalog_search.value or "").strip().lower()
        items = filtered_spell_db()
        if query:
            filtered = []
            for sp in items:
                haystack = " ".join([
                    sp.get("name", ""),
                    sp.get("school", ""),
                    " ".join(sp.get("classes", []) or []),
                    sp.get("summary", ""),
                    " ".join(sp.get("tags", []) or []),
                ]).lower()
                if query in haystack:
                    filtered.append(sp)
            items = filtered
        return items

    def select_spell_from_catalog(name):
        spell_dd.value = name
        selected = get_selected(spells_db, name)
        if selected:
            spell_level_dd.value = str(selected.get("level", 0))
            spell_selected_detail.value = spell_detail_markdown(selected)
        refresh_spell_info()
        page.snack_bar = ft.SnackBar(ft.Text(f"Viendo: {name}"))
        page.snack_bar.open = True
        page.update()

    def add_spell_from_catalog(name):
        spell_dd.value = name
        selected = get_selected(spells_db, name)
        if selected:
            spell_level_dd.value = str(selected.get("level", 0))
        add_spell()

    def refresh_spell_catalog(e=None):
        spell_catalog_list.controls.clear()
        items = spell_catalog_items()
        spell_data_status.value = f"Hechizos cargados desde JSON: {len(spells_db)} | visibles: {len(items)}"
        if not spells_db:
            spell_catalog_list.controls.append(
                ft.Container(
                    content=ft.Text("No hay hechizos cargados. Revisa que data/spells.json exista junto a app.py.", color="#FF3B7F"),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )
            return
        if not items:
            spell_catalog_list.controls.append(
                ft.Container(
                    content=ft.Text("No se encontraron hechizos con ese filtro.", color="#8EA3B0"),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )
            return
        for sp in items[:80]:
            lvl = "Cantrip" if safe_int(str(sp.get("level", 0)), 0) == 0 else f"Nivel {sp.get('level')}"
            spell_catalog_list.controls.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(sp.get("name", ""), expand=True, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                            ft.Text(lvl, color="#FF3B7F"),
                        ]),
                        ft.Text(f"{sp.get('school','')} | Clases: {', '.join(sp.get('classes', []))}", color="#8EA3B0", size=12),
                        ft.Text(sp.get("summary", ""), color="#8EA3B0", size=12),
                        ft.Row([
                            ft.Button(content="Ver", on_click=lambda e, n=sp.get("name"): select_spell_from_catalog(n)),
                            ft.Button(content="Añadir", on_click=lambda e, n=sp.get("name"): add_spell_from_catalog(n)),
                        ], wrap=True),
                    ]),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )

    def toggle_spell_prepared(idx):
        update_state_from_controls()
        if 0 <= idx < len(state.get("spells", [])):
            state["spells"][idx]["prepared"] = not bool(state["spells"][idx].get("prepared", True))
        refresh_spells()
        refresh_spellcasting_panel()
        page.update()

    def spell_counts():
        spells = state.get("spells", [])
        cantrips = [s for s in spells if safe_int(str(s.get("level", 0)), 0) == 0]
        leveled = [s for s in spells if safe_int(str(s.get("level", 0)), 0) > 0]
        prepared = [s for s in leveled if s.get("prepared", True)]
        return {"cantrips": len(cantrips), "leveled": len(leveled), "prepared": len(prepared), "total": len(spells)}

    def refresh_spellcasting_panel(e=None):
        sync_spellcasting(reset=False)
        profile = spellcasting_class_profile()
        counts = spell_counts()
        ability = profile.get("ability", spellcasting_ability.value or "cha")
        mod = ability_modifier(safe_int(str(state.get("abilities", {}).get(ability, 10)), 10))
        pb = proficiency_bonus(safe_int(level_dd.value, 1))
        dc = 8 + pb + mod
        atk = pb + mod

        spell_save_dc_text.value = f"CD: {dc}"
        spell_attack_text.value = f"Ataque: {fmt_mod(atk)}"

        md = []
        md.append("## Spellcasting v2")
        md.append(f"**Clase:** {class_dd.value or '—'}")
        md.append(f"**Tipo:** {profile.get('type', '—')}")
        md.append(f"**Modo:** {profile.get('mode', '—')}")
        md.append(f"**Atributo:** {ABILITIES.get(ability, ability)}")
        md.append(f"**CD:** {dc}  ")
        md.append(f"**Ataque de conjuro:** {fmt_mod(atk)}")
        md.append(f"**Cantrips:** {counts['cantrips']} / {profile.get('cantrips', '—')}")
        known = profile.get("known", "—")
        if known is not None:
            md.append(f"**Hechizos conocidos/preparados:** {counts['leveled']} / {known}")
        else:
            md.append(f"**Hechizos añadidos:** {counts['leveled']}")
        if profile.get("note"):
            md.append("")
            md.append(f"**Nota:** {profile.get('note')}")
        if spell_rules_db.get("altered_spells"):
            md.append("")
            md.append("### Alteraciones Crystalpunk")
            for item in spell_rules_db.get("altered_spells", []):
                md.append(f"- **{item.get('name')}**: {item.get('summary')}")
        spellcasting_auto_info.value = "\n".join(md)

        parts = []
        slots = state.get("spell_slots", {})
        for lvl, slot in sorted(slots.items(), key=lambda x: 99 if x[0] == "pact" else safe_int(str(x[0]), 0)):
            if lvl == "pact":
                parts.append(f"Pact {slot.get('current')}/{slot.get('max')} Nv.{slot.get('slot_level')}")
            else:
                parts.append(f"Nv.{lvl} {slot.get('current')}/{slot.get('max')}")
        spell_slots_status.value = "Slots: " + (", ".join(parts) if parts else "—")
        spell_known_status.value = f"Cantrips {counts['cantrips']} | Conjuros {counts['leveled']} | Preparados {counts['prepared']}"

        spell_slots_list.controls.clear()
        if not slots:
            spell_slots_list.controls.append(ft.Text("Sin slots automáticos. Puedes añadir slots manuales.", color="#8EA3B0"))
        for lvl, slot in sorted(slots.items(), key=lambda x: 99 if x[0] == "pact" else safe_int(str(x[0]), 0)):
            title = f"Pact Magic Nv.{slot.get('slot_level')}" if lvl == "pact" else f"Slot nivel {lvl}"
            spell_slots_list.controls.append(
                ft.Container(
                    content=ft.Row([
                        ft.Text(title, expand=True, weight=ft.FontWeight.BOLD),
                        ft.Text(f"{slot.get('current')}/{slot.get('max')}", width=80, color="#00E5FF"),
                        ft.IconButton(icon=ft.Icons.REMOVE, tooltip="Gastar", on_click=lambda e, l=lvl: adjust_spell_slot(l, -1)),
                        ft.IconButton(icon=ft.Icons.ADD, tooltip="Recuperar", on_click=lambda e, l=lvl: adjust_spell_slot(l, 1)),
                    ]),
                    padding=8,
                    border_radius=8,
                    bgcolor="#101827",
                )
            )


    def spell_detail_markdown(selected):
        if not selected:
            return "Presiona **Ver** en un hechizo para mostrar aquí su detalle."
        md = []
        md.append(f"### {selected.get('name')}")
        lvl = "Cantrip" if selected.get("level") == 0 else f"Nivel {selected.get('level')}"
        md.append(f"**{lvl} — {selected.get('school', '—')}**")
        md.append(f"**Clases:** {', '.join(selected.get('classes', []))}")
        md.append("")
        md.append(f"**Tiempo:** {selected.get('casting_time', '—')}  ")
        md.append(f"**Rango:** {selected.get('range', '—')}  ")
        md.append(f"**Componentes:** {', '.join(selected.get('components', [])) or '—'}  ")
        md.append(f"**Duración:** {selected.get('duration', '—')}")
        if selected.get("material"):
            md.append(f"**Material:** {selected.get('material')}")
        if selected.get("concentration"):
            md.append("**Concentración:** Sí")
        if selected.get("ritual"):
            md.append("**Ritual:** Sí")
        if selected.get("damage"):
            md.append(f"**Daño:** {selected.get('damage')}")
        md.append("")
        md.append(selected.get("summary", ""))
        if selected.get("summary_en"):
            md.append("")
            md.append(f"**Original EN:** {selected.get('summary_en')}")
        if selected.get("tags"):
            md.append("")
            md.append("**Tags:** " + ", ".join(selected.get("tags", [])))
        if selected.get("source_page"):
            md.append(f"**Página:** {selected.get('source_page')}")
        return "\n\n".join(md)

    def refresh_spell_info(e=None):
        selected = get_selected(spells_db, spell_dd.value)
        if not selected:
            spell_info.value = "No hay hechizos para el filtro actual."
            spell_selected_detail.value = "Presiona **Ver** en un hechizo para mostrar aquí su detalle."
            return
        detail = spell_detail_markdown(selected)
        spell_info.value = detail
        spell_selected_detail.value = detail

    def req_to_text(req):
        if not req:
            return "—"
        return ", ".join(f"{ABILITIES.get(k, k).capitalize()} {v}" for k, v in req.items())

    def weapon_category_label(w):
        return w.get("category_es") or w.get("category", "—")

    def weapon_damage_type_label(w):
        return w.get("damage_type_es") or w.get("damage_type", "—")

    def weapon_properties_label(w):
        props = w.get("properties_es") or w.get("properties", [])
        return ", ".join(props) if props else "—"

    def weapon_notes_from_data(w):
        if not w:
            return ""
        parts = [
            f"Categoría: {weapon_category_label(w)}",
            f"Tipo: {weapon_damage_type_label(w)}",
            f"Propiedades: {weapon_properties_label(w)}",
            f"Requisito: {req_to_text(w.get('requirement'))}",
            f"Precio: {w.get('price_range_gp','—')} gp",
        ]
        if w.get("special"):
            parts.append(f"Especial: {w.get('special')}")
        return " | ".join(parts)

    def fill_weapon_from_dropdown(e=None):
        w = get_selected(weapons_db, weapon_quick_dd.value)
        if not w:
            return
        weapon_name.value = w.get("name", "")
        weapon_damage.value = w.get("damage", "")
        weapon_ability.value = w.get("suggested_ability", "dex")
        weapon_notes.value = weapon_notes_from_data(w)
        page.update()

    def class_equipment_profile(class_name=None):
        class_name = class_name or class_dd.value or ""
        profiles = {
            "Barbarian": {"armor": ["light", "medium", "shield"], "weapons": ["simple", "martial"], "focus": None},
            "Bard": {"armor": ["light"], "weapons": ["simple", "selected martial"], "focus": "Runetech Guitar"},
            "Cleric": {"armor": ["light", "medium", "shield"], "weapons": ["simple"], "focus": "Runic Symbol"},
            "Druid": {"armor": ["light", "medium", "shield"], "weapons": ["simple"], "focus": "Wooden Staff"},
            "Fighter": {"armor": ["light", "medium", "heavy", "shield"], "weapons": ["simple", "martial"], "focus": None},
            "Monk": {"armor": [], "weapons": ["simple", "selected martial"], "focus": None},
            "Paladin": {"armor": ["light", "medium", "heavy", "shield"], "weapons": ["simple", "martial"], "focus": "Runic Symbol"},
            "Ranger": {"armor": ["light", "medium", "shield"], "weapons": ["simple", "martial"], "focus": "Component Pouch"},
            "Rogue": {"armor": ["light"], "weapons": ["simple", "selected martial"], "focus": None},
            "Sorcerer": {"armor": [], "weapons": ["simple"], "focus": "Arcane Crystal"},
            "Warlock": {"armor": ["light"], "weapons": ["simple"], "focus": "Arcane Rod"},
            "Wizard": {"armor": [], "weapons": ["simple"], "focus": "Spellbook"},
            "Evolutionist": {"armor": ["light", "medium", "shield"], "weapons": ["simple"], "focus": None},
            "Soulshaper": {"armor": [], "weapons": ["simple"], "focus": "Component Pouch"},
        }
        profile = profiles.get(class_name, {"armor": [], "weapons": ["simple"], "focus": None})
        # Arm augmentation gives martial weapon proficiency in the Evolutionist module.
        try:
            if class_name == "Evolutionist" and "Arm" in state.get("evolutionist", {}).get("augmentations", []):
                profile = {**profile, "weapons": ["simple", "martial"]}
        except Exception:
            pass
        return profile

    def armor_is_proficient(armor_item):
        if not armor_item:
            return True
        allowed = class_equipment_profile().get("armor", [])
        return armor_item.get("type") in allowed

    def shield_is_proficient():
        return "shield" in class_equipment_profile().get("armor", [])

    def weapon_requirement_ok(weapon):
        if not weapon:
            return True, ""
        req = weapon.get("requirement") or {}
        missing = []
        for ability, minimum in req.items():
            score = safe_int(ability_fields.get(ability, ft.TextField(value="10")).value, 10)
            if score < minimum:
                missing.append(f"{ABILITIES.get(ability, ability)} {minimum}+")
        if missing:
            return False, "Requisito faltante: " + ", ".join(missing)
        return True, ""

    def weapon_is_proficient(weapon):
        if not weapon:
            return False, "Arma no encontrada."
        allowed = class_equipment_profile().get("weapons", [])
        category = weapon.get("category", "")
        name = weapon.get("name", "")

        if "simple" in allowed and category.startswith("simple"):
            return True, "Competente: arma simple."
        if "martial" in allowed and category.startswith("martial"):
            return True, "Competente: arma marcial."
        if "selected martial" in allowed and category.startswith("martial"):
            selected_names = {
                "Katana", "Sabre", "Dueling Blade", "Tactical Sword", "Street Sidearm",
                "Precision Rifle", "Throwing Knife", "Machete"
            }
            if name in selected_names:
                return True, "Competente: arma marcial compatible por perfil parcial."
            return False, "Tu clase tiene competencias marciales parciales; confirma con el DM."
        return False, "No parece competente con esta arma."

    def item_exists_in_inventory(name):
        return any(item.get("name") == name for item in state.get("equipment", []))

    def add_inventory_item(name, qty=1, notes="", merge=True):
        if not name:
            return False
        state.setdefault("equipment", [])
        if merge:
            for item in state["equipment"]:
                if item.get("name") == name and item.get("notes") == notes:
                    item["qty"] = safe_int(str(item.get("qty", 1)), 1) + qty
                    return True
        if merge and item_exists_in_inventory(name):
            return False
        state["equipment"].append({"name": name, "qty": qty, "notes": notes})
        return True

    def add_weapon_by_name(name, source_note="Equipo inicial"):
        weapon = get_selected(weapons_db, name)
        if not weapon:
            return False, "Arma no encontrada."
        prof, prof_msg = weapon_is_proficient(weapon)
        req_ok, req_msg = weapon_requirement_ok(weapon)
        if not req_ok:
            return False, req_msg
        if any(w.get("name") == name for w in state.get("weapons", [])):
            return False, "Ya estaba agregada."
        state.setdefault("weapons", []).append({
            "name": weapon.get("name", ""),
            "ability": weapon.get("suggested_ability", "dex"),
            "damage": weapon.get("damage", ""),
            "damage_type": weapon.get("damage_type", ""),
            "category": weapon.get("category", ""),
            "requirement": weapon.get("requirement"),
            "properties": weapon.get("properties", []),
            "proficient": bool(prof),
            "notes": f"{source_note} | {weapon_category_label(weapon)} | {weapon_properties_label(weapon)} | {prof_msg}",
        })
        return True, prof_msg

    def suggested_armor():
        profile = class_equipment_profile()
        allowed = profile.get("armor", [])
        if not allowed:
            return None, None, "Sin competencia de armadura."
        best = None
        best_ac = -99
        old_armor = armor_dd.value
        old_shield = shield_dd.value
        for armor in armor_db:
            if armor.get("type") == "shield":
                continue
            if armor.get("type") not in allowed:
                continue
            armor_dd.value = armor.get("name")
            shield_dd.value = "Tactical Shield" if "shield" in allowed else ""
            ac = calculate_armor_class()
            if ac > best_ac:
                best_ac = ac
                best = armor
        armor_dd.value = old_armor
        shield_dd.value = old_shield
        if best:
            return best, ("Tactical Shield" if "shield" in allowed else ""), f"{best.get('name')} con CA estimada {best_ac}"
        return None, None, "No hay armadura sugerida."

    def apply_suggested_armor(_=None):
        update_state_from_controls()
        armor, shield, msg = suggested_armor()
        if armor:
            armor_dd.value = armor.get("name")
            shield_dd.value = shield or ""
            apply_armor()
        else:
            page.snack_bar = ft.SnackBar(ft.Text(msg))
            page.snack_bar.open = True
            page.update()

    def gear_pack_limit():
        strength = safe_int(ability_fields["str"].value, 10)
        return 3 if strength >= 13 else 2

    def current_gear_packs():
        names = {g.get("name") for g in gear_db if "pack" in str(g.get("category", "")).lower()}
        return [item for item in state.get("equipment", []) if item.get("name") in names and item.get("name") != "Casual Gear"]

    def add_background_gear_packs():
        bg = get_selected(backgrounds, background_dd.value)
        added = []
        if not bg:
            return added
        for pack in bg.get("gear_packs", []) or []:
            if pack == "Casual Gear":
                continue
            if add_inventory_item(pack, 1, f"Gear Pack de background: {bg.get('name')}", merge=True):
                added.append(pack)
        if add_inventory_item("Casual Gear", 1, "Gear inicial; no cuenta contra el límite de gear packs.", merge=True):
            added.append("Casual Gear")
        return added

    def add_starter_magic_items():
        added = []
        for item in ["Meeting Stone", "Bag of Holding"]:
            if add_inventory_item(item, 1, "Starter utility magic item; no consume magic item slots.", merge=True):
                added.append(item)
        if add_inventory_item("Common Magic Item", 1, "Elegir un common magic item no consumible.", merge=True):
            added.append("Common Magic Item")
        return added

    def add_focus_if_needed():
        focus = equipment_focus_dd.value
        if not focus:
            focus = class_equipment_profile().get("focus")
        if focus:
            return add_inventory_item(focus, 1, "Foco/herramienta de lanzamiento sugerido por clase.", merge=True)
        return False

    def apply_starting_equipment(_=None):
        update_state_from_controls()
        messages = []

        # Gear packs + casual gear.
        packs = add_background_gear_packs()
        if packs:
            messages.append("Packs: " + ", ".join(packs))

        # Selected weapons or shield.
        for selected in [equipment_weapon_1_dd.value, equipment_weapon_2_dd.value]:
            if not selected:
                continue
            if selected == "Tactical Shield":
                if shield_is_proficient():
                    shield_dd.value = "Tactical Shield"
                    add_inventory_item("Tactical Shield", 1, "Escudo inicial equipado.", merge=True)
                    messages.append("Escudo equipado.")
                else:
                    messages.append("Escudo omitido: no competente.")
                continue
            ok, msg = add_weapon_by_name(selected, "Equipo inicial")
            messages.append(f"{selected}: {msg}")

        # Armor and focus.
        armor, shield, armor_msg = suggested_armor()
        if armor:
            armor_dd.value = armor.get("name")
            if shield and not shield_dd.value:
                shield_dd.value = shield
            ac_tf.value = str(calculate_armor_class())
            add_inventory_item(armor.get("name"), 1, "Armadura inicial sugerida.", merge=True)
            if shield:
                add_inventory_item(shield, 1, "Escudo inicial sugerido.", merge=True)
            messages.append("Armadura: " + armor_msg)
        else:
            messages.append("Armadura: " + armor_msg)

        if add_focus_if_needed():
            messages.append("Foco de lanzamiento añadido.")

        starter = add_starter_magic_items()
        if starter:
            messages.append("Starter magic items añadidos.")

        add_inventory_item("Gem Case", 1, equipment_money_roll_tf.value or "1d100 x 5 gp", merge=True)
        messages.append("Gem case añadido.")

        update_state_from_controls()
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(" | ".join(messages)[:900]))
        page.snack_bar.open = True
        page.update()

    def validate_equipment():
        update_state_from_controls()
        lines = []
        profile = class_equipment_profile()
        lines.append(f"## Validación de equipo")
        lines.append(f"**Clase:** {class_dd.value or '—'}")
        lines.append(f"**Armor prof.:** {', '.join(profile.get('armor', [])) or '—'}")
        lines.append(f"**Weapon prof.:** {', '.join(profile.get('weapons', [])) or '—'}")

        armor_item = get_selected(armor_db, armor_dd.value)
        shield_item = get_selected(armor_db, shield_dd.value)
        if armor_item:
            lines.append(f"- Armadura equipada: **{armor_item.get('name')}** — {'OK' if armor_is_proficient(armor_item) else 'No competente'}")
        else:
            lines.append("- Armadura equipada: sin armadura.")
        if shield_item:
            lines.append(f"- Escudo: **{shield_item.get('name')}** — {'OK' if shield_is_proficient() else 'No competente'}")

        for w in state.get("weapons", []):
            dbw = get_selected(weapons_db, w.get("name"))
            if not dbw:
                lines.append(f"- **{w.get('name')}**: arma manual/no validada.")
                continue
            prof, prof_msg = weapon_is_proficient(dbw)
            req_ok, req_msg = weapon_requirement_ok(dbw)
            status = "OK" if prof and req_ok else "Revisar"
            extra = req_msg if not req_ok else prof_msg
            lines.append(f"- **{w.get('name')}**: {status}. {extra}")

        packs = current_gear_packs()
        limit = gear_pack_limit()
        lines.append(f"- Gear packs: {len(packs)}/{limit} " + ("OK" if len(packs) <= limit else "Excede límite"))
        lines.append("- Casual Gear no cuenta contra el límite.")
        return "\n".join(lines)

    def refresh_equipment_automation(e=None):
        update_state_from_controls()
        bg = get_selected(backgrounds, background_dd.value)
        profile = class_equipment_profile()
        armor, shield, armor_msg = suggested_armor()
        packs = current_gear_packs()
        limit = gear_pack_limit()

        md = []
        md.append("## Equipment Automation v2")
        md.append(f"**Clase:** {class_dd.value or '—'}")
        md.append(f"**Armor prof.:** {', '.join(profile.get('armor', [])) or '—'}")
        md.append(f"**Weapon prof.:** {', '.join(profile.get('weapons', [])) or '—'}")
        if bg:
            md.append(f"**Background:** {bg.get('name')}")
            if bg.get("gear_packs"):
                md.append("**Packs de background:** " + ", ".join(bg.get("gear_packs", [])))
        md.append("")
        md.append("### Equipo inicial automatizado")
        md.append("- 2 armas competentes o 1 arma + escudo si eres competente.")
        md.append("- Armadura competente sugerida.")
        md.append("- Foco de lanzamiento si la clase lo usa.")
        md.append("- Packs del background + Casual Gear.")
        md.append("- Meeting Stone, Bag of Holding y un common magic item.")
        md.append("- Gem Case con tirada manual.")
        equipment_auto_info.value = "\n".join(md)

        equipment_pack_status.value = f"Gear packs: {len(packs)}/{limit}"
        equipment_armor_suggestion.value = "Armadura sugerida: " + armor_msg
        equipment_validation_info.value = validate_equipment()

    def autofill_weapon_selection(_=None):
        profile = class_equipment_profile()
        candidates = []
        for w in weapons_db:
            prof, _ = weapon_is_proficient(w)
            req_ok, _ = weapon_requirement_ok(w)
            if prof and req_ok:
                candidates.append(w)
        equipment_weapon_1_dd.value = candidates[0]["name"] if candidates else None
        equipment_weapon_2_dd.value = candidates[1]["name"] if len(candidates) > 1 else ("Tactical Shield" if "shield" in profile.get("armor", []) else "")
        refresh_equipment_automation()
        page.update()


    def calculate_armor_class():
        level = safe_int(level_dd.value, 1)
        armor_item = get_selected(armor_db, armor_dd.value)
        shield_item = get_selected(armor_db, shield_dd.value)
        abilities = {k: safe_int(field.value, 10) for k, field in ability_fields.items()}
        mods = {k: ability_modifier(v) for k, v in abilities.items()}

        if armor_item:
            base = armor_item.get("base_ac_5_plus") if level >= 5 else armor_item.get("base_ac_1_4")
            mod_key = armor_item.get("modifier")
            mod = 0
            if mod_key:
                mod = mods.get(mod_key, 0)
                if armor_item.get("max_modifier") is not None:
                    mod = min(mod, armor_item.get("max_modifier"))
            ac = base + mod
        else:
            ac = 10 + mods.get("dex", 0)

        if shield_item:
            ac += shield_item.get("ac_bonus", 0)
        return ac

    def refresh_armor_info(e=None):
        armor_item = get_selected(armor_db, armor_dd.value)
        shield_item = get_selected(armor_db, shield_dd.value)
        md = []
        if armor_item:
            md.append(f"**{armor_item.get('name')}**")
            md.append(f"Tipo: {armor_item.get('type')}; AC base nv. 1-4: {armor_item.get('base_ac_1_4')}; AC base nv. 5+: {armor_item.get('base_ac_5_plus')}")
            md.append(f"Modificador: {armor_item.get('modifier', '—')}; máximo: {armor_item.get('max_modifier', 'sin máximo')}; sigilo: {armor_item.get('stealth')}")
            md.append(f"Precio: {armor_item.get('cost_gp')} gp")
        else:
            md.append("Sin armadura: CA = 10 + DEX.")
        if shield_item:
            md.append(f"Escudo: {shield_item.get('name')} (+{shield_item.get('ac_bonus', 0)} CA).")
        armor_info.value = "\n\n".join(md)

    def apply_armor(e=None):
        update_state_from_controls()
        ac_tf.value = str(calculate_armor_class())
        state["armor_class"] = safe_int(ac_tf.value, 10)
        # Añade armadura/escudo al inventario si no está.
        existing = {item.get("name") for item in state.get("equipment", [])}
        for name in [armor_dd.value, shield_dd.value]:
            if name and name not in existing:
                state["equipment"].append({"name": name, "qty": 1, "notes": "Equipado"})
                existing.add(name)
        refresh_armor_info()
        refresh_equipment()
        page.snack_bar = ft.SnackBar(ft.Text(f"CA actualizada a {ac_tf.value}."))
        page.snack_bar.open = True
        page.update()

    def skill_to_ui_name(skill):
        mapping = {
            "Arcana": "Arcanos",
            "Athletics": "Atletismo",
            "Acrobatics": "Acrobacias",
            "Deception": "Engaño",
            "History": "Historia",
            "Insight": "Perspicacia",
            "Intimidation": "Intimidación",
            "Investigation": "Investigación",
            "Medicine": "Medicina",
            "Nature": "Naturaleza",
            "Navigation": "Supervivencia / Navegación",
            "Perception": "Percepción",
            "Performance": "Interpretación",
            "Persuasion": "Persuasión",
            "Religion": "Religión",
            "Sleight of Hand": "Juego de manos",
            "Stealth": "Sigilo",
            "Streetwise": "Trato con animales / Callejeo",
            "Survival": "Supervivencia / Navegación",
            "Survival / Navigation": "Supervivencia / Navegación",
        }
        return mapping.get(skill, skill)

    def apply_background(_=None):
        update_state_from_controls()
        bg = get_selected(backgrounds, background_dd.value)
        if not bg:
            return

        applied = []
        skipped = []

        for sk in bg.get("skill_proficiencies", []):
            ui_name = skill_to_ui_name(sk)
            if ui_name in skill_checks:
                skill_checks[ui_name].value = True
                applied.append(ui_name)
            else:
                skipped.append(sk)

        # Add fixed gear pack labels to equipment; choice packs remain as notes.
        existing_equipment = {(x.get("name", ""), x.get("notes", "")) for x in state.get("equipment", [])}
        for pack in bg.get("gear_packs", []):
            p_lower = pack.lower()
            if "choice" in p_lower or "one other" in p_lower or "two of your choice" in p_lower:
                continue
            item = {"name": pack, "qty": 1, "notes": f"Background: {bg['name']}"}
            key = (item["name"], item["notes"])
            if key not in existing_equipment:
                state["equipment"].append(item)
                existing_equipment.add(key)

        # Always remind/add Casual Gear when present.
        if "Casual Gear" in bg.get("gear_packs", []):
            item = {"name": "Casual Gear", "qty": 1, "notes": f"Background: {bg['name']}"}
            key = (item["name"], item["notes"])
            if key not in existing_equipment:
                state["equipment"].append(item)

        state["background_applied"] = bg["name"]
        refresh_all()
        msg = f"Background aplicado: {bg['name']}."
        if applied:
            msg += " Skills fijas: " + ", ".join(applied) + "."
        if bg.get("skill_choices"):
            msg += " Quedan skills a elección."
        if bg.get("optional_cantrips") or bg.get("optional_spells"):
            msg += " Hechizos/cantrips opcionales requieren decisión manual."
        page.snack_bar = ft.SnackBar(ft.Text(msg))
        page.snack_bar.open = True
        page.update()

    def format_asi(asi):
        if not asi:
            return "No indicado / usar regla aprobada por el DM"
        labels = {"str": "FUE", "dex": "DES", "con": "CON", "int": "INT", "wis": "SAB", "cha": "CAR"}
        parts = []
        for key, value in asi.items():
            if key in labels:
                parts.append(f"{labels[key]} +{value}")
            elif key == "choice":
                parts.append(f"+{value} a una característica a elección")
            elif key == "another_choice":
                parts.append(f"+{value} a otra característica")
            elif key == "choice_wis_or_cha":
                parts.append(f"+{value} a SAB o CAR")
            else:
                parts.append(f"{key}: {value}")
        return ", ".join(parts)

    def trait_lines(traits, descriptions):
        lines = []
        for trait in traits or []:
            desc = (descriptions or {}).get(trait, "")
            if desc:
                lines.append(f"- **{trait}:** {desc}")
            else:
                lines.append(f"- **{trait}**")
        return "\n".join(lines) if lines else "- Sin rasgos cargados todavía."

    def get_selected_subrace():
        selected_race = get_selected(races, race_dd.value)
        if not selected_race:
            return None
        return get_selected(selected_race.get("subraces", []), subrace_dd.value)

    def effective_race_speed():
        selected_race = get_selected(races, race_dd.value)
        if not selected_race:
            return 30
        selected_subrace = get_selected_subrace()
        if selected_subrace and selected_subrace.get("speed_override") is not None:
            return selected_subrace.get("speed_override")
        return selected_race.get("speed", 30)

    def apply_effective_race_speed():
        speed = effective_race_speed()
        if speed:
            speed_tf.value = str(speed)

    def update_subrace_options(_=None):
        selected_race = get_selected(races, race_dd.value)
        subraces = selected_race.get("subraces", []) if selected_race else []
        subrace_dd.options = [dd_option(x["name"]) for x in subraces]
        subrace_dd.visible = bool(subraces)
        subrace_dd.disabled = not bool(subraces)
        if subraces:
            valid = [x["name"] for x in subraces]
            if subrace_dd.value not in valid:
                subrace_dd.value = valid[0]
        else:
            subrace_dd.value = None

    def build_race_markdown(selected_race, selected_subrace):
        if not selected_race:
            return "Selecciona una raza."

        combined_asi = []
        if selected_race.get("asi"):
            combined_asi.append(format_asi(selected_race.get("asi")))
        if selected_subrace and selected_subrace.get("asi"):
            combined_asi.append(format_asi(selected_subrace.get("asi")))

        speed_parts = [f"base {effective_race_speed()} pies"]
        if selected_subrace:
            if selected_subrace.get("speed_climb"):
                speed_parts.append(f"trepar {selected_subrace['speed_climb']} pies")
            if selected_subrace.get("speed_swim"):
                speed_parts.append(f"nadar {selected_subrace['speed_swim']} pies")
            if selected_subrace.get("speed_fly"):
                speed_parts.append(f"volar {selected_subrace['speed_fly']} pies")

        md = [
            f"### {selected_race['name']}",
            selected_race.get("summary", ""),
            "",
            f"**Página:** {selected_race.get('source_page', '—')}",
            f"**ASI:** {' + '.join(combined_asi) if combined_asi else 'No indicado / usar regla aprobada por el DM'}",
            f"**Tamaño:** {selected_race.get('size', '—')}",
            f"**Velocidad:** {', '.join(speed_parts)}",
            f"**Idiomas:** {', '.join(selected_race.get('languages', [])) if selected_race.get('languages') else '—'}",
            "",
            "#### Rasgos raciales",
            trait_lines(selected_race.get("traits", []), selected_race.get("trait_descriptions", {})),
        ]

        if selected_subrace:
            md += [
                "",
                f"#### Subraza: {selected_subrace['name']}",
                selected_subrace.get("summary", ""),
                "",
                f"**ASI subraza:** {format_asi(selected_subrace.get('asi')) if selected_subrace.get('asi') else '—'}",
                "",
                "#### Rasgos de subraza",
                trait_lines(selected_subrace.get("traits", []), selected_subrace.get("trait_descriptions", {})),
            ]

        if selected_race.get("curse_options"):
            md += ["", "#### Opciones de maldición"]
            md += [f"- **{x['name']}:** {x['effect']}" for x in selected_race.get("curse_options", [])]

        if selected_race.get("bonded_powers"):
            md += ["", "#### Bonded Powers"]
            md += [f"- **{x['name']}:** {x['effect']}" for x in selected_race.get("bonded_powers", [])]

        if selected_race.get("rules_note"):
            md += ["", f"**Nota:** * {selected_race.get('rules_note')}"]

        return "\n".join(md)

    def update_subclass_options(_=None):
        selected = get_selected(classes, class_dd.value)
        subclass_dd.options = []
        if selected:
            subclass_dd.options = [dd_option(x) for x in selected.get("subclasses", [])]
            if selected.get("subclasses") and subclass_dd.value not in selected.get("subclasses", []):
                subclass_dd.value = selected.get("subclasses", [""])[0]
        else:
            subclass_dd.value = None

    def refresh_identity():
        level = safe_int(level_dd.value, 1)
        pb_text.value = f"Bonus de competencia: {fmt_mod(proficiency_bonus(level))}"

        selected_race = get_selected(races, race_dd.value)
        selected_class = get_selected(classes, class_dd.value)
        selected_bg = get_selected(backgrounds, background_dd.value)

        selected_subrace = get_selected_subrace()
        race_info.value = build_race_markdown(selected_race, selected_subrace)

        if selected_class:
            md = []
            md.append(f"### {selected_class['name']}")
            md.append(selected_class.get("summary", ""))
            md.append("")
            md.append(f"**Dado de golpe:** {selected_class.get('hit_die','—')}")
            if selected_class.get("crystalpunk_roles"):
                md.append(f"**Rol Crystalpunk:** {', '.join(selected_class.get('crystalpunk_roles', []))}")
            if selected_class.get("recommended_abilities"):
                md.append(f"**Atributos recomendados:** {', '.join(selected_class.get('recommended_abilities', []))}")
            if selected_class.get("spellcasting_ability"):
                md.append(f"**Atributo de conjuros:** {selected_class.get('spellcasting_ability')}")
            if selected_class.get("saving_throws"):
                md.append(f"**Salvaciones:** {', '.join(selected_class.get('saving_throws', []))}")
            if selected_class.get("optional_features"):
                md.append("")
                md.append("**Opciones Crystalpunk:**")
                for feat in selected_class.get("optional_features", []):
                    lvl = feat.get("level")
                    lvl_txt = f" Nv. {lvl}." if lvl else ""
                    md.append(f"- **{feat.get('name','?')}**{lvl_txt} {feat.get('summary','')}")
            if selected_class.get("features"):
                md.append("")
                md.append("**Rasgos de clase:**")
                for feat in selected_class.get("features", [])[:12]:
                    md.append(f"- **Nv. {feat.get('level','?')}: {feat.get('name','?')}** — {feat.get('summary','')}")
                if len(selected_class.get("features", [])) > 12:
                    md.append("- ...")
            details = selected_class.get("subclass_details", {})
            selected_subclass = subclass_dd.value or ""
            if selected_subclass in details:
                sub = details[selected_subclass]
                md.append("")
                md.append(f"#### {selected_subclass}")
                md.append(sub.get("summary", ""))
                if sub.get("features"):
                    md.append("")
                    md.append("**Rasgos de subclase:**")
                    for feat in sub.get("features", []):
                        md.append(f"- **Nv. {feat.get('level','?')}: {feat.get('name','?')}** — {feat.get('summary','')}")
                if sub.get("discipline_spells") or sub.get("expanded_spells") or sub.get("spells_by_level"):
                    spell_map = sub.get("discipline_spells") or sub.get("expanded_spells") or sub.get("spells_by_level")
                    md.append("")
                    md.append("**Conjuros asociados:**")
                    for lvl, spells in spell_map.items():
                        md.append(f"- **Nv. {lvl}:** {', '.join(spells)}")
                if sub.get("needs_review"):
                    md.append("")
                    md.append("*Pendiente de revisión fina para automatización:* " + ", ".join(sub.get("needs_review", [])))
            if selected_class.get("augmentations"):
                md.append("")
                md.append("**Augmentations:**")
                for aug in selected_class.get("augmentations", []):
                    md.append(f"- **{aug.get('name')}** — {aug.get('summary','')}")
            if selected_class.get("soul_surge_aspects"):
                md.append("")
                md.append("**Soul Surge Aspects:** " + ", ".join(selected_class.get("soul_surge_aspects", [])))
            if selected_class.get("needs_app_modules"):
                md.append("")
                md.append("**Módulos pendientes para automatizar:** " + ", ".join(selected_class.get("needs_app_modules", [])))
            class_info.value = "\n".join(md)
        else:
            class_info.value = "Selecciona una clase."

        if selected_bg:
            md = []
            md.append(f"### {selected_bg['name']}")
            md.append(selected_bg.get("summary", ""))
            md.append("")
            if selected_bg.get("requirement"):
                md.append(f"**Requisito:** {selected_bg.get('requirement')}")
            if selected_bg.get("skill_proficiencies"):
                md.append(f"**Skills fijas:** {', '.join(selected_bg.get('skill_proficiencies', []))}")
            if selected_bg.get("skill_choices"):
                md.append("**Skills a elección:**")
                for choice in selected_bg.get("skill_choices", []):
                    md.append(f"- Elige {choice.get('count', 1)}: {', '.join(choice.get('options', []))}")
            if selected_bg.get("tool_proficiencies"):
                md.append(f"**Herramientas:** {', '.join(selected_bg.get('tool_proficiencies', []))}")
            if selected_bg.get("languages"):
                md.append(f"**Idiomas:** {', '.join(selected_bg.get('languages', []))}")
            if selected_bg.get("optional_cantrips"):
                md.append(f"**Cantrips opcionales:** {', '.join(selected_bg.get('optional_cantrips', []))}")
            if selected_bg.get("optional_spells"):
                md.append(f"**Hechizos opcionales:** {', '.join(selected_bg.get('optional_spells', []))}")
            if selected_bg.get("gear_packs"):
                md.append(f"**Gear Packs:** {', '.join(selected_bg.get('gear_packs', []))}")
            feat = selected_bg.get("feature", {})
            if feat:
                md.append("")
                md.append(f"**Feature: {feat.get('name','')}**")
                md.append(feat.get("summary", ""))
            if selected_bg.get("variants"):
                md.append("")
                md.append("**Variantes:**")
                for v in selected_bg.get("variants", []):
                    extra = f" {v.get('replace','')}" if v.get("replace") else ""
                    md.append(f"- **{v.get('name','?')}** — {v.get('summary','')}{extra}")
            if selected_bg.get("specialties"):
                md.append("")
                md.append("**Especialidades:**")
                for s in selected_bg.get("specialties", []):
                    md.append(f"- **{s.get('name')}**: {s.get('cantrip')} | {', '.join(s.get('spells', []))}")
            background_info.value = "\n".join(md)
        else:
            background_info.value = "Selecciona un background."

    def refresh_stats():
        update_state_from_controls()
        selected_key = current_race_asi_key()
        applied_key = state.get("race_asi_applied")
        bonuses = selected_bonuses(races, race_dd.value, subrace_dd.value) if selected_key else None
        summary = ", ".join(f"{ABILITIES[k]} +{n}" for k, n in (bonuses or {}).items() if n)
        if not selected_key:
            ability_race_status.value = "Raza: sin seleccionar. Los atributos son editables."
        elif applied_key == selected_key:
            ability_race_status.value = f"Raza aplicada: {summary or 'sin bonos fijos en el catálogo'}."
        else:
            ability_race_status.value = (
                f"Raza pendiente de aplicar: {summary or 'sin bonos fijos'}. "
                "Usa «Aplicar raza» para sincronizar sin acumular bonificaciones."
            )
        level = state["level"]
        pb = proficiency_bonus(level)
        mods = {k: ability_modifier(v) for k, v in state["abilities"].items()}

        for k, text in ability_mod_text.items():
            text.value = fmt_mod(mods[k])

        initiative_text.value = f"Iniciativa: {fmt_mod(mods['dex'] + state.get('initiative_bonus', 0))}"

        for skill_name, ability in SKILLS:
            total = mods[ability] + (pb if skill_checks[skill_name].value else 0)
            skill_values[skill_name].value = fmt_mod(total)

        spell_mod = mods.get(spellcasting_ability.value or "cha", 0)
        spell_save_dc_text.value = f"CD: {8 + pb + spell_mod}"
        spell_attack_text.value = f"Ataque: {fmt_mod(pb + spell_mod)}"
        refresh_armor_info()

    def refresh_weapons():
        update_state_from_controls()
        rows = []
        weapon_cards_list.controls.clear()
        pb = proficiency_bonus(state["level"])
        mods = {k: ability_modifier(v) for k, v in state["abilities"].items()}
        if not state["weapons"]:
            weapon_cards_list.controls.append(
                ft.Container(
                    content=ft.Text("No hay armas añadidas todavía. Usa el catálogo o el equipo inicial.", color="#8EA3B0"),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )
        for i, w in enumerate(state["weapons"]):
            atk = mods.get(w.get("ability", "dex"), 0) + (pb if w.get("proficient", True) else 0)
            dmg = f"{w.get('damage','')} {fmt_mod(mods.get(w.get('ability','dex'),0))}"
            rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(w.get("name", ""))),
                        ft.DataCell(ft.Text(fmt_mod(atk))),
                        ft.DataCell(ft.Text(dmg)),
                        ft.DataCell(ft.Text(w.get("notes", ""))),
                    ]
                )
            )
            weapon_cards_list.controls.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(w.get("name", ""), expand=True, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                            ft.Text(f"Ataque {fmt_mod(atk)}", color="#00E5FF"),
                            ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar", on_click=lambda e, idx=i: remove_weapon(idx)),
                        ]),
                        ft.Text(f"Daño: {dmg} {w.get('damage_type','')}", color="#FF3B7F"),
                        ft.Text(f"Atributo: {ABILITIES.get(w.get('ability','dex'), w.get('ability','dex'))} | {'Competente' if w.get('proficient', True) else 'No competente'}", color="#8EA3B0", size=12),
                        ft.Text(w.get("notes", ""), color="#8EA3B0", size=12),
                    ]),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )
        weapons_table.rows = rows

    def filtered_weapon_catalog():
        query = (weapon_catalog_search.value or "").strip().lower()
        result = []
        for w in weapons_db:
            haystack = " ".join([
                w.get("name", ""),
                w.get("category", ""),
                w.get("damage", ""),
                w.get("damage_type", ""),
                " ".join(w.get("properties", []) or []),
            ]).lower()
            if query and query not in haystack:
                continue
            result.append(w)
        return result

    def add_catalog_weapon(name):
        update_state_from_controls()
        ok, msg = add_weapon_by_name(name, "Catálogo de armas")
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text(f"{name}: {msg}"))
        page.snack_bar.open = True
        page.update()

    def fill_weapon_from_catalog(name):
        w = get_selected(weapons_db, name)
        if not w:
            return
        weapon_quick_dd.value = name
        weapon_name.value = w.get("name", "")
        weapon_ability.value = w.get("suggested_ability", "dex")
        weapon_damage.value = w.get("damage", "")
        weapon_prof.value = weapon_is_proficient(w)[0]
        weapon_notes.value = f"{weapon_category_label(w)} | {weapon_damage_type_label(w)} | {weapon_properties_label(w)}"
        page.update()

    def refresh_weapon_catalog(e=None):
        weapon_catalog_list.controls.clear()
        items = filtered_weapon_catalog()
        weapon_catalog_status.value = f"Catálogo de armas: {len(items)}/{len(weapons_db)} visibles"
        if not items:
            weapon_catalog_list.controls.append(
                ft.Container(
                    content=ft.Text("No se encontraron armas con ese filtro.", color="#8EA3B0"),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )
            return
        for w in items[:80]:
            prof, prof_msg = weapon_is_proficient(w)
            req_ok, req_msg = weapon_requirement_ok(w)
            status = "OK" if prof and req_ok else "Revisar"
            detail = req_msg if not req_ok else prof_msg
            props = weapon_properties_label(w)
            weapon_catalog_list.controls.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(w.get("name", ""), expand=True, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                            ft.Text(status, color="#00E5FF" if status == "OK" else "#FFB020"),
                        ]),
                        ft.Text(f"{weapon_category_label(w)} | {w.get('damage','')} {weapon_damage_type_label(w)} | {props}", color="#8EA3B0", size=12),
                        ft.Text(detail, color="#8EA3B0", size=12),
                        ft.Row([
                            ft.Button(content="Añadir", on_click=lambda e, n=w.get("name"): add_catalog_weapon(n)),
                            ft.Button(content="Rellenar manual", on_click=lambda e, n=w.get("name"): fill_weapon_from_catalog(n)),
                        ], wrap=True),
                    ]),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )

    def refresh_equipment():
        equipment_list.controls.clear()
        if not state.get("equipment", []):
            equipment_list.controls.append(
                ft.Text("Inventario vacío. Usa Equipo automático para generar el equipo inicial.", color="#8EA3B0")
            )
        for i, item in enumerate(state["equipment"]):
            equipment_list.controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(f"{item.get('qty', 1)}x", width=45, color="#00E5FF"),
                            ft.Text(item.get("name", ""), expand=True),
                            ft.Text(item.get("notes", ""), expand=True, color="#8EA3B0"),
                            ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar", on_click=lambda e, idx=i: remove_equipment(idx)),
                        ]
                    ),
                    padding=8,
                    border_radius=8,
                    bgcolor="#101827",
                )
            )

    def refresh_magic_items():
        update_state_from_controls()
        magic_items_list.controls.clear()
        level = safe_int(level_dd.value, 1)
        items = state.get("magic_items") or []
        try:
            summary = magic_summary(items, level)
            magic_slots_text.value = (
                f"Espacios mágicos despertados: {summary['used']}/{summary['available']}"
            )
            magic_item_warnings.value = "; ".join(summary["warnings"])
        except ValueError as exc:
            magic_slots_text.value = "Espacios mágicos: error"
            magic_item_warnings.value = str(exc)
        if not items:
            magic_items_list.controls.append(ft.Text("No hay objetos mágicos añadidos."))
        for i, item in enumerate(items):
            awakened = item.get("awakened", True)
            rarity = item.get("rarity", "?")
            charges = item.get("charges")
            maximum = item.get("max_charges")
            charge_label = (f"Cargas {charges}/{maximum}" if isinstance(maximum, int) and maximum > 0
                            else "Sin cargas registradas")
            status = "Despertado" if awakened else "Inactivo"
            magic_items_list.controls.append(ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(str(item.get("name", "")), expand=True, color="#FFFFFF"),
                        ft.Text(str(rarity), color="#8EA3B0"),
                        ft.Text(status, color="#00E5FF" if awakened else "#FFD36E"),
                        ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar",
                                      on_click=lambda e, idx=i: remove_magic_item(idx)),
                    ]),
                    ft.Row([
                        ft.Text(f"{charge_label} · {item.get('slots', 0)} espacios", expand=True),
                        ft.Button(content="Despertar", disabled=bool(awakened),
                                  on_click=lambda e, idx=i: magic_awaken_action(idx)),
                        ft.Button(content="-1 carga", disabled=not (isinstance(maximum, int) and maximum > 0),
                                  on_click=lambda e, idx=i: magic_charge_action(idx, -1)),
                        ft.Button(content="+1 carga", disabled=not (isinstance(maximum, int) and maximum > 0),
                                  on_click=lambda e, idx=i: magic_charge_action(idx, 1)),
                    ], wrap=True)
                ], spacing=4), padding=8, bgcolor="#101827", border_radius=8
            ))
        magic_items_summary.value = (
            "\n".join(f"- **{it.get('name','')}** — {it.get('rarity','')} — "
                      f"{'despertado' if it.get('awakened', True) else 'inactivo'}"
                      for it in items)
            if items else "Sin objetos mágicos."
        )
        severed_dc_text.value = f"Severed Soul DC: {severed_soul_dc()}"
        edge_result.value = edge_result_text(edge_roll_tf.value, edge_has_chk.value, edge_enemy_chk.value)
        rules_info.value = rules_markdown()

    def magic_action_error(exc):
        page.snack_bar = ft.SnackBar(ft.Text(str(exc)))
        page.snack_bar.open = True
        page.update()

    def add_magic_item(_=None):
        update_state_from_controls()
        raw = (magic_item_charges_input.value or "").strip()
        try:
            maximum = int(raw) if raw else None
            rules_add_magic_item(
                state, name=magic_item_name.value,
                rarity=magic_item_rarity.value,
                attunement=bool(magic_item_attunement.value),
                awakened=bool(magic_item_awaken_input.value),
                max_charges=maximum,
            )
        except (ValueError, TypeError) as exc:
            magic_action_error(exc)
            return
        magic_item_name.value = ""
        magic_item_charges_input.value = ""
        refresh_magic_items()
        page.update()

    def magic_awaken_action(index):
        update_state_from_controls()
        try:
            awaken_magic_item(state, index)
        except (ValueError, IndexError, TypeError) as exc:
            magic_action_error(exc)
            return
        refresh_magic_items()
        page.update()

    def magic_charge_action(index, delta):
        update_state_from_controls()
        try:
            set_magic_item_charges(state, index, delta)
        except (ValueError, IndexError, TypeError) as exc:
            magic_action_error(exc)
            return
        refresh_magic_items()
        page.update()

    def magic_recharge_action(_=None):
        update_state_from_controls()
        try:
            count = recharge_magic_items(
                state, long_rest_completed=bool(magic_item_ritual_confirmation.value),
                ritual_confirmed=bool(magic_item_ritual_confirmation.value),
            )
        except (ValueError, TypeError) as exc:
            magic_action_error(exc)
            return
        magic_item_ritual_confirmation.value = False
        refresh_magic_items()
        page.snack_bar = ft.SnackBar(ft.Text(f"Recargados {count} objetos."))
        page.snack_bar.open = True
        page.update()

    def remove_magic_item(idx):
        update_state_from_controls()
        if 0 <= idx < len(state.get("magic_items", [])):
            state["magic_items"].pop(idx)
        refresh_magic_items()
        page.update()

    def load_campaign_rule_controls(_=None):
        try:
            config_path = ensure_campaign(CAMPAIGNS_DIR, campaign_dir().name)
            config = read_character_json(config_path)
            selected = campaign_rules(config)
        except (OSError, ValueError, TypeError) as exc:
            magic_action_error(exc)
            return
        for key, control in rule_toggle_controls.items():
            control.value = selected[key]
        campaign_rules_status.value = f"Reglas de campaña: {campaign_dir().name}"
        page.update()

    def save_campaign_rule_controls(_=None):
        try:
            config_path = ensure_campaign(CAMPAIGNS_DIR, campaign_dir().name)
            config = read_character_json(config_path)
            for key, control in rule_toggle_controls.items():
                update_campaign_rule(config, key, bool(control.value))
            write_character_json(config_path, config, keep_backups=5)
        except (OSError, ValueError, TypeError) as exc:
            magic_action_error(exc)
            return
        campaign_rules_status.value = f"Configuración guardada: {campaign_dir().name}"
        page.update()

    def refresh_rules_panel(e=None):
        update_state_from_controls()
        refresh_magic_items()
        page.update()


    def refresh_spells():
        update_state_from_controls()
        spells_list.controls.clear()
        for i, sp in enumerate(state["spells"]):
            if spell_show_prepared_only.value and not sp.get("prepared", True):
                continue
            prepared = bool(sp.get("prepared", True))
            prep_label = "Prep" if prepared else "No prep"
            source = sp.get("source", "Manual")
            spells_list.controls.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row(
                            [
                                ft.Text("Cantrip" if safe_int(str(sp.get("level", 0)), 0) == 0 else f"Nv. {sp.get('level', 0)}", width=80, color="#FF3B7F"),
                                ft.Text(sp.get("name", ""), expand=True, weight=ft.FontWeight.BOLD),
                                ft.Text(prep_label, width=80, color="#00E5FF" if prepared else "#8EA3B0"),
                                ft.IconButton(icon=ft.Icons.CHECK, tooltip="Preparado sí/no", on_click=lambda e, idx=i: toggle_spell_prepared(idx)),
                                ft.IconButton(icon=ft.Icons.DELETE, tooltip="Quitar", on_click=lambda e, idx=i: remove_spell(idx)),
                            ]
                        ),
                        ft.Text(f"{sp.get('school', '')} | {source} | {sp.get('casting_time','')} | {sp.get('range','')} | {sp.get('duration','')}", color="#8EA3B0", size=12),
                    ]),
                    padding=8,
                    border_radius=8,
                    bgcolor="#101827",
                )
            )

    def validation_item(level, category, title, detail="", fix=None):
        return {
            "level": level,
            "category": category,
            "title": title,
            "detail": detail,
            "fix": fix,
        }

    def validation_level_label(level):
        return {
            "ok": "OK",
            "info": "Info",
            "warn": "Revisar",
            "error": "Problema",
        }.get(level, level)

    def validation_level_color(level):
        return {
            "ok": "#00E5FF",
            "info": "#8EA3B0",
            "warn": "#FFB020",
            "error": "#FF3B7F",
        }.get(level, "#8EA3B0")

    def final_validation_report():
        update_state_from_controls()
        report = []

        # Identidad básica.
        if state.get("name"):
            report.append(validation_item("ok", "Identidad", "Nombre definido", state.get("name", "")))
        else:
            report.append(validation_item("warn", "Identidad", "Falta nombre", "Es recomendable definir nombre antes de exportar o guardar."))

        if state.get("race"):
            report.append(validation_item("ok", "Identidad", "Raza seleccionada", state.get("race", "")))
        else:
            report.append(validation_item("error", "Identidad", "Falta raza", "Selecciona una raza en Identidad."))

        if state.get("char_class"):
            report.append(validation_item("ok", "Identidad", "Clase seleccionada", state.get("char_class", "")))
        else:
            report.append(validation_item("error", "Identidad", "Falta clase", "Selecciona una clase en Identidad."))

        if state.get("background"):
            report.append(validation_item("ok", "Identidad", "Background seleccionado", state.get("background", "")))
        else:
            report.append(validation_item("warn", "Identidad", "Falta background", "Selecciona un background para aplicar equipo y proficiencias."))

        # Raza / aplicación.
        if state.get("race"):
            if current_race_asi_key() and state.get("race_asi_applied") == current_race_asi_key():
                report.append(validation_item("ok", "Raza", "Raza aplicada o revisada", str(state.get("race_asi_applied", "Manual"))))
            else:
                report.append(validation_item("warn", "Raza", "Raza posiblemente no aplicada", "Usa Builder/Flujo para aplicar velocidad, idiomas y ASI fijo.", "apply_race"))

        # Clase / HP / salvaciones.
        level = safe_int(str(state.get("level", 1)), 1)
        max_hp = safe_int(str(state.get("max_hp", 0)), 0)
        current_hp = safe_int(str(state.get("current_hp", 0)), 0)
        if max_hp <= 0:
            report.append(validation_item("error", "Clase", "PV máximos no calculados", "Usa Aplicar clase o Construir todo.", "apply_class"))
        else:
            report.append(validation_item("ok", "Clase", "PV máximos calculados", f"{max_hp} PV"))

        if current_hp > max_hp and max_hp > 0:
            report.append(validation_item("warn", "Clase", "PV actuales superan PV máximos", f"{current_hp}/{max_hp}. Puede ser error si no son temporales.", "cap_hp"))
        elif current_hp < 0:
            report.append(validation_item("error", "Clase", "PV actuales negativos", str(current_hp), "cap_hp"))
        else:
            report.append(validation_item("ok", "Clase", "PV actuales en rango", f"{current_hp}/{max_hp}"))

        expected_saves = class_save_defaults(state.get("char_class", ""))
        missing_saves = [s for s in expected_saves if s not in state.get("proficient_saves", [])]
        if expected_saves and missing_saves:
            report.append(validation_item("warn", "Clase", "Faltan salvaciones competentes", ", ".join(ABILITIES.get(x, x) for x in missing_saves), "apply_class"))
        elif expected_saves:
            report.append(validation_item("ok", "Clase", "Salvaciones competentes OK", ", ".join(ABILITIES.get(x, x) for x in expected_saves)))

        # Pendientes.
        pending = builder_pending_items()
        if pending:
            report.append(validation_item("warn", "Pendientes", f"Quedan {len(pending)} pendientes", "Resuélvelos en Builder → Pendientes accionables."))
            for item in pending[:8]:
                report.append(validation_item("info", "Pendientes", item, "Pendiente detectado."))
        else:
            report.append(validation_item("ok", "Pendientes", "Sin pendientes detectados", "Builder no reporta elecciones abiertas."))

        # CA / armadura.
        ac = safe_int(str(state.get("armor_class", 0)), 0)
        if ac < 10:
            report.append(validation_item("error", "Equipo", "CA inválida o muy baja", f"CA actual: {ac}", "recalc_ac"))
        else:
            report.append(validation_item("ok", "Equipo", "CA calculada", f"CA {ac}"))

        armor_item = get_selected(armor_db, armor_dd.value)
        shield_item = get_selected(armor_db, shield_dd.value)
        if armor_item and not armor_is_proficient(armor_item):
            report.append(validation_item("warn", "Equipo", "Armadura no competente", armor_item.get("name", "")))
        elif armor_item:
            report.append(validation_item("ok", "Equipo", "Armadura competente", armor_item.get("name", "")))
        if shield_item and not shield_is_proficient():
            report.append(validation_item("warn", "Equipo", "Escudo no competente", shield_item.get("name", "")))

        # Armas.
        if not state.get("weapons"):
            report.append(validation_item("warn", "Armas", "Sin armas registradas", "Añade armas en Armas o aplica equipo inicial."))
        for w in state.get("weapons", []):
            dbw = get_selected(weapons_db, w.get("name"))
            if not dbw:
                report.append(validation_item("info", "Armas", f"{w.get('name')}: arma manual", "No existe en weapons.json; revisar manualmente."))
                continue
            prof, prof_msg = weapon_is_proficient(dbw)
            req_ok, req_msg = weapon_requirement_ok(dbw)
            if not req_ok:
                report.append(validation_item("error", "Armas", f"{w.get('name')}: requisito faltante", req_msg))
            elif not prof:
                report.append(validation_item("warn", "Armas", f"{w.get('name')}: posible no competencia", prof_msg))
            else:
                report.append(validation_item("ok", "Armas", f"{w.get('name')}: OK", prof_msg))

        # Gear packs.
        packs = current_gear_packs()
        limit = gear_pack_limit()
        if len(packs) > limit:
            report.append(validation_item("warn", "Equipo", "Exceso de gear packs", f"{len(packs)}/{limit}. Casual Gear no cuenta."))
        else:
            report.append(validation_item("ok", "Equipo", "Gear packs dentro del límite", f"{len(packs)}/{limit}"))

        # Magic item slots.
        magic_items = state.get("magic_items", [])
        used_magic = sum(safe_int(str(x.get("slots", 0)), 0) for x in magic_items)
        total_magic = available_magic_item_slots(level)
        if used_magic > total_magic:
            report.append(validation_item("warn", "Magic Items", "Exceso de magic item slots", f"{used_magic}/{total_magic}"))
        else:
            report.append(validation_item("ok", "Magic Items", "Magic item slots OK", f"{used_magic}/{total_magic}"))

        # Spellcasting.
        profile = spellcasting_class_profile()
        caster_type = profile.get("type")
        if caster_type not in ["none", None]:
            if not state.get("spell_slots") and caster_type not in ["manual"]:
                report.append(validation_item("warn", "Hechizos", "Slots no sincronizados", "Usa Sincronizar slots.", "sync_spells"))
            else:
                report.append(validation_item("ok", "Hechizos", "Slots presentes", spell_slots_status.value))
            counts = spell_counts()
            cantrip_limit = profile.get("cantrips", 0)
            if isinstance(cantrip_limit, int) and cantrip_limit and counts["cantrips"] > cantrip_limit:
                report.append(validation_item("warn", "Hechizos", "Demasiados cantrips", f"{counts['cantrips']}/{cantrip_limit}"))
            known_limit = profile.get("known", 0)
            if isinstance(known_limit, int) and known_limit and counts["leveled"] > known_limit:
                report.append(validation_item("warn", "Hechizos", "Demasiados hechizos conocidos", f"{counts['leveled']}/{known_limit}"))
        else:
            report.append(validation_item("info", "Hechizos", "Clase sin spellcasting automático", "No requiere slots."))

        # Evolutionist.
        if state.get("char_class") == "Evolutionist":
            evo = state.get("evolutionist", {})
            limits = evo_limits()
            if len(evo.get("augmentations", [])) > limits["augmentations"]:
                report.append(validation_item("warn", "Evolutionist", "Exceso de augmentations", f"{len(evo.get('augmentations', []))}/{limits['augmentations']}"))
            elif not evo.get("augmentations"):
                report.append(validation_item("warn", "Evolutionist", "Sin augmentations", "Añade augmentations en Módulo Clase."))
            else:
                report.append(validation_item("ok", "Evolutionist", "Augmentations OK", f"{len(evo.get('augmentations', []))}/{limits['augmentations']}"))
            if len(evo.get("developed_upgrades", [])) > limits["developed"]:
                report.append(validation_item("warn", "Evolutionist", "Exceso de developed upgrades", f"{len(evo.get('developed_upgrades', []))}/{limits['developed']}"))
            if len(evo.get("active_upgrades", [])) > limits["active"]:
                report.append(validation_item("warn", "Evolutionist", "Exceso de active upgrades", f"{len(evo.get('active_upgrades', []))}/{limits['active']}"))
            bad_active = [x for x in evo.get("active_upgrades", []) if x not in evo.get("developed_upgrades", [])]
            if bad_active:
                report.append(validation_item("error", "Evolutionist", "Active upgrades no desarrollados", ", ".join(bad_active)))

        # Soulshaper.
        if state.get("char_class") == "Soulshaper":
            soul = state.get("soulshaper", {})
            if not soul.get("aspect"):
                report.append(validation_item("warn", "Soulshaper", "Falta Emotional Aspect", "Elige un aspecto en Módulo Clase."))
            else:
                report.append(validation_item("ok", "Soulshaper", "Emotional Aspect definido", soul.get("aspect")))
            if "Discipline" not in str(state.get("subclass", "")):
                report.append(validation_item("warn", "Soulshaper", "Disciplina no seleccionada", "Elige Soothsaying, Witchcraft, Manifestation o Soulblades."))
            else:
                report.append(validation_item("ok", "Soulshaper", "Disciplina seleccionada", state.get("subclass", "")))

        # Guardado.
        saved_at = state.get("_meta", {}).get("saved_at")
        if saved_at:
            report.append(validation_item("ok", "Archivo", "Personaje guardado", saved_at))
        else:
            report.append(validation_item("warn", "Archivo", "Personaje no guardado en esta sesión", "Usa Guardar o Guardar como."))

        return report

    def validation_summary_markdown(report):
        counts = {"error": 0, "warn": 0, "info": 0, "ok": 0}
        for item in report:
            counts[item["level"]] = counts.get(item["level"], 0) + 1
        md = []
        md.append("## Validación final")
        md.append(f"**Problemas:** {counts.get('error', 0)}  ")
        md.append(f"**Revisar:** {counts.get('warn', 0)}  ")
        md.append(f"**Info:** {counts.get('info', 0)}  ")
        md.append(f"**OK:** {counts.get('ok', 0)}")
        md.append("")
        if counts.get("error", 0) == 0 and counts.get("warn", 0) == 0:
            md.append("✅ La hoja no tiene problemas importantes detectados.")
        elif counts.get("error", 0) == 0:
            md.append("⚠️ No hay errores críticos, pero quedan advertencias por revisar.")
        else:
            md.append("❌ Hay problemas que conviene corregir antes de usar/exportar la hoja.")
        return "\n".join(md)

    def validation_card(item):
        level = item.get("level", "info")
        fix = item.get("fix")
        controls = [
            ft.Text(validation_level_label(level), width=75, color=validation_level_color(level), weight=ft.FontWeight.BOLD),
            ft.Text(f"{item.get('category')}: {item.get('title')}", expand=True, weight=ft.FontWeight.BOLD),
        ]
        if fix:
            controls.append(ft.Button(content="Arreglar", on_click=lambda e, f=fix: run_validation_fix(f)))
        return ft.Container(
            content=ft.Column([
                ft.Row(controls, wrap=True),
                ft.Text(item.get("detail", ""), color="#8EA3B0", size=12),
            ]),
            padding=10,
            border_radius=10,
            bgcolor="#101827",
        )

    def refresh_final_validation(e=None):
        update_state_from_controls()
        report = final_validation_report()
        state["last_validation_report"] = report
        validation_summary.value = validation_summary_markdown(report)
        errors = sum(1 for x in report if x["level"] == "error")
        warns = sum(1 for x in report if x["level"] == "warn")
        validation_status.value = f"Validación: {errors} problemas, {warns} advertencias"

        important = [x for x in report if x["level"] in ["error", "warn"]]
        md = ["## Acciones sugeridas"]
        if important:
            for item in important[:8]:
                md.append(f"- **{validation_level_label(item['level'])}:** {item['category']} — {item['title']}. {item.get('detail','')}")
        else:
            md.append("- No hay problemas importantes detectados.")
        md.append("")
        md.append("Usa **Auto-fix seguro** para arreglar solo cosas automáticas. Las elecciones de personaje se resuelven en Builder.")
        validation_next_actions.value = "\n".join(md)

        detail_lines = ["## Detalle"]
        visible_items = []
        for item in report:
            if item["level"] == "ok" and not validation_show_ok_chk.value:
                continue
            visible_items.append(item)
            detail_lines.append(
                f"- **{validation_level_label(item['level'])}** · {item.get('category')} — {item.get('title')}: {item.get('detail','')}"
            )
        if not visible_items:
            detail_lines.append("- Sin elementos para mostrar con este filtro.")
        validation_detail_md.value = "\n".join(detail_lines)

        validation_list.controls.clear()
        for item in visible_items:
            validation_list.controls.append(validation_card(item))
        if not validation_list.controls:
            validation_list.controls.append(
                ft.Container(
                    content=ft.Text("Sin elementos para mostrar con este filtro.", color="#8EA3B0"),
                    padding=10,
                    border_radius=10,
                    bgcolor="#101827",
                )
            )

    def run_validation_fix(fix):
        update_state_from_controls()
        if fix == "apply_race":
            apply_race_profile()
        elif fix == "apply_class":
            apply_class_profile()
        elif fix == "cap_hp":
            max_hp = safe_int(hp_max_tf.value, 0)
            hp_current_tf.value = str(max(0, min(safe_int(hp_current_tf.value, 0), max_hp)))
            update_state_from_controls()
            refresh_all()
        elif fix == "recalc_ac":
            ac_tf.value = str(calculate_armor_class())
            update_state_from_controls()
            refresh_all()
        elif fix == "sync_spells":
            sync_spellcasting(False)
            refresh_spellcasting_panel()
        refresh_final_validation()
        page.update()

    def auto_fix_safe_validation(_=None):
        update_state_from_controls()
        # Solo arreglos seguros: no elige opciones por el usuario.
        if state.get("race") and state.get("race_asi_applied") != current_race_asi_key():
            apply_race_profile()
        if state.get("char_class") and (not state.get("proficient_saves") or safe_int(hp_max_tf.value, 0) <= 0):
            apply_class_profile()
        ac_tf.value = str(calculate_armor_class())
        if safe_int(hp_current_tf.value, 0) > safe_int(hp_max_tf.value, 0):
            hp_current_tf.value = hp_max_tf.value
        sync_spellcasting(False)
        refresh_all()
        page.snack_bar = ft.SnackBar(ft.Text("Arreglos seguros aplicados. Revisa pendientes manuales."))
        page.snack_bar.open = True
        page.update()

    def copy_validation_to_notes(_=None):
        report = final_validation_report()
        lines = ["# Validación final"]
        for item in report:
            if item["level"] == "ok" and not validation_show_ok_chk.value:
                continue
            lines.append(f"- [{validation_level_label(item['level'])}] {item['category']} — {item['title']}: {item.get('detail','')}")
        notes_tf.value = (notes_tf.value or "") + "\n\n" + "\n".join(lines)
        update_state_from_controls()
        refresh_all()
        page.update()


    def refresh_class_module_visibility():
        selected = class_dd.value or ""
        try:
            evolutionist_tab.visible = selected == "Evolutionist"
            soulshaper_tab.visible = selected == "Soulshaper"
            class_module_empty.visible = selected not in ["Evolutionist", "Soulshaper"]
            class_module_hint.value = (
                "Módulo activo: Evolutionist" if selected == "Evolutionist"
                else "Módulo activo: Soulshaper" if selected == "Soulshaper"
                else "Módulo de clase: no requerido para esta clase"
            )
        except Exception:
            pass


    def tabletop_notice(message):
        page.snack_bar = ft.SnackBar(ft.Text(str(message)))
        page.snack_bar.open = True
        page.update()

    def refresh_tabletop():
        table = table_state(state)
        tabletop_status.value = (
            f"PV {state.get('current_hp', 0)}/{state.get('max_hp', 0)} "
            f"(temporales {state.get('temp_hp', 0)}) | "
            f"CA {state.get('armor_class', 10)} | "
            f"Nivel {state.get('level', 1)}"
        )
        tabletop_conditions_list.controls = [
            ft.Row([
                ft.Text(item),
                ft.Button(content="Quitar", on_click=lambda e, key=item: tabletop_condition_action(key)),
            ]) for item in list(table["conditions"])
        ] or [ft.Text("Sin condiciones")]
        saves = table["death_saves"]
        tabletop_death_status.value = (
            f"Salvaciones de muerte: {saves['success']}/3 éxitos · {saves['failure']}/3 fallos"
        )
        tabletop_hit_dice_status.value = (
            f"Dados de golpe usados: {table['hit_dice_used']} / {state.get('level', 1)}"
        )
        tabletop_short_rest_status.value = (
            f"Beneficios de descanso corto: {table['short_rest_benefits']} / 2"
        )
        tabletop_money_status.value = f"Saldo: {table['currency']['gem_pieces']} gem pieces"
        tabletop_dice_history.controls = [
            ft.Text(
                f"{item['expression']} ({item['mode']}): {item['dice']} = {item['total']}",
                size=12, color="#8EA3B0",
            ) for item in table["dice_history"][:5]
        ]
        tabletop_money_history.controls = [
            ft.Text(f"{item['delta']:+d} gp — {item['reason']}", size=12, color="#8EA3B0")
            for item in table["currency"]["transactions"][:5]
        ]

    def tabletop_action(operation, message):
        update_state_from_controls()
        try:
            result = operation()
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            tabletop_notice(exc)
            return
        hp_current_tf.value = str(state.get("current_hp", 0))
        hp_temp_tf.value = str(state.get("temp_hp", 0))
        refresh_tabletop()
        page.update()
        if message:
            tabletop_notice(message(result) if callable(message) else message)

    def tabletop_roll_action(_=None):
        def operation():
            value = record_roll(
                state, tabletop_dice_expression.value or "1d20",
                tabletop_roll_mode.value or "normal",
            )
            tabletop_dice_result.value = (
                f"{value['dice']} {value['modifier']:+d} = {value['total']}"
            )
            return value
        tabletop_action(operation, "")

    def tabletop_hp_action(kind):
        def operation():
            amount = int(tabletop_hp_amount.value or "0")
            return apply_damage(state, amount) if kind == "damage" else tabletop_heal(state, amount)
        tabletop_action(operation, "")

    def tabletop_condition_action(key=None):
        name = key or tabletop_condition.value
        tabletop_action(lambda: toggle_condition(state, name), "")

    def tabletop_death_action(kind):
        tabletop_action(lambda: death_save(state, kind), "")

    def tabletop_hit_die_action(_=None):
        def operation():
            selected = get_selected(classes, class_dd.value)
            hit_die_value_from_class = selected.get("hit_die", "") if selected else ""
            sides = hit_die_value(hit_die_value_from_class)
            if sides not in (6, 8, 10, 12):
                raise ValueError("Selecciona una clase con dado de golpe documentado")
            used = table_state(state)["hit_dice_used"]
            if used >= max(1, int(state.get("level") or 1)):
                raise ValueError("No quedan dados de golpe disponibles")
            value = roll_dice(f"1d{sides}")["total"]
            constitution_modifier = ability_modifier(int(state.get("abilities", {}).get("con", 10)))
            actual_heal = tabletop_heal(state, max(1, value + constitution_modifier))
            spend_hit_die(state)
            return {"roll": value, "heal": actual_heal}
        tabletop_action(operation, lambda result: (
            f"Dado: {result['roll']}; PV recuperados: {result['heal']}"
        ))

    def tabletop_rest_action(kind):
        def operation():
            if kind == "long" and not tabletop_rest_confirm.value:
                raise ValueError("Confirma cinco días de descanso en un lugar seguro")
            result = take_rest(state, kind)
            if kind == "long":
                tabletop_rest_confirm.value = False
                # Las condiciones y recursos especiales no se borran ni reinician sin reglas.
            return result
        tabletop_action(operation, "Descanso registrado; revisar recuperación de recursos de clase manualmente.")

    def tabletop_money_action(kind):
        def operation():
            amount = int(tabletop_gems_amount.value or "0")
            return change_gems(
                state, amount if kind == "income" else -amount,
                tabletop_gems_note.value or "",
            )
        tabletop_action(operation, "")

    def refresh_progression():
        entries = state.get("progression_log") or []
        choices = state.get("progression_decisions") or []
        progression_log_column.controls = [
            ft.Text(f"Nv. {row.get('from')} → {row.get('to')}: PV +{row.get('hp_gain')}",
                    size=12, color="#8EA3B0")
            for row in entries[-6:][::-1] if isinstance(row, dict)
        ] + [
            ft.Text(f"Decisión (nv. {row.get('level')}): {row.get('description')}",
                    size=12, color="#8EA3B0")
            for row in choices[-6:][::-1] if isinstance(row, dict)
        ]
        if not progression_log_column.controls:
            progression_log_column.controls = [ft.Text("Sin progresiones registradas.")]

    def progression_get_class():
        selected = get_selected(classes, class_dd.value)
        if not selected:
            raise ValueError("Selecciona primero una clase.")
        return selected

    def progression_parameters():
        method = progression_hp_method.value or "average"
        raw = (progression_hp_roll.value or "").strip()
        if method == "average":
            return method, None
        if not raw or not re.fullmatch(r"[0-9]{1,3}", raw):
            raise ValueError("Indica un número entero para la tirada o incremento.")
        return method, int(raw)

    def progression_preview_action(_=None):
        update_state_from_controls()
        try:
            method, roll_value = progression_parameters()
            proposal = preview_level_up(state, progression_get_class(), method, roll_value)
        except (ValueError, TypeError) as exc:
            progression_preview["value"] = None
            progression_confirm.value = False
            page.snack_bar = ft.SnackBar(ft.Text(str(exc)))
            page.snack_bar.open = True
            page.update()
            return
        progression_preview["value"] = proposal
        progression_confirm.value = False
        pending = "\n".join(f"- {item}" for item in proposal["pending"])
        progression_preview_text.value = (
            f"### Nivel {proposal['from_level']} → {proposal['to_level']}\n"
            f"PV máximos: {proposal['max_hp_before']} → {proposal['max_hp_after']} "
            f"(+{proposal['hp_gain']})  \n"
            f"Bonificación de competencia: +{proposal['proficiency_before']} "
            f"→ +{proposal['proficiency_after']}  \n"
            f"**Elecciones o revisiones pendientes:**\n{pending}"
        )
        page.update()

    def progression_apply_action(_=None):
        if not progression_confirm.value or progression_preview["value"] is None:
            page.snack_bar = ft.SnackBar(ft.Text("Previsualiza y confirma antes de aplicar."))
            page.snack_bar.open = True
            page.update()
            return
        update_state_from_controls()
        try:
            method, roll_value = progression_parameters()
            new_preview = preview_level_up(state, progression_get_class(), method, roll_value)
            if new_preview != progression_preview["value"]:
                raise ValueError("La ficha o el método cambiaron: genera una nueva vista previa.")
            result = apply_level_up(state, progression_get_class(), method, roll_value)
        except (ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(str(exc)))
            page.snack_bar.open = True
            page.update()
            return
        level_dd.value = str(result["to_level"])
        hp_max_tf.value = str(state["max_hp"])
        hp_current_tf.value = str(state["current_hp"])
        progression_preview["value"] = None
        progression_confirm.value = False
        progression_preview_text.value = "Nivel aplicado. Revisa elecciones pendientes antes de guardar."
        refresh_all()
        page.update()

    def progression_initialize_hp(_=None):
        update_state_from_controls()
        try:
            points = initialize_hit_points(state, progression_get_class())
        except (ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(str(exc)))
            page.snack_bar.open = True
            page.update()
            return
        hp_max_tf.value = hp_current_tf.value = str(points)
        progression_preview["value"] = None
        refresh_all()
        page.update()

    def progression_record_choice(_=None):
        update_state_from_controls()
        try:
            choose_progression_note(state, progression_note_tf.value)
        except (ValueError, TypeError) as exc:
            page.snack_bar = ft.SnackBar(ft.Text(str(exc)))
            page.snack_bar.open = True
            page.update()
            return
        progression_note_tf.value = ""
        refresh_progression()
        page.update()

    def refresh_all(_=None):
        refresh_change_history()
        refresh_progression()
        refresh_tabletop()
        refresh_identity()
        refresh_stats()
        refresh_skill_guide()
        refresh_weapons()
        refresh_weapon_catalog()
        refresh_equipment()
        refresh_spells()
        refresh_spell_options()
        refresh_spell_info()
        refresh_spellcasting_panel()
        refresh_magic_items()
        refresh_builder()
        refresh_pending_actions()
        refresh_creation_flow()
        refresh_class_automation()
        refresh_evolutionist_module()
        refresh_soulshaper_module()
        refresh_class_module_visibility()
        refresh_final_validation()

    def add_weapon(_=None):
        update_state_from_controls()
        selected_weapon = get_selected(weapons_db, weapon_quick_dd.value)
        name = weapon_name.value or (selected_weapon.get("name") if selected_weapon else "")
        if not name:
            return
        notes = weapon_notes.value or weapon_notes_from_data(selected_weapon)
        state["weapons"].append({
            "name": name,
            "ability": weapon_ability.value or (selected_weapon.get("suggested_ability") if selected_weapon else "dex"),
            "damage": weapon_damage.value or (selected_weapon.get("damage") if selected_weapon else ""),
            "damage_type": selected_weapon.get("damage_type") if selected_weapon else "",
            "category": selected_weapon.get("category") if selected_weapon else "",
            "requirement": selected_weapon.get("requirement") if selected_weapon else None,
            "properties": selected_weapon.get("properties", []) if selected_weapon else [],
            "proficient": bool(weapon_prof.value),
            "notes": notes or "",
        })
        weapon_quick_dd.value = None
        weapon_name.value = ""
        weapon_damage.value = ""
        weapon_notes.value = ""
        refresh_weapons()
        refresh_equipment_automation()
        page.update()

    def remove_weapon(idx):
        update_state_from_controls()
        if 0 <= idx < len(state.get("weapons", [])):
            state["weapons"].pop(idx)
        refresh_weapons()
        refresh_weapon_catalog()
        refresh_equipment_automation()
        refresh_final_validation()
        page.update()

    def add_equipment(_=None):
        update_state_from_controls()
        selected_gear = get_selected(gear_db, gear_quick_dd.value)
        name = gear_quick_dd.value or gear_name.value
        if not name:
            return
        notes = gear_notes.value or ""
        if selected_gear:
            cost = selected_gear.get("cost_gp")
            cost_txt = f"{cost} gp" if cost is not None else "—"
            notes = notes or f"{selected_gear.get('category_es') or selected_gear.get('category','')} | {cost_txt} | {selected_gear.get('summary','')}"
        state["equipment"].append({
            "name": name,
            "qty": safe_int(gear_qty.value, 1),
            "notes": notes,
        })
        gear_name.value = ""
        gear_quick_dd.value = None
        gear_qty.value = "1"
        gear_notes.value = ""
        refresh_equipment()
        refresh_equipment_automation()
        page.update()

    def remove_equipment(idx):
        update_state_from_controls()
        if 0 <= idx < len(state["equipment"]):
            state["equipment"].pop(idx)
        refresh_equipment()
        page.update()

    def add_spell(_=None):
        update_state_from_controls()
        if not spell_dd.value:
            return
        selected = get_selected(spells_db, spell_dd.value)
        if any(sp.get("name") == spell_dd.value for sp in state.get("spells", [])):
            page.snack_bar = ft.SnackBar(ft.Text("Ese hechizo ya estaba añadido."))
            page.snack_bar.open = True
            page.update()
            return
        notes = ""
        if selected:
            notes_parts = [
                selected.get("school", ""),
                f"Clases: {', '.join(selected.get('classes', []))}",
                selected.get("summary", ""),
            ]
            notes = " | ".join([x for x in notes_parts if x])
        state["spells"].append({
            "name": spell_dd.value,
            "level": safe_int(spell_level_dd.value, selected.get("level", 0) if selected else 0),
            "school": selected.get("school", "") if selected else "",
            "classes": selected.get("classes", []) if selected else [],
            "casting_time": selected.get("casting_time", "") if selected else "",
            "range": selected.get("range", "") if selected else "",
            "duration": selected.get("duration", "") if selected else "",
            "prepared": bool(spell_prepared_chk.value),
            "source": spell_source_dd.value or "Manual",
            "notes": notes,
        })
        refresh_spells()
        refresh_spellcasting_panel()
        page.update()

    def remove_spell(idx):
        update_state_from_controls()
        if 0 <= idx < len(state["spells"]):
            state["spells"].pop(idx)
        refresh_spells()
        refresh_spellcasting_panel()
        page.update()

    def bind_refresh(control):
        try:
            control.on_select = refresh_all
        except Exception:
            pass
        try:
            control.on_change = refresh_all
        except Exception:
            pass

    for c in [level_dd, subclass_dd, background_dd, spellcasting_ability]:
        bind_refresh(c)

    def race_changed(e):
        update_subrace_options()
        apply_effective_race_speed()
        refresh_all()
        page.update()

    def subrace_changed(e):
        apply_effective_race_speed()
        refresh_all()
        page.update()

    def class_changed(e):
        update_subclass_options()
        refresh_all()
        page.update()

    for event_name in ["on_select", "on_change"]:
        try:
            setattr(race_dd, event_name, race_changed)
        except Exception:
            pass
        try:
            setattr(subrace_dd, event_name, subrace_changed)
        except Exception:
            pass
        try:
            setattr(class_dd, event_name, class_changed)
        except Exception:
            pass
    for f in ability_fields.values():
        bind_refresh(f)
    for c in list(skill_checks.values()) + list(save_checks.values()):
        bind_refresh(c)

    def on_skill_manual_change(skill_name):
        if not skill_checks[skill_name].value:
            ledger = dict(current_skill_ledger())
            for key, selected in ledger.items():
                if isinstance(selected, list) and skill_name in selected:
                    ledger[key] = [x for x in selected if x != skill_name]
            state["guided_skill_choices"] = ledger
            state["guided_skill_auto_checked"] = [
                x for x in (state.get("guided_skill_auto_checked") or []) if x != skill_name
            ]
        refresh_all()
        page.update()

    for skill_name, checkbox in skill_checks.items():
        checkbox.on_change = lambda e, name=skill_name: on_skill_manual_change(name)
        checkbox.on_select = lambda e, name=skill_name: on_skill_manual_change(name)

    identity_tab = ft.Row(
        [
            panel("Identidad", [
                name_tf,
                handle_tf,
                ft.Row([level_dd, pb_text]),
                race_dd,
                subrace_dd,
                class_dd,
                subclass_dd,
                background_dd,
                ft.Button(content="Aplicar background", on_click=apply_background),
                ft.Button(content="Aplicar raza", on_click=apply_race_profile),
                ft.Button(content="Aplicar clase", on_click=apply_class_profile),
                ft.Button(content="Construir todo (aplicar selecciones)", on_click=build_all_explained),
            ], expand=True),
            panel("Resumen de selección", [race_info, class_info, background_info], expand=True),
        ],
        expand=True,
    )

    stats_grid = ft.Column(
        [
            ft.Container(
                content=ft.Column([
                    ft.Text("Asignación inicial de atributos", color="#FF3B7F", weight=ft.FontWeight.BOLD, size=16),
                    ft.Row([ability_method_dd, ability_roll_button], wrap=True),
                    ability_generator_help,
                    ability_generator_rolls,
                    ft.Row(list(ability_pick_dd.values()), wrap=True, spacing=6, run_spacing=4),
                    ability_generator_summary,
                    ability_race_status,
                    ability_apply_button,
                    ft.Text(
                        "Aplicar reemplaza los seis atributos actuales. Conserva los ASI registrados, "
                        "pero otros ajustes manuales no registrados deberán revisarse.",
                        color="#FFD36E", size=12, selectable=True,
                    ),
                ], spacing=6),
                padding=10, border_radius=10, bgcolor="#101827",
            ),
            ft.Row(
                [
                    ft.Container(
                        content=ft.Column([ability_fields[k], ability_mod_text[k]], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=8,
                        border_radius=10,
                        bgcolor="#101827",
                    )
                    for k in ABILITIES
                ],
                wrap=True,
            ),
            ft.Row([ac_tf, armor_dd, shield_dd, ft.Button(content="Calcular CA", on_click=apply_armor)], wrap=True),
            armor_info,
            ft.Row([speed_tf, hp_max_tf, hp_current_tf, hp_temp_tf, initiative_text], wrap=True),
            ft.Text("Salvaciones", size=16, color="#FF3B7F"),
            ft.Row([save_checks[k] for k in ABILITIES], wrap=True),
        ]
    )

    stats_tab = ft.Row(
        [
            panel("Estadísticas", [stats_grid], expand=True),
            panel("Habilidades", [
                ft.Text("Asistente de competencias por origen", size=16, color="#FF3B7F"),
                guided_skill_status,
                guided_skill_cards,
                ft.Divider(),
                ft.Text("Edición manual (sin bloqueos)", size=14, color="#8EA3B0"),
            ] + skill_rows, expand=True),
        ],
        expand=True,
    )

    weapons_tab = ft.Row(
        [
            panel("Armas del personaje", [
                weapon_cards_box,
            ], expand=True),
            panel("Catálogo de armas", [
                weapon_catalog_status,
                weapon_catalog_search,
                weapon_catalog_box,
                ft.Text("Usa Añadir desde el catálogo. El panel manual fue removido porque era redundante y generaba cuadros grises.", color="#8EA3B0"),
            ], expand=True),
        ],
        expand=True,
    )

    equipment_tab = ft.Row(
        [
            panel("Equipo automático", [
                ft.Row([equipment_weapon_1_dd, equipment_weapon_2_dd], wrap=True),
                ft.Row([equipment_focus_dd, equipment_money_roll_tf], wrap=True),
                ft.Row([
                    ft.Button(content="Autorellenar armas", on_click=autofill_weapon_selection),
                    ft.Button(content="Aplicar equipo inicial", on_click=apply_starting_equipment),
                    ft.Button(content="Aplicar armadura sugerida", on_click=apply_suggested_armor),
                ], wrap=True),
                equipment_pack_status,
                equipment_armor_suggestion,
                ft.Divider(),
                ft.Text("Resumen", size=16, color="#FF3B7F"),
                equipment_auto_info,
                ft.Divider(),
                ft.Text("Añadir equipo manual se removió de esta vista porque era la zona que generaba el cuadro gris. Si hace falta, lo rearmamos después en una pestaña simple.", color="#8EA3B0"),
            ], expand=True),
            panel("Inventario", [equipment_list_box], expand=True),
        ],
        expand=True,
    )

    spells_tab = ft.Row(
        [
            panel("Spellcasting", [
                ft.Row([
                    spellcasting_ability,
                    spell_save_dc_text,
                    spell_attack_text,
                ], wrap=True),
                spellcasting_auto_info,
                ft.Row([
                    ft.Button(content="Usar clase actual como filtro", on_click=use_current_class_filter),
                    ft.Button(content="Sincronizar slots", on_click=lambda e: (sync_spellcasting(False), refresh_spellcasting_panel(), page.update())),
                    ft.Button(content="Reset slots", on_click=reset_spell_slots),
                ], wrap=True),
                spell_slots_status,
                spell_known_status,
                spell_slots_list,
                ft.Divider(),
                ft.Text("Slot manual", size=16, color="#FF3B7F"),
                ft.Row([spell_slot_level_dd, spell_slot_max_tf, ft.Button(content="Añadir/editar slot", on_click=add_manual_spell_slot)], wrap=True),
            ], expand=True),
            panel("Catálogo / añadir hechizo", [
                spell_data_status,
                ft.Row([spell_filter_class_dd, spell_filter_level_dd], wrap=True),
                ft.Row([spell_catalog_search, ft.Button(content="Mostrar todos", on_click=show_all_spells)], wrap=True),
                spell_catalog_box,
                ft.Divider(),
                ft.Row([spell_dd, spell_level_dd], wrap=True),
                ft.Row([spell_source_dd, spell_prepared_chk], wrap=True),
                spell_info,
                ft.Button(content="Añadir hechizo seleccionado", on_click=add_spell),
            ], expand=True),
            panel("Detalle / Hechizos del personaje", [
                spell_selected_detail,
                ft.Divider(),
                spell_show_prepared_only,
                spells_list_box,
            ], expand=True),
        ],
        expand=True,
    )

    creation_flow_tab = ft.Row(
        [
            panel("Asistente de creación", [
                creation_step_title,
                creation_progress_text,
                creation_step_info,
                ft.Row([
                    ft.Button(content="Anterior", on_click=prev_creation_step),
                    ft.Button(content="Ejecutar paso actual", on_click=run_current_creation_actions),
                    ft.Button(content="Siguiente", on_click=next_creation_step),
                ], wrap=True),
                ft.Divider(),
                ft.Button(content="Construir todo (aplicar selecciones)", on_click=build_all_explained),
            ], expand=True),
            panel("Checklist y explicación", [
                creation_checklist_info,
            ], expand=True),
        ],
        expand=True,
    )

    builder_tab = ft.Row(
        [
            panel("Resumen del personaje", [
                builder_status,
                ft.Row([
                    ft.Button(content="Aplicar raza", on_click=apply_race_profile),
                    ft.Button(content="Aplicar clase", on_click=apply_class_profile),
                    ft.Button(content="Construir todo (aplicar selecciones)", on_click=build_all_explained),
                ], wrap=True),
                builder_summary,
                ft.Button(content="Copiar resumen a notas", on_click=copy_summary_to_notes),
            ], expand=True),
            panel("Resolver elecciones", [
                ft.Text("ASI a elección", size=16, color="#FF3B7F"),
                ft.Row([builder_asi_ability_dd, builder_asi_amount_dd, ft.Button(content="Aplicar ASI", on_click=apply_manual_asi_choice)], wrap=True),
                ft.Divider(),
                ft.Text("Skills", size=16, color="#FF3B7F"),
                ft.Row([builder_skill_dd, ft.Button(content="Aplicar skill", on_click=apply_builder_skill_choice)], wrap=True),
                ft.Divider(),
                ft.Text("Idiomas", size=16, color="#FF3B7F"),
                ft.Row([builder_language_dd, builder_language_custom, ft.Button(content="Añadir idioma", on_click=add_builder_language)], wrap=True),
                ft.Divider(),
                ft.Text("Herramientas", size=16, color="#FF3B7F"),
                ft.Row([builder_tool_dd, builder_tool_custom, ft.Button(content="Añadir herramienta", on_click=add_builder_tool)], wrap=True),
                ft.Divider(),
                ft.Text("Cantrips / hechizos opcionales", size=16, color="#FF3B7F"),
                ft.Row([builder_optional_spell_dd, ft.Button(content="Añadir opcional", on_click=add_builder_optional_spell)], wrap=True),
                ft.Divider(),
                builder_choices_list,
            ], expand=True),
            panel("Pendientes accionables", [
                pending_actions_status,
                pending_actions_list,
                ft.Divider(),
                builder_pending,
            ], expand=True),
        ],
        expand=True,
    )

    class_auto_tab = ft.Row(
        [
            panel("Clase: rasgos por nivel", [
                ft.Row([
                    class_feature_filter_dd,
                    ft.Button(content="Aplicar clase", on_click=apply_class_profile),
                    ft.Button(content="Reset recursos", on_click=reset_class_resources),
                ], wrap=True),
                class_auto_info,
            ], expand=True),
            panel("Clase: recursos", [
                class_resources_list,
                ft.Divider(),
                ft.Text("Agregar recurso manual", size=16, color="#FF3B7F"),
                ft.Row([class_resource_name, class_resource_current, class_resource_max, class_resource_reset], wrap=True),
                ft.Button(content="Añadir recurso", on_click=add_manual_class_resource),
            ], expand=True),
        ],
        expand=True,
    )

    progression_tab = ft.Column(
        expand=True, scroll=ft.ScrollMode.AUTO, spacing=12,
        controls=[
            panel("Asistente de subida de nivel", [
                ft.Text("Una subida por confirmación; nunca modifica la ficha al previsualizar.",
                        color="#8EA3B0"),
                ft.Row([progression_hp_method, progression_hp_roll,
                        ft.Button(content="Vista previa", on_click=progression_preview_action)], wrap=True),
                progression_preview_text, progression_confirm,
                ft.Row([
                    ft.Button(content="Aplicar nivel y PV", on_click=progression_apply_action),
                    ft.Button(content="PV iniciales (solo nivel 1, si están vacíos)",
                              on_click=progression_initialize_hp),
                ], wrap=True),
                ft.Text("Dotes, rasgos, subclases y hechizos sin datos completos: revisar y registrar.",
                        color="#8EA3B0", size=12),
            ]),
            panel("Decisiones y seguimiento", [
                ft.Row([progression_note_tf,
                        ft.Button(content="Registrar elección", on_click=progression_record_choice)], wrap=True),
                progression_log_column,
            ]),
        ],
    )

    evolutionist_tab = ft.Row(
        [
            panel("Evolutionist", [
                evo_info,
                ft.Button(content="Aplicar beneficios estáticos", on_click=apply_evo_static_benefits),
                ft.Divider(),
                ft.Text("Metabolic Ignition", size=16, color="#FF3B7F"),
                ft.Row([evo_ignition_dd, evo_dual_ignition_chk], wrap=True),
                ft.Row([
                    ft.Button(content="Iniciar ignition", on_click=start_evo_ignition),
                    ft.Button(content="Mantener otro turno", on_click=continue_evo_ignition),
                    ft.Button(content="Terminar ignition", on_click=end_evo_ignition),
                ], wrap=True),
                evo_ignition_status,
                ft.Row([
                    evo_undying_status,
                    ft.Button(content="Usar Undying +5 DC", on_click=use_evo_undying),
                    ft.Button(content="Reset Undying", on_click=reset_evo_undying),
                ], wrap=True),
            ], expand=True),
            panel("Augmentations", [
                ft.Row([evo_aug_dd, ft.Button(content="Añadir augmentation", on_click=add_evo_augmentation)], wrap=True),
                evo_aug_list,
            ], expand=True),
            panel("Upgrades", [
                ft.Row([evo_upgrade_dd, ft.Button(content="Desarrollar upgrade", on_click=add_evo_upgrade)], wrap=True),
                ft.Text("Desarrollados", size=16, color="#FF3B7F"),
                evo_dev_list,
                ft.Divider(),
                ft.Text("Activos", size=16, color="#FF3B7F"),
                evo_active_list,
            ], expand=True),
        ],
        expand=True,
    )

    soulshaper_tab = ft.Row(
        [
            panel("Soulshaper", [
                soul_info,
                ft.Row([soul_aspect_dd, soul_second_aspect_dd, soul_damage_type_dd], wrap=True),
                ft.Row([
                    ft.Button(content="Aplicar Soulshaper", on_click=apply_soulshaper_profile),
                    ft.Button(content="Usar Soul Surge", on_click=use_soul_surge),
                    ft.Button(content="Terminar Surge", on_click=end_soul_surge),
                    ft.Button(content="Long Rest Soulshaper", on_click=reset_soul_long_rest),
                ], wrap=True),
                soul_surge_status,
                ft.Row([
                    ft.Button(content="Usar Spectral Sight", on_click=use_spectral_sight),
                    soul_spectral_status,
                ], wrap=True),
                ft.Row([
                    ft.Button(content="Usar Spiritual Meditation", on_click=use_spiritual_meditation),
                    soul_meditation_status,
                ], wrap=True),
            ], expand=True),
            panel("Disciplina", [
                soul_discipline_info,
                ft.Button(content="Añadir discipline spells", on_click=add_soul_discipline_spells),
                ft.Divider(),
                soul_resources_list,
                ft.Row([
                    ft.Button(content="Manifest Soul on/off", on_click=toggle_manifestation),
                    ft.Button(content="Conjurar soulblade", on_click=conjure_soulblade),
                    ft.Button(content="Limpiar soulblades", on_click=clear_soulblades),
                    ft.Button(content="Añadir arma Soulblade", on_click=add_soulblade_weapon),
                ], wrap=True),
                ft.Row([
                    ft.Button(content="Soulblade Overdrive on/off", on_click=toggle_soulblade_overdrive),
                ], wrap=True),
            ], expand=True),
            panel("Reaper / Guardian", [
                ft.Row([soul_path_dd], wrap=True),
                soul_path_status,
                ft.Row([
                    ft.Button(content="Usar reacción", on_click=use_reaper_guardian),
                    ft.Button(content="+ Fragmento", on_click=add_soul_fragment),
                    ft.Button(content="- Fragmento", on_click=spend_soul_fragment),
                ], wrap=True),
            ], expand=True),
        ],
        expand=True,
    )

    class_module_hint = ft.Text("Módulo de clase", size=16, color="#FF3B7F")
    class_module_empty = panel("Módulo de clase", [
        ft.Text(
            "Este espacio se activa automáticamente solo para clases con módulo especial.\n\n"
            "Selecciona Evolutionist para ver augmentations, upgrades e ignition.\n"
            "Selecciona Soulshaper para ver Soul Surge, aspectos y disciplinas.",
            color="#8EA3B0",
        )
    ], expand=True)

    class_module_tab = ft.Column(
        [
            class_module_hint,
            class_module_empty,
            evolutionist_tab,
            soulshaper_tab,
        ],
        expand=True,
    )

    pdf_download_status = ft.Text("Aún no se ha generado ningún archivo.", color="#8EA3B0", selectable=True)
    export_link_md = ft.Markdown("", selectable=True, extension_set=ft.MarkdownExtensionSet.GITHUB_WEB)
    export_url_text = ft.Text("", color="#8EA3B0", selectable=True)
    pdf_open_btn = ft.Button(content="Intentar abrir último archivo", on_click=open_last_pdf, visible=False)

    change_history_box = ft.Column(spacing=5, scroll=ft.ScrollMode.AUTO)
    glossary_info = ft.Markdown(glossary_markdown(), selectable=True)

    def refresh_change_history():
        changes = state.get("change_history") or []
        change_history_box.controls = [
            ft.Text(
                f"{entry.get('at', '—')} · {entry.get('source', 'guardado')} · "
                f"{', '.join(entry.get('fields', []))}",
                size=12, color="#8EA3B0",
            )
            for entry in changes[:15] if isinstance(entry, dict)
        ] or [ft.Text("Sin cambios registrados.")]

    notes_tab = ft.Row(
        [
            panel("Notas", [notes_tf], expand=True),
            panel("Archivo / exportar", [
                ft.Text("La exportación queda aquí para no cargar el encabezado.", color="#8EA3B0"),
                ft.Button(content="Exportar MD", on_click=export_character_md),
                ft.Button(content="Exportar TXT", on_click=export_character_txt),
                ft.Button(content="Exportar HTML", on_click=export_character_html),
                ft.Button(content="Exportar PDF", on_click=export_character_pdf),
                ft.Button(content="Ficha solo lectura HTML", on_click=export_character_readonly),
                pdf_open_btn,
                export_link_md,
                export_url_text,
                pdf_download_status,
                ft.Divider(),
                ft.Text("Historial de cambios", size=15, color="#FF3B7F"),
                change_history_box,
                ft.Divider(),
                glossary_info,
                ft.Divider(),
                ft.Text("Cada exportación se abre en una nueva pestaña y queda respaldada en exports/ y assets/downloads/.", color="#8EA3B0"),
            ], expand=True),
        ],
        expand=True,
    )

    validation_tab = ft.Row(
        [
            panel("Validación", [
                validation_status,
                validation_summary,
                validation_next_actions,
                ft.Row([
                    ft.Button(content="Actualizar validación", on_click=lambda e: (refresh_final_validation(), page.update())),
                    ft.Button(content="Auto-fix seguro", on_click=auto_fix_safe_validation),
                    ft.Button(content="Copiar reporte a notas", on_click=copy_validation_to_notes),
                ], wrap=True),
                validation_show_ok_chk,
                ft.Divider(),
                validation_detail_md,
            ], expand=True),
        ],
        expand=True,
    )

    rules_tab = ft.Row(
        [
            panel("Reglas Crystalpunk", [
                rules_info,
                ft.Divider(),
                ft.Text("Control rápido removido", size=16, color="#FF3B7F"),
                ft.Text("Reglas y objetos mágicos configurables por campaña.", color="#8EA3B0"),
                ft.Row([
                    ft.Button(content="Cargar reglas de campaña", on_click=load_campaign_rule_controls),
                    ft.Button(content="Guardar reglas de campaña", on_click=save_campaign_rule_controls),
                ], wrap=True),
                campaign_rules_status,
                ft.Column(controls=list(rule_toggle_controls.values()), spacing=4),
                ft.Divider(),
                magic_slots_text, magic_item_warnings,
                ft.Row([
                    magic_item_name, magic_item_rarity, magic_item_attunement,
                    magic_item_charges_input, magic_item_awaken_input,
                    ft.Button(content="Agregar objeto", on_click=add_magic_item),
                ], wrap=True),
                magic_items_list_box,
                ft.Row([
                    magic_item_ritual_confirmation,
                    ft.Button(content="Recargar cargas (descanso y ritual)", on_click=magic_recharge_action),
                ], wrap=True),
                magic_items_summary,
                ft.Divider(),
                severed_dc_text, edge_result,
            ], expand=True),
        ],
        expand=True,
    )

    tabletop_tab = ft.Column(
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=12,
        controls=[
            panel("Estado de mesa", [tabletop_status, tabletop_hit_dice_status,
                ft.Row([tabletop_hp_amount,
                        ft.Button(content="Aplicar daño", on_click=lambda e: tabletop_hp_action("damage")),
                        ft.Button(content="Curar", on_click=lambda e: tabletop_hp_action("heal")),
                        ft.Button(content="Gastar dado de golpe", on_click=tabletop_hit_die_action)], wrap=True),
                tabletop_death_status,
                ft.Row([
                    ft.Button(content="Éxito", on_click=lambda e: tabletop_death_action("success")),
                    ft.Button(content="Fallo", on_click=lambda e: tabletop_death_action("failure")),
                    ft.Button(content="Reiniciar salvaciones", on_click=lambda e: tabletop_death_action("reset")),
                ], wrap=True),
            ]),
            panel("Tiradas", [
                ft.Row([tabletop_dice_expression, tabletop_roll_mode,
                    ft.Button(content="Tirar", on_click=tabletop_roll_action)], wrap=True),
                tabletop_dice_result, tabletop_dice_history,
            ]),
            panel("Condiciones", [
                ft.Row([tabletop_condition,
                    ft.Button(content="Activar / quitar", on_click=lambda e: tabletop_condition_action())], wrap=True),
                tabletop_conditions_list,
            ]),
            panel("Descansos", [
                tabletop_short_rest_status, tabletop_rest_confirm,
                ft.Row([
                    ft.Button(content="Descanso corto (10 min a 8 h)", on_click=lambda e: tabletop_rest_action("short")),
                    ft.Button(content="Descanso largo (5 días)", on_click=lambda e: tabletop_rest_action("long")),
                ], wrap=True),
                ft.Text("Los descansos no reinician recursos especiales sin reglas verificadas.",
                        color="#8EA3B0", size=12),
            ]),
            panel("Economía: gem pieces", [
                tabletop_money_status,
                ft.Row([tabletop_gems_amount, tabletop_gems_note,
                    ft.Button(content="Ingreso", on_click=lambda e: tabletop_money_action("income")),
                    ft.Button(content="Gasto", on_click=lambda e: tabletop_money_action("expense"))], wrap=True),
                tabletop_money_history,
            ]),
        ],
    )

    gm_tab = build_gm_tab(page, campaign_dir, CAMPAIGNS_DIR, dd_option)

    tab_labels = ["Identidad", "Flujo", "Builder", "Clase", "Progresión", "Módulo Clase", "Stats", "Mesa", "Armas", "Equipo", "Hechizos", "Validación", "Reglas", "Notas", "Director"]
    tab_contents = [identity_tab, creation_flow_tab, builder_tab, class_auto_tab, progression_tab, class_module_tab, stats_tab, tabletop_tab, weapons_tab, equipment_tab, spells_tab, validation_tab, rules_tab, notes_tab, gm_tab]

    try:
        validation_show_ok_chk.on_change = lambda e: (refresh_final_validation(), page.update())
    except Exception:
        pass

    for c in [revivals_tf, severed_penalty_tf, edge_roll_tf, edge_has_chk, edge_enemy_chk, magic_item_rarity, magic_item_attunement]:
        try:
            c.on_change = refresh_rules_panel
        except Exception:
            pass

    for c in [class_feature_filter_dd]:
        try:
            c.on_change = lambda e: (refresh_class_automation(), page.update())
        except Exception:
            pass

    for c in [soul_aspect_dd, soul_second_aspect_dd, soul_damage_type_dd, soul_path_dd]:
        try:
            c.on_change = lambda e: (refresh_soulshaper_module(), page.update())
        except Exception:
            pass

    for c in [equipment_weapon_1_dd, equipment_weapon_2_dd, equipment_focus_dd, equipment_money_roll_tf, armor_dd, shield_dd]:
        try:
            c.on_change = lambda e: (refresh_equipment_automation(), page.update())
        except Exception:
            pass

    for c in [spell_filter_class_dd, spell_filter_level_dd]:
        try:
            c.on_change = lambda e: (refresh_spell_options(), page.update())
        except Exception:
            pass
    for c in [spell_dd]:
        try:
            c.on_change = lambda e: (refresh_spell_info(), page.update())
        except Exception:
            pass
    for c in [spell_show_prepared_only]:
        try:
            c.on_change = lambda e: (refresh_spells(), page.update())
        except Exception:
            pass

    for c in [spell_catalog_search]:
        try:
            c.on_change = lambda e: (refresh_spell_catalog(), page.update())
        except Exception:
            pass
    for c in [weapon_catalog_search]:
        try:
            c.on_change = lambda e: (refresh_weapon_catalog(), page.update())
        except Exception:
            pass


    tabs = ft.Tabs(
        selected_index=0,
        length=len(tab_labels),
        expand=True,
        content=ft.Column(
            expand=True,
            controls=[
                ft.TabBar(
                    tabs=[ft.Tab(label=label) for label in tab_labels],
                ),
                ft.TabBarView(
                    expand=True,
                    controls=tab_contents,
                ),
            ],
        ),
    )

    refresh_character_selector()
    refresh_spell_options()
    refresh_weapon_catalog()
    refresh_class_module_visibility()
    darken_control_tree(header)
    darken_control_tree(tabs)
    web_background_path = pick_background_file()
    web_background_src = background_asset_src(web_background_path)

    app_content = ft.Column(
        controls=[header, tabs],
        expand=True,
        spacing=10,
    )

    if web_background_src:
        page.add(
            ft.Stack(
                expand=True,
                controls=[
                    ft.Image(
                        src=web_background_src,
                        fit="cover",
                        expand=True,
                        opacity=0.18,
                    ),
                    ft.Container(
                        content=app_content,
                        expand=True,
                    ),
                ],
            )
        )
    else:
        page.add(header, tabs)
    apply_state_to_controls()
    refresh_all()
    refresh_spell_dropdown()
    page.update()


if __name__ == "__main__":
    if hasattr(ft, "run"):
        ft.run(main)
    else:
        ft.app(target=main)
