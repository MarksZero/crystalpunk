# Plan de sprints — Crystalpunk

Documento oficial de alcance: [RF-01 a RF-72](Requerimientos_Funcionales_Crystalpunk_con_estado_y_recomendaciones.md). RF-58 a RF-62 son ampliación opcional.

| Sprint | Alcance |
|---|---|
| 0 — Estabilización | RF-01; higiene Git; pruebas RF-72 |
| 1 — Persistencia | RF-03, RF-10, RF-13, RF-57, RF-63 a RF-67 |
| 2 — Juego en mesa | RF-23 a RF-29, RF-34, RF-54 |
| 3 — Progresión | RF-12, RF-14, RF-17 a RF-22, RF-37 a RF-42 |
| 4 — Reglas específicas | RF-26, RF-32, RF-35, RF-36, RF-43 a RF-50 |
| 5 — Calidad | RF-51 a RF-57, RF-68 a RF-72 |
| 6 — Director de juego | RF-58 a RF-62, después de RF-65 |

## Política de versiones

- master: versión funcional aprobada.
- sprint/NN-tema: rama por sprint con PR, commits y tests.
- Etiquetas de versión después de validar arranque en Windows, guardado y exportación.
- No subir personajes, exportaciones, respaldos ni secretos.
- Validar licencias de textos e imágenes antes de ampliar datos públicos.

## Sprint 0: validación manual requerida

1. Crear Ark y guardar characters/default/ark.json.
2. Reiniciar, cargar ark.json y guardar de nuevo: no debe aparecer ark_json.json.
3. Guardar repetidas veces, comprobar hasta cinco archivos en _backups.
4. Verificar que la exportación HTML mantiene su apariencia.
