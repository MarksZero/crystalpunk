"""Generación de atributos para Crystalpunk. Independiente de Flet y de AWS."""
from __future__ import annotations

import random

STANDARD_ARRAY = (15, 14, 13, 12, 10, 8)
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")


def roll_one_score(rng=None):
    """4d6, descarta el dado menor; devuelve dados y suma de los tres mayores."""
    rng = rng if rng is not None else random.SystemRandom()
    dice = [rng.randint(1, 6) for _ in range(4)]
    return {"dice": dice, "total": sum(dice) - min(dice)}


def roll_six_scores(rng=None):
    """Genera seis tiradas, guardando los cuatro dados para auditoría."""
    return [roll_one_score(rng) for _ in ABILITIES]


def is_valid_rolls(rolls):
    if not isinstance(rolls, list) or len(rolls) != len(ABILITIES):
        return False
    return all(
        isinstance(x, dict)
        and isinstance(x.get('dice'), list)
        and len(x['dice']) == 4
        and all(type(d) is int and 1 <= d <= 6 for d in x['dice'])
        and type(x.get('total')) is int
        and x['total'] == sum(x['dice']) - min(x['dice'])
        for x in rolls
    )


def assigned_base_scores(pool, assignment):
    """Permutación única de los seis valores sin importar que haya duplicados."""
    if len(pool) != len(ABILITIES) or set(assignment) != set(ABILITIES):
        raise ValueError('Se requieren seis atributos y seis valores.')
    indices = list(assignment.values())
    if any(type(i) is not int for i in indices) or sorted(indices) != list(range(6)):
        raise ValueError('Los seis valores se deben asignar exactamente una vez.')
    if any(type(v) is not int or v < 3 or v > 20 for v in pool):
        raise ValueError('Valores base de atributos fuera de rango.')
    return {k: pool[assignment[k]] for k in ABILITIES}


def final_scores(base, fixed_race=None, applied_race=False, manual_asi=None):
    """Conserva los incrementos ya registrados al reemplazar puntuaciones base."""
    result = dict(base)
    fixed_race = fixed_race or {}
    if applied_race:
        for key in ABILITIES:
            result[key] += int(fixed_race.get(key, 0))
    for choice in manual_asi or []:
        if isinstance(choice, dict) and choice.get('ability') in result:
            result[choice['ability']] += int(choice.get('amount', 0))
    return result
