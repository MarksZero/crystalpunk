# Requerimientos funcionales — Crystalpunk (con estado y recomendaciones)

**Objetivo:** desarrollar una aplicación local para crear, administrar, progresar y utilizar hojas de personaje de Crystalpunk, incorporando sus reglas específicas y las mecánicas pertinentes de D&D 5e.

**Alcance:** los RF-01 a RF-57 describen el gestor de personajes y asistente de juego. Los RF-58 a RF-62 corresponden a una ampliación opcional para el director de juego. Los **RF-63 a RF-72** son propuestas nuevas (sección 11).

## Cómo leer este documento

Se contrastó cada requerimiento con el repositorio `MarksZero/crystalpunk` en su versión **v44.3 (candidata)**.

- ✅ **Cubierto:** existe en el código y los datos.
- 🟡 **Parcial:** existe una parte o solo como texto, campo manual o solo para algunas clases.
- ❌ **Falta:** no se encontró en el código ni en los datos.

**Método y límites:** el estado sale de leer el código y buscar términos en `app.py` y `data/*.json`. **No se ejecutó la aplicación ni las pruebas** (la ejecución de pruebas fue bloqueada por un control automático de seguridad), así que los estados deben confirmarse con una prueba manual. Las marcas "por verificar" indican que no pude confirmar el detalle.

## Resumen de cobertura

| Estado | Cantidad |
|---|---|
| ✅ Cubierto (RF-01 a RF-57) | 27 |
| 🟡 Parcial (RF-01 a RF-57) | 25 |
| ❌ Falta (RF-01 a RF-57) | 5 |
| ❌ Ampliación del director de juego (RF-58 a RF-62) | 5 |

---

## 1. Gestión de personajes y campañas

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-01 | Crear, editar, guardar y cargar personajes. | 🟡 | Guardado y carga en JSON local. Posible bug por lectura: `slugify_filename("ark.json")` produce `ark_json.json`, que no coincide con el archivo real. | Confirmar y corregir. Añadir prueba de ciclo guardar → cargar → guardar sin duplicar archivos. |
| RF-02 | Organizar personajes por campaña y consultar las fichas guardadas. | ✅ | Carpetas `characters/<campaña>/` y selector de fichas. | Mostrar nivel, clase y fecha de modificación en la lista. |
| RF-03 | Duplicar y eliminar personajes con confirmación. | ❌ | No hay funciones de duplicar ni eliminar. | Añadir ambos con diálogo de confirmación. Para eliminar, mover a `_papelera/` antes de borrar de forma definitiva. |
| RF-04 | Registrar nombre, alias, historia, apariencia, origen y afiliaciones. | 🟡 | Nombre y alias confirmados. Historia, apariencia y afiliaciones: por verificar. | Estructurar en la pestaña Identidad o Notas con campos separados. |
| RF-05 | Configurar por campaña las reglas recomendadas y opcionales. | 🟡 | Las reglas se muestran en la pestaña Reglas. No se halló configuración persistente por campaña. | Crear `campaigns/<campaña>/config.json` con interruptores (Edge Die, resurrección, alma cercenada, *Blaze of Glory*, descansos). |

