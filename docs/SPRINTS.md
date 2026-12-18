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

## Sprint 6 — Director de juego

Implementación local, disponible en la pestaña **Director**:

| RF | Implementación | Límite |
|---|---|---|
| RF-58 | Grupo, notas, integrantes y selección por nombre de ficha local; respaldo ZIP compartible. | Sin cuentas, permisos ni sincronización multiusuario. |
| RF-59 | Vehículos configurables, CA, PV, velocidad, mejoras, daño y reparación; participación en encuentros. | Sin reglas de ataque/maniobra específicas automatizadas. |
| RF-60 | Registro y edición de PNJ, criaturas y monstruos; CA, PV y notas. | No incluye bestiario ni fichas completas predefinidas. |
| RF-61 | Encuentros, iniciativa ordenada, rondas y PV independientes; categoría Living Nightmare. | Mecánicas especiales y turnos de personajes se administran manualmente. |
| RF-62 | Misiones, estados, recompensa registrada y acontecimientos vinculados. | No acredita gem pieces a las fichas automáticamente. |

Los datos se guardan en `campaigns/<campaña>/config.json`, sección `gm`, con cinco
copias rotativas. El respaldo de campaña los incluye y la restauración a una campaña
nueva valida su esquema. Se conservan los jugadores, reglas y otras configuraciones.
Las fichas individuales permanecen intactas.

### Verificación manual en PyCharm

1. Abrir una campaña y entrar en Director → Cargar campaña actual.
2. Crear un grupo y añadir integrantes. Crear un vehículo, agregar una mejora.
3. Crear una criatura Living Nightmare y un encuentro. Añadir dos copias de
   la criatura y el vehículo con iniciativas distintas. Aplicar daño a una copia;
   verificar que las demás mantienen sus PV.
4. Crear una misión con recompensa, registrar un acontecimiento y cambiar su estado.
   Intentar eliminar la misión: debe impedirse mientras haya un evento vinculado.
5. Cambiar de campaña en la cabecera: el panel debe exigir cargar la nueva antes
   de guardar. Comprobar que sus registros son independientes.
6. Exportar ZIP y restaurarlo con un nombre distinto. Volver a cargar y comprobar
   grupo, encuentros, vehículos, misiones, acontecimientos y reglas.
7. Reiniciar la aplicación. Confirmar persistencia y que la ficha de personaje
   original no ha registrado modificaciones del director.

No se declara cobertura completa de RF-58 a RF-62 debido a los límites indicados.
