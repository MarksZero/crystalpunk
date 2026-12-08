"""Reglas conservadoras del asistente de habilidades de Crystalpunk.

Solo valida elecciones explícitas en los catálogos locales. Las doce clases base
sin skills_choose permanecen manuales: el catálogo no documenta sus cupos.
"""
from __future__ import annotations


def choice_groups(background, character_class, translate, known_skills):
    """Devuelve grupos respaldados por el JSON; no infiere opciones de D&D 5e."""
    known = set(known_skills)
    groups = []

    def add(scope, entity, index, choice):
        if not isinstance(choice, dict):
            return
        owner = str(entity.get('name') or '')
        if not owner:
            return
        raw = choice.get('options') or []
        options = []
        unrecognized = []
        for option in raw:
            translated = translate(option)
            if translated in known and translated not in options:
                options.append(translated)
            elif translated not in known:
                unrecognized.append(str(option))
        groups.append({
            'id': f'{scope}:{owner}:{index}',
            'scope': scope,
            'owner': owner,
            'title': ('Trasfondo' if scope == 'background' else 'Clase') + f' · {owner}',
            'count': max(0, int(choice.get('count') or 0)),
            'options': options,
            'unrecognized': unrecognized,
        })

    if background:
        for i, ch in enumerate(background.get('skill_choices') or []):
            add('background', background, i, ch)
    if character_class and character_class.get('skills_choose'):
        add('class', character_class, 0, character_class['skills_choose'])
    return groups


def fixed_background_skills(background, translate, known_skills):
    known = set(known_skills)
    return list(dict.fromkeys(
        translated for raw in (background or {}).get('skill_proficiencies', [])
        if (translated := translate(raw)) in known
    ))


def group_selections(ledger, group):
    if not isinstance(ledger, dict):
        return []
    value = ledger.get(group['id'], [])
    if not isinstance(value, list):
        return []
    return [x for x in dict.fromkeys(value) if x in group['options']]


def remaining_choices(ledger, group, active_skills=None):
    """Con trazabilidad, cuenta solo el grupo. Sin ella, respeta ficha v42/v44.1."""
    if isinstance(ledger, dict) and group['id'] in ledger:
        count = len(group_selections(ledger, group))
    else:
        count = len(set(group['options']) & set(active_skills or []))
    return max(0, group['count'] - count)


def toggle_choice(ledger, group, skill, fixed_skills=()):
    """Registra o desregistra una elección, sin mutar controles ni la entrada.

    Devuelve (nuevo_ledger, acción). Errores no modifican el estado.
    No considera las selecciones de otro grupo como intercambiables.
    """
    current = dict(ledger or {})
    chosen = group_selections(current, group)
    if skill not in group['options']:
        return current, 'invalid'
    if skill in chosen:
        chosen.remove(skill)
        current[group['id']] = chosen
        return current, 'removed'
    if skill in set(fixed_skills):
        return current, 'fixed'
    if len(chosen) >= group['count']:
        return current, 'full'
    # En orígenes activos distintos, la misma pericia no cuenta dos veces.
    if any(skill in assigned for key, assigned in current.items()
           if key != group['id'] and isinstance(assigned, list)):
        return current, 'duplicate'
    chosen.append(skill)
    current[group['id']] = chosen
    return current, 'added'


def is_selected_elsewhere(ledger, group_id, skill):
    return any(skill in items for key, items in (ledger or {}).items()
               if key != group_id and isinstance(items, list))