## 2. Creación de personajes

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-06 | Elegir raza y subraza, aplicando sus características. | ✅ | v44.3 aplica y reemplaza los bonos fijos sin duplicarlos. 21 razas. | Estructurar las elecciones raciales (idiomas, habilidades, rasgos elegibles) que hoy son texto. |
| RF-07 | Seleccionar clase y subclase, incluyendo las opciones de Crystalpunk. | ✅ | 14 clases con subclases en `classes.json`. | Ver RF-19: las 12 clases base no tienen rasgos por nivel en los datos. |
| RF-08 | Elegir trasfondo y aplicar beneficios, competencias y equipo. | ✅ | 23 trasfondos. *Spellworker* queda sin lista estructurada. | Convertir las elecciones en lenguaje natural a datos estructurados. |
| RF-09 | Asignar atributos por arreglo estándar, 4d6 o manual. | ✅ | v44.1; guarda los cuatro dados para auditoría. | Sin cambios. |
| RF-10 | Distinguir atributos base, bonos raciales y aumentos por nivel. | 🟡 | Se guardan valores finales, un registro de ASI manuales y el bono racial aplicado. No hay desglose persistente base / raza / nivel. | Guardar `abilities_base`, `abilities_race`, `abilities_level` y calcular el final. Elimina de raíz el problema de las fichas con doble suma. |
| RF-11 | Calcular modificadores y bonificación de competencia. | ✅ | `ability_modifier` y `proficiency_bonus`. | Sin cambios. |
| RF-12 | Asignar habilidades, salvaciones, idiomas y herramientas con opciones y cupos. | 🟡 | Asistente guiado solo para trasfondos, Evolutionist y Soulshaper. Las otras 12 clases son manuales. | Completar los cupos y listas de las 12 clases base y de las razas en los datos. |
| RF-13 | Modificar elecciones sin duplicar competencias ni bonos. | 🟡 | Resuelto para bonos raciales. Al cambiar clase o trasfondo no se retiran habilidades anteriores (limitación documentada). | Registrar el origen de cada competencia y retirarla al cambiar la fuente. |
| RF-14 | Gestionar aumentos de característica y dotes al subir de nivel. | 🟡 | Hay elección manual de ASI. No se halló un concepto de dotes (*feats*) en el código. | Añadir catálogo de dotes y la elección "ASI o dote" en los niveles correspondientes. Validar contra las fuentes (ver nota final). |
| RF-15 | Aplicar equipamiento inicial, armas, armaduras y objetos especiales. | ✅ | `apply_starting_equipment`, armadura sugerida, paquetes y objetos mágicos iniciales. | Sin cambios. |
| RF-16 | Mostrar las elecciones pendientes y resolverlas directamente. | ✅ | "Pendientes accionables" en el Builder. | Sin cambios. |

## 3. Progresión de personajes

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-17 | Subir de nivel y actualizar estadísticas dependientes. | 🟡 | El nivel es un desplegable. Cambiarlo recalcula recursos y espacios, pero no hay un flujo guiado de subida de nivel. | Asistente "Subir de nivel" que muestre rasgos nuevos, PV, ASI o dote, subclase y hechizos, y confirme todo en una sola operación. |
| RF-18 | Calcular PV, dados de golpe y progresión por clase. | 🟡 | Existen funciones auxiliares (`hit_die_value`, `average_hp_after_first`). Los PV máximos son un campo manual y no hay gasto ni recuperación de dados de golpe. | Calcular PV máximos (promedio o tirada, más Con) y llevar dados de golpe gastados y disponibles. |
| RF-19 | Incorporar rasgos y capacidades obtenidas en cada nivel. | 🟡 | Solo Evolutionist y Soulshaper tienen rasgos por nivel en los datos. | Cargar los rasgos de las 12 clases base. Es la brecha de datos más grande. |
| RF-20 | Gestionar mejoras y decisiones de subclase. | 🟡 | Subclases y detalles en `classes.json`. | Pedir la subclase al nivel correspondiente dentro del asistente de subida de nivel. |
| RF-21 | Actualizar recursos, usos y espacios de conjuro al subir de nivel. | ✅ | Tablas de espacios (completo, medio, brujo) y sincronización de recursos de clase. | Añadir pruebas por clase y nivel. |
| RF-22 | Conservar elecciones al modificar el nivel o reconstruir. | 🟡 | Parcial; depende de los registros de elecciones. | Prueba de regresión: subir y bajar de nivel y reconstruir sin perder elecciones. |

