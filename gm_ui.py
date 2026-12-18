"""Pestaña local del director de juego (Flet)."""
from pathlib import Path

import flet as ft

from character_files import read_character_json
from character_services import ensure_campaign
import gm_campaign as gm

LABELS = {"group": "Grupo", "vehicles": "Vehículos", "creatures": "Criaturas",
          "encounters": "Encuentros", "missions": "Misiones", "events": "Acontecimientos"}
STATUS = {"planned": "Pendiente", "active": "En curso", "finished": "Finalizado",
          "completed": "Completada", "failed": "Fallida"}
CREATURE = {"npc": "PNJ", "monster": "Monstruo", "living_nightmare": "Living Nightmare"}


def build_gm_tab(page, campaign_dir, campaigns_root, option):
    """No modifica fichas de jugadores ni sincroniza instalaciones."""
    selected = {"campaign": None, "category": "group", "record": None}
    body = ft.Column(spacing=12)
    message = ft.Text("Selecciona una campaña arriba y pulsa Cargar campaña.")
    heading = ft.Text("Dirección de juego", size=22, weight=ft.FontWeight.BOLD)

    def button(label, handler):
        return ft.Button(content=label, on_click=handler)

    def row(*controls):
        return ft.Row(list(controls), wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    def field(label, value="", width=230, multiline=False):
        return ft.TextField(label=label, value=str(value), width=width, multiline=multiline,
                            bgcolor="#111827", color="#E7EEF7", border_color="#1E4558")

    def dropdown(label, options, value=None, width=280):
        return ft.Dropdown(label=label, options=[option(key, name) for key, name in options],
                           value=value, width=width, bgcolor="#111827",
                           color="#E7EEF7", border_color="#1E4558")

    def config_path():
        actual = campaign_dir().name
        if actual != selected["campaign"]:
            raise ValueError("Cambiaste de campaña. Pulsa Cargar campaña antes de continuar.")
        return ensure_campaign(campaigns_root, actual)

    def report(exc):
        message.value = str(exc)
        page.update()

    def load_current(_=None):
        selected["campaign"] = campaign_dir().name
        selected["record"] = None
        refresh()

    def mutate(operation, *args, **kwargs):
        try:
            gm.update_gm_config(config_path(), operation, *args, **kwargs)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            report(exc)
            return
        refresh("Cambios guardados")

    def run(operation, *args, **kwargs):
        # Los valores de formularios se leen dentro de manejadores; se muestran errores.
        try:
            operation(*args, **kwargs)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            report(exc)

    def select(category, record=None):
        selected["category"], selected["record"] = category, record
        refresh()

    def render_group(data):
        group = data["group"]
        name = field("Nombre del grupo", group["name"])
        notes = field("Notas del grupo", group["notes"], 460, True)
        member = field("Nombre del integrante")
        saved = sorted(Path(campaign_dir()).glob("*.json"))
        saved_choice = dropdown("Ficha guardada", [(p.name, p.stem) for p in saved])

        def add_saved(_):
            if not saved_choice.value:
                report(ValueError("Selecciona una ficha guardada"))
                return
            # El nombre es una referencia humana, no un enlace que modifique la ficha.
            mutate(gm.add_member, Path(saved_choice.value).stem)

        controls = [row(name, notes, button("Guardar grupo", lambda e: mutate(gm.set_group, name.value, notes.value))),
                    row(member, button("Añadir integrante", lambda e: mutate(gm.add_member, member.value))),
                    row(saved_choice, button("Añadir desde ficha", add_saved)),
                    ft.Text("Integrantes", weight=ft.FontWeight.BOLD)]
        for item in group["members"]:
            controls.append(row(ft.Text(item["name"]),
                                button("Quitar", lambda e, ident=item["id"]: mutate(gm.remove_member, ident))))
        if not group["members"]:
            controls.append(ft.Text("No hay integrantes registrados."))
        controls.append(ft.Text("Para compartir la campaña utiliza el respaldo ZIP de campaña; no hay sincronización en vivo."))
        return controls

    def render_records(data, kind):
        records = data[kind]
        ident = selected["record"]
        current = next((r for r in records if r["id"] == ident), None)
        if current is None:
            selected["record"] = None
        controls = [row(button("Nuevo registro", lambda e: select(kind)),
                        ft.Text(f"{len(records)} registros"))]
        for record in records:
            summary = record["name"]
            if kind in gm.STATUSES:
                summary += " · " + STATUS[record["status"]]
            if kind in ("vehicles", "creatures"):
                summary += f" · CA {record['ac']} · PV {record['current_hp']}/{record['max_hp']}"
            controls.append(row(button(summary, lambda e, key=record["id"]: select(kind, key))))
        controls.append(ft.Divider())
        controls.append(ft.Text("Editar registro" if current else "Nuevo registro", weight=ft.FontWeight.BOLD))
        r = current or {}
        name = field("Nombre", r.get("name", ""))
        notes = field("Notas / descripción", r.get("notes", ""), 460, True)
        controls.append(row(name, notes))
        extra = {}
        if kind in ("vehicles", "creatures"):
            extra["ac"] = field("CA", r.get("ac", 10), 105)
            extra["hp"] = field("PV máximos", r.get("max_hp", 10), 130)
            controls.append(row(extra["ac"], extra["hp"]))
            if kind == "vehicles":
                extra["speed"] = field("Velocidad", r.get("speed", 0), 130)
                controls.append(extra["speed"])
            else:
                extra["creature_kind"] = dropdown("Tipo", list(CREATURE.items()), r.get("creature_kind", "npc"))
                controls.append(extra["creature_kind"])
        elif kind == "missions":
            extra["reward_gems"] = field("Recompensa (gem pieces)", r.get("reward_gems", 0))
            controls.append(extra["reward_gems"])
        elif kind == "events":
            extra["mission_id"] = dropdown("Misión asociada", [("none", "Sin misión")] +
                                           [(m["id"], m["name"]) for m in data["missions"]],
                                           r.get("mission_id") or "none")
            controls.append(extra["mission_id"])

        def save(_):
            def perform():
                kwargs = {k: (int(v.value) if k in ("ac", "hp", "speed", "reward_gems") else v.value)
                          for k, v in extra.items()}
                if kwargs.get("mission_id") == "none":
                    kwargs["mission_id"] = None
                if current:
                    mutate(gm.edit_entry, kind, current["id"], name.value, notes.value, **kwargs)
                else:
                    mutate(gm.create_entry, kind, name.value, notes.value, **kwargs)
            run(perform)

        controls.append(button("Guardar cambios" if current else "Crear registro", save))
        if not current:
            return controls
        ident = current["id"]
        if kind in ("vehicles", "creatures"):
            amount = field("PV a modificar", "1", 145)

            def hp(delta):
                value = int(amount.value)
                if value < 1:
                    raise ValueError("El importe debe ser positivo")
                mutate(gm.adjust_hp, kind, ident, delta * value)

            controls.append(row(ft.Text(f"PV: {current['current_hp']}/{current['max_hp']}"), amount,
                                button("Daño", lambda e: run(hp, -1)), button("Recuperar", lambda e: run(hp, 1))))
        if kind == "vehicles":
            upgrade = field("Mejora")
            controls.extend([ft.Text("Mejoras: " + (", ".join(current["upgrades"]) or "Ninguna")),
                             row(upgrade, button("Añadir mejora", lambda e: mutate(gm.vehicle_upgrade, ident, upgrade.value)))])
        if kind in gm.STATUSES:
            status = dropdown("Estado", [(s, STATUS[s]) for s in gm.STATUSES[kind]], current["status"])
            controls.append(row(status, button("Actualizar estado", lambda e: mutate(gm.set_status, kind, ident, status.value))))
        if kind == "missions":
            controls.append(ft.Text("Acontecimientos relacionados:"))
            for event in data["events"]:
                if event.get("mission_id") == ident:
                    controls.append(button(event["name"], lambda e, key=event["id"]: select("events", key)))
            event_name = field("Nuevo acontecimiento")
            controls.append(row(event_name, button("Registrar acontecimiento",
                                                   lambda e: mutate(gm.mission_event, ident, event_name.value))))
            controls.append(ft.Text("La recompensa se registra; no se entrega automáticamente a las fichas."))
        if kind == "encounters":
            controls.extend(render_encounter(data, current))
        confirm = ft.Checkbox(label="Confirmar eliminación", value=False)

        def delete(_):
            if not confirm.value:
                report(ValueError("Marca la confirmación para eliminar el registro"))
                return
            mutate(gm.delete_entry, kind, ident)

        controls.append(row(confirm, button("Eliminar registro", delete)))
        return controls

    def render_encounter(data, encounter):
        ident = encounter["id"]
        source = dropdown("Criatura o vehículo", [
            (f"{kind}:{r['id']}", f"{r['name']} ({LABELS[kind]})")
            for kind in ("creatures", "vehicles") for r in data[kind]])
        initiative = field("Iniciativa", "0", 110)

        def add(_):
            def perform():
                if not source.value:
                    raise ValueError("Selecciona una criatura o vehículo")
                kind, key = source.value.split(":", 1)
                mutate(gm.add_participant, ident, key, int(initiative.value), source_kind=kind)
            run(perform)

        controls = [row(ft.Text(f"Ronda {encounter['round']}"),
                        button("Avanzar ronda", lambda e: mutate(gm.advance_encounter, ident))),
                    row(source, initiative, button("Añadir participante", add)),
                    ft.Text("Participantes por iniciativa (PV independientes)")]

        def change(pid, amount, sign):
            number = int(amount.value)
            if number < 1:
                raise ValueError("El importe debe ser positivo")
            mutate(gm.change_participant_hp, ident, pid, sign * number)

        for index, p in enumerate(encounter["participants"], 1):
            amount = field("PV", "1", 85)
            pid = p["id"]
            controls.append(row(ft.Text(f"{index}. {p['name']} · Ini. {p['initiative']} · PV {p['hp']}/{p['max_hp']}"),
                                amount,
                                button("Daño", lambda e, k=pid, a=amount: run(change, k, a, -1)),
                                button("Curar", lambda e, k=pid, a=amount: run(change, k, a, 1)),
                                button("Quitar", lambda e, k=pid: mutate(gm.remove_participant, ident, k))))
        return controls

    def refresh(prefix=""):
        try:
            data = gm.gm_from_config(read_character_json(config_path()))
            category = selected["category"]
            body.controls = render_group(data) if category == "group" else render_records(data, category)
            message.value = f"{prefix + ' · ' if prefix else ''}Campaña: {selected['campaign']} · {LABELS[category]}"
        except (ValueError, OSError, TypeError, KeyError) as exc:
            body.controls = []
            message.value = str(exc)
        page.update()

    return ft.Column(
        expand=True, scroll=ft.ScrollMode.AUTO, spacing=12,
        controls=[heading, button("Cargar campaña actual", load_current), message,
                  row(*(button(label, lambda e, key=key: select(key)) for key, label in LABELS.items())),
                  body],
    )