## 4. Combate y recursos durante partidas

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-23 | Calcular CA, iniciativa, velocidad, ataque y daño. | 🟡 | CA y velocidad calculadas; iniciativa como bono. Bonos de ataque y daño por arma: por verificar. | Calcular ataque y daño por arma (atributo, competencia, propiedades) y mostrarlos en la lista de armas. |
| RF-24 | Administrar PV, temporales, dados de golpe y salvaciones contra muerte. | 🟡 | PV actuales, máximos y temporales como campos. Sin salvaciones contra muerte ni dados de golpe. | Añadir contador de salvaciones contra muerte y gasto de dados de golpe. |
| RF-25 | Gestionar condiciones y efectos temporales. | ❌ | No existe. | Lista de condiciones con duración, efecto resumido y aviso en la hoja. |
| RF-26 | Aplicar propiedades de armas: arcanic, defender, pierce, burst, erupt, cleave. | 🟡 | Las propiedades están en los datos (43 armas) y se muestran como texto. No tienen efecto mecánico. | Implementar el efecto de cada propiedad (CD, daño, alcance) tras validarlo contra el reglamento. |
| RF-27 | Registrar usos de recursos de combate, gastarlos y recuperarlos. | ✅ | Recursos de clase con ajuste y reinicio. | Sin cambios. |
| RF-28 | Ejecutar descansos cortos y largos según reglas configuradas. | 🟡 | Las reglas se muestran como texto. Hay reinicios sueltos (recursos, espacios, alma). No hay una acción única de descanso ni el límite de dos beneficios. | Botones "Descanso corto/largo" que apliquen todo y respeten el máximo de beneficios. |
| RF-29 | Sistema de tiradas de dados. | ❌ | Solo el cálculo del *Edge Die*. | Lanzador de dados (ataque, pruebas, salvaciones, daño) con historial y ventaja o desventaja. |

## 5. Inventario, economía y objetos mágicos

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-30 | Añadir, modificar, equipar y retirar objetos, armas y armaduras. | 🟡 | Alta y baja confirmadas; equipar solo para armadura y escudo. | Marcar "equipado" para armas y objetos. |
| RF-31 | Gestionar cantidades, propiedades, requisitos y equipo inicial. | ✅ | Cantidades, requisitos de arma y competencia. | Sin cambios. |
| RF-32 | Armaduras especiales y mejoras de CA desde nivel 5. | ✅ | `base_ac_5_plus` en los datos y `calculate_armor_class`. | Añadir pruebas del cambio en nivel 5. |
| RF-33 | Paquetes de equipo y sus límites. | ✅ | `gear_pack_limit` y 40 objetos. | Sin cambios. |
| RF-34 | Dinero en gem pieces, gastos y adquisiciones. | ❌ | Solo existe el objeto "Gem Case" con una tirada manual. | Monedero con saldo, libro de movimientos y compras desde el catálogo. |
| RF-35 | Espacios mágicos según nivel, rareza y requisitos. | ✅ | `available_magic_item_slots` y `magic_item_required_slots`. | Sin cambios. |
| RF-36 | Despertar, sintonización, cargas, bloqueo y recuperación de espacios. | 🟡 | Sintonización presente. Cargas, bloqueo y recuperación: por verificar. | Revisar contra la regla y completar los estados faltantes. |

## 6. Hechicería

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-37 | Consultar hechizos y descripciones desde un catálogo. | 🟡 | `spells.json` tiene solo 24 hechizos, coincidente con los 24 nuevos de Crystalpunk. El catálogo base de D&D 5e no está. | Decidir el origen del catálogo base (SRD o carga manual por el usuario) y añadirlo. Sin él, las clases lanzadoras quedan incompletas. |
| RF-38 | Filtrar por clase, nivel y listas autorizadas. | ✅ | Filtros por clase y nivel. | Depende de RF-37. |
| RF-39 | Gestionar trucos, conocidos, preparados y disponibles. | 🟡 | Alternar "preparado" y contadores. | Calcular el máximo de preparados por clase y nivel. |
| RF-40 | CD de salvación, ataque mágico y atributo asociado. | ✅ | Calculado en las clases con datos. | Verificar el resto de clases lanzadoras. |
| RF-41 | Consumir y recuperar espacios y usos especiales. | ✅ | `adjust_spell_slot` y `reset_spell_slots`. | Sin cambios. |
| RF-42 | Incorporar los 24 hechizos nuevos y las modificaciones a existentes. | 🟡 | Los 24 están. Las 3 alteraciones de hechizos existentes: por verificar su aplicación. | Aplicar las alteraciones sobre el catálogo base (ver RF-37). |

## 7. Clases especiales de Crystalpunk

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-43 | Aumentaciones y mejoras de Evolutionist con requisitos y nivel. | ✅ | 54 mejoras y su elegibilidad. | Sin cambios. |
| RF-44 | Activación de mejoras, Ignition y recursos de Evolutionist. | ✅ | Ignición, Undying y activación de mejoras. | Sin cambios. |
| RF-45 | Aspectos, disciplinas, Soul Surge, fragmentos y manifestaciones de Soulshaper. | ✅ | Módulo completo. | Sin cambios. |
| RF-46 | Progresión y recuperación automática de recursos de ambas clases. | ✅ | `sync_soulshaper_class_resources` y recursos de clase. | Sin cambios. |

## 8. Reglas propias de Crystalpunk y validación

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-47 | Navigation y Streetwise sustituyendo las habilidades indicadas. | ✅ | Presentes en el código y las reglas. Verificar la sustitución. | Prueba que confirme las habilidades sustituidas. |
| RF-48 | Reglas de descanso recomendadas. | 🟡 | Solo informativas. | Ver RF-28. |
| RF-49 | Resurrección, alma cercenada y *Blaze of Glory* opcionales. | 🟡 | CD de alma cercenada con penalización. Resurrección y *Blaze of Glory* no se hallaron como funciones. | Interruptores por campaña (RF-05) y asistentes para cada regla. |
| RF-50 | *Edge Die* cuando la campaña lo habilite. | ✅ | Calculadora con ventaja propia y del rival. | Conectar al lanzador de dados (RF-29) y a la configuración de campaña. |
| RF-51 | Validar requisitos, elecciones, límites e inconsistencias. | ✅ | Pestaña Validación con informe. | Añadir reglas de validación al ir sumando RF nuevos. |
| RF-52 | Mostrar errores, advertencias y pasos concretos. | ✅ | Niveles, categorías y correcciones automáticas seguras. | Sin cambios. |

## 9. Ficha, exportación y uso local

| ID | Requerimiento funcional | Estado | Evidencia / comentario | Recomendación |
|---|---|---|---|---|
| RF-53 | Ficha completa, legible y editable. | ✅ | 12 pestañas. | Reducir la dispersión entre pestañas Flujo, Builder y Validación. |
| RF-54 | Vista rápida de combate y recursos para la partida. | ❌ | No hay pestaña dedicada. | Pestaña "Mesa" de una pantalla: PV, CA, ataques, recursos, espacios y condiciones. |
| RF-55 | Exportar a HTML y a formatos de documento. | ✅ | HTML, Markdown, TXT y PDF. El PDF depende de Playwright y Chromium y no está validado. | Validar el PDF o dejar "imprimir el HTML" como vía oficial. |
| RF-56 | Notas, objetivos, contactos y acontecimientos. | 🟡 | Pestaña Notas. Sin estructura por tipo. | Secciones o listas separadas con fecha. |
| RF-57 | Datos locales con respaldo y recuperación. | 🟡 | Guardado local. El respaldo es manual y no hay función de restaurar. | Exportar e importar un ZIP de campaña (ver RF-66). |

## 10. Ampliación opcional: herramientas para el director de juego

| ID | Requerimiento funcional | Estado | Comentario |
|---|---|---|---|
| RF-58 | Administrar grupos y campañas compartidas. | ❌ | No iniciado. Hoy la campaña es solo una carpeta. |
| RF-59 | Vehículos y su combate. | ❌ | No iniciado. |
| RF-60 | Fichas de PNJ, criaturas y monstruos. | ❌ | No iniciado. |
| RF-61 | Encuentros y *Living Nightmares*. | ❌ | No iniciado. |
| RF-62 | Misiones, recompensas y acontecimientos. | ❌ | No iniciado. |

**Recomendación:** no iniciar RF-58 a RF-62 hasta cerrar la fase 2 de la hoja de ruta. Requieren un modelo de datos de campaña que hoy no existe. Conviene diseñarlo (RF-65) antes de construir encima.

---

## 11. Requerimientos nuevos propuestos

Ninguno de estos está en el documento original. Los marqué como propuesta para que decidas cuáles incorporar.

| ID | Requerimiento propuesto | Prioridad | Motivo |
|---|---|---|---|
| RF-63 | **Versión de esquema y migración** de fichas: cada JSON declara su versión y la app migra las antiguas al abrirlas. | Alta | Hoy el esquema se llama `save_load_v3_mysql_optional` y las migraciones dependen de campos opcionales. Cada versión nueva arriesga fichas viejas. |
| RF-64 | **Desglose de atributos** persistente (base, raza, nivel, objetos) con el valor final calculado. | Alta | Elimina la doble suma de bonos y cumple RF-10 y RF-13 de forma estructural. |
| RF-65 | **Modelo de datos de campaña** (jugadores, grupo, configuración, reglas activas) separado de la ficha. | Alta | Requisito previo de RF-05 y de RF-58 a RF-62. |
| RF-66 | **Respaldo y restauración** con ZIP de campaña y respaldos automáticos rotativos antes de sobrescribir. | Alta | Cubre RF-57 y protege el trabajo cuando la app guarda sobre archivos existentes. |
| RF-67 | **Importar y exportar la ficha en JSON** y abrir fichas de otra instalación. | Media | Compartir personajes con el director de juego y entre equipos. |
| RF-68 | **Deshacer y registro de cambios** en la ficha (qué cambió y cuándo). | Media | Facilita corregir errores de subida de nivel o de cambio de raza. |
| RF-69 | **Idioma unificado:** hoy se mezclan nombres en inglés (reglamento) y en español (habilidades, interfaz). Definir una tabla de términos y una opción de idioma. | Media | Evita desajustes al comparar con el libro y al aplicar reglas por nombre. |
| RF-70 | **Validación de datos contra el reglamento:** pruebas que comprueben los JSON (referencias cruzadas, campos obligatorios, duplicados). | Media | El propio documento exige validar las reglas contra sus fuentes. Los datos son hoy el activo principal. |
| RF-71 | **Modo consulta** (solo lectura) de la ficha para compartir en la mesa sin riesgo de editarla. | Baja | Útil con el HTML exportado y la vista de mesa. |
| RF-72 | **Pruebas de interfaz** (al menos de humo) para Flet y una lista de verificación manual por versión. | Media | Las versiones se quedan "candidatas" porque la interfaz no se prueba automáticamente. |

---

## 12. Hoja de ruta sugerida

**Fase 0 — Higiene (antes de añadir funciones)**
1. Confirmar y corregir el nombre de archivo al guardar y cargar (RF-01).
2. Añadir `.gitignore`; sacar del repositorio `.idea/`, los `app.py.respaldo_*` y las exportaciones generadas.
3. Eliminar el código residual de MySQL/RDS o aislarlo.
4. Cerrar la v44.0 estable con la prueba manual de guardar, reiniciar y cargar.

**Fase 1 — Cimientos de datos (RF-63, RF-64, RF-66, RF-03)**
Esquema versionado, desglose de atributos, respaldo y restauración, duplicar y eliminar. Todo lo posterior se apoya en esto.

**Fase 2 — Bucle de juego** (el mayor valor para los jugadores)
RF-29 (dados), RF-24 (salvaciones contra muerte y dados de golpe), RF-25 (condiciones), RF-28 (descansos), RF-54 (vista "Mesa"), RF-34 (dinero).

**Fase 3 — Progresión y datos de clase**
RF-19 (rasgos de las 12 clases base), RF-17 y RF-18 (subida de nivel y PV), RF-14 (dotes), RF-37 (catálogo de hechizos base), RF-12 (cupos de las clases base).

**Fase 4 — Reglas especiales**
RF-26 (propiedades de arma), RF-05 y RF-49 (reglas por campaña, resurrección y *Blaze of Glory*), RF-36 (objetos mágicos completos).

**Fase 5 — Ampliación del director de juego**
RF-58 a RF-62, sobre el modelo de campaña de RF-65.

## 13. Notas y riesgos

- **Estructura del código:** `app.py` supera las 10.000 líneas y casi todo está dentro de una sola función. Cada requerimiento nuevo empeora esto. Conviene extraer lógica pura a módulos (como ya se hizo con atributos y habilidades) antes de la fase 2, o se volverá difícil de mantener.
- **Datos de reglas protegidos:** los JSON de `data/` transcriben contenido de la *Crystalpunk Campaign Guide* y de D&D 5e. Si el repositorio es público, conviene revisar la licencia y los permisos de esas fuentes y, si hace falta, dejar el repositorio privado o separar los datos.
- **Dependencias del PDF:** Playwright y Chromium no están en `requirements.txt`. Declararlo como dependencia opcional o retirar la función.
- **Validación contra fuentes:** como indica el documento original, las reglas derivadas de D&D 5e y las opcionales deben validarse contra sus fuentes antes de convertirlas en restricciones automáticas. Aplica en especial a RF-14, RF-26, RF-28 y RF-49.