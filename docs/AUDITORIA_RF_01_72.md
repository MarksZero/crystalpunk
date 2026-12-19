# Auditoría funcional de Crystalpunk tras el Sprint 6

**Decisión recomendada** · Mantener la versión candidata. Corregir primero el respaldo ZIP y comprobar una restauración completa antes de integrar en master.

Revisión del [código a580ae5](https://github.com/MarksZero/crystalpunk/tree/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4) en desarrollo-sprints, contrastado con el [documento de requisitos](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/docs/Requerimientos_Funcionales_Crystalpunk_con_estado_y_recomendaciones.md). Se usó el mismo criterio para los 57 requisitos de la ficha, los 5 opcionales del director y las 10 propuestas. No se cotejó cada regla con el libro ni se certificó la interfaz.

| Evidencia principal | RF | Criterio |
|---|---:|---|
| Prueba | 14 | Hay pruebas directas de la lógica principal y no se detectó una carencia central en ese alcance. La interfaz queda sin certificar. |
| Código | 14 | Se identificó el flujo principal por inspección. Falta probar su recorrido completo. |
| Parcial | 44 | Hay una brecha concreta o un componente del requisito sin acreditar, aunque existan pruebas de otras partes. |

La clasificación es conservadora. Un RF parcial puede incluir varios comportamientos verificados. Las cifras no representan un porcentaje de avance ni 44 errores independientes.

## Hallazgos prioritarios y aceptación

1. **Respaldo que no se puede restaurar (RF-66).** En una carpeta temporal se crearon 101 fichas válidas con los seis atributos en 10, una configuración y el manifiesto. [create_campaign_zip](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/character_services.py) generó un archivo de 18 085 bytes en esta ejecución. restore_campaign_zip rechazó las 103 entradas con «ZIP demasiado grande» por el límite de 102. El exportador tampoco comprueba los mismos límites de tamaño descomprimido que el importador. Probar 100 y 101 fichas y los límites de tamaño. Cada ZIP declarado exitoso debe restaurarse con todas las fichas, reglas y datos del director. Si excede el límite, avisar al exportar sin dejar un respaldo engañoso.
2. **Opciones sin efecto en Mesa (RF-05, 28, 48 y 50).** Se ejecutó [tabletop_rest_action](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/app.py#L10110-L10119) de forma aislada con controles simulados y la confirmación desmarcada. Tanto con la opción activa como inactiva exigió cinco días. El motor tampoco recibe la configuración. [Edge Die](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/app.py#L9533-L9535) se calcula sin comprobar el interruptor. Probar dos campañas con valores opuestos después de guardarlas, cambiar de campaña y reiniciar. Verificar la conducta de cada opción sin arrastrar la anterior.
3. **Tres alteraciones invisibles (RF-42).** El [panel](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/app.py#L8489-L8493) consulta `altered_spells`. El [catálogo](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/data/spell_rules.json) contiene `spell_alterations`. Comprobar que Continual Flame, Goodberry y Magic Mouth se muestran una vez con su resumen, además de los 24 conjuros nuevos. Validar por separado su aplicación mecánica.
4. **Arranque y PDF sin verificar (RF-53, 55 y 72).** El [generador](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/app.py#L4790-L4814) importa Playwright y utiliza Chromium. El [archivo de dependencias](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/requirements.txt) no declara Playwright. En un entorno limpio, iniciar Flet, crear una ficha, guardarla, volver a abrirla y exportar HTML y PDF. Abrir el PDF descargado y comparar sus datos con los de la ficha. Probar también la pestaña Director según [la lista del sprint](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/docs/SPRINTS.md).
5. **Progresión y contenidos (RF-12, 19, 21, 22 y 46).** El validador señala 12 clases sin progresión estructurada y un catálogo restringido a 24 conjuros nuevos. Antes de ampliar datos, comprobar con casos de referencia los cambios de nivel, gasto y recuperación de recursos. Registrar las decisiones que deban conservarse al reconstruir una ficha.

## Verificación y límites

- [GitHub Actions, ejecución 50216900272](https://github.com/MarksZero/crystalpunk/actions/runs/50216900272) registró 95 pruebas aprobadas en Ubuntu y 95 en Windows con Python 3.13. Es la misma suite en ambos sistemas.
- La repetición local con Python 3.12 dio 94 de 95. La copia de revisión solo contenía código y catálogos. Faltaban los cinco PNG del repositorio que exige test_backgrounds_exist. El árbol remoto contiene los cinco y ambos trabajos remotos pasaron.
- [test_local_release.py](https://github.com/MarksZero/crystalpunk/blob/a580ae5c587d955bf7e60bc6ac589b3bea42b1c4/tests/test_local_release.py) sustituye Flet al importar la aplicación. La descarga local de Flet 0.85.3 agotó el tiempo de espera. No se probó la ventana real, el arranque en PyCharm ni la descarga del PDF.
- El validador encontró 21 razas, 14 clases, 23 trasfondos, 24 hechizos, 43 armas, 7 armaduras y 40 objetos de equipo. Emitió 13 avisos. Las cifras describen el catálogo del proyecto.

## Matriz de evidencia

Las funciones sin archivo indicado se localizan en app.py o en el módulo de dominio nombrado en la fila. Los nombres de las pruebas corresponden a la carpeta tests.


### Personajes y campañas

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-01 | Crear, editar, guardar y cargar personajes. | Prueba | character_files.py y app.py, guardar y cargar | Escritura atómica y nombres normalizados con pruebas. Falta recorrer el ciclo completo en pantalla. |
| RF-02 | Organizar personajes por campaña y consultar las fichas guardadas. | Código | campaign_dir y list_character_files | La campaña delimita el directorio y el selector. |
| RF-03 | Duplicar y eliminar personajes con confirmación. | Parcial | duplicate_selected_character y trash_selected_character | Solo eliminar exige confirmación escrita. La copia se crea inmediatamente. |
| RF-04 | Registrar nombre, alias, historia, apariencia, origen y afiliaciones. | Parcial | name_tf, handle_tf y notes_tf | Historia y contactos comparten notas. No se identificaron campos separados para apariencia, origen y afiliaciones. |
| RF-05 | Configurar por campaña las reglas recomendadas y opcionales. | Parcial | load_campaign_rule_controls y save_campaign_rule_controls | Persisten cinco opciones. Sus valores no gobiernan todas las acciones de juego. |

### Creación

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-06 | Elegir raza y subraza, aplicando sus características. | Parcial | ability_consistency.py y apply_effective_race_speed | Bonos fijos y velocidad aplicables. Parte de las elecciones raciales sigue en texto. |
| RF-07 | Seleccionar clase y subclase, incluyendo las opciones de Crystalpunk. | Código | class_dd, subclass_dd y classes.json | Hay 14 clases y selección de subclase. El alcance de los rasgos se evalúa en RF-19. |
| RF-08 | Elegir trasfondo y aplicar beneficios, competencias y equipo. | Parcial | apply_background y add_background_gear_packs | Aplica beneficios y equipo. Quedan elecciones textuales sin estructurar. |
| RF-09 | Asignar atributos por arreglo estándar, 4d6 o manual. | Prueba | ability_generation.py y test_ability_generation.py | Arreglo, tiradas de cuatro dados y asignación por índices. La edición manual está en Stats. |
| RF-10 | Distinguir atributos base, bonos raciales y aumentos por nivel. | Prueba | ability_breakdown y test_character_services.py | Se registran base, raza y aumentos. En fichas antiguas la base puede ser inferida. |
| RF-11 | Calcular modificadores y bonificación de competencia. | Prueba | ability_modifier y proficiency_bonus | test_local_release.py cubre puntuaciones y cambios de bonificación por nivel. |
| RF-12 | Asignar habilidades, salvaciones, idiomas y herramientas con opciones y cupos. | Parcial | skill_guidance.py y classes.json | Solo Evolutionist y Soulshaper declaran skills_choose. Faltan cupos estructurados en las otras 12 clases. |
| RF-13 | Modificar elecciones sin duplicar competencias ni bonos. | Parcial | replace_fixed_bonuses y current_skill_ledger | Hay protección para bonos raciales y elecciones guiadas. Falta demostrar retiro de todas las competencias al cambiar de fuente. |
| RF-14 | Gestionar aumentos de característica y dotes al subir de nivel. | Parcial | apply_manual_asi_choice y milestone_choices | Se aplican aumentos. La dote aparece como decisión pendiente sin una selección estructurada equivalente. |
| RF-15 | Aplicar equipamiento inicial, armas, armaduras y objetos especiales. | Código | apply_starting_equipment y apply_suggested_armor | El asistente añade armas, paquetes y equipo inicial. La economía se revisa en RF-34. |
| RF-16 | Mostrar las elecciones pendientes y resolverlas directamente. | Parcial | pending_choice_model y refresh_pending_actions | Hay acciones para atributos, habilidades, idiomas, herramientas y hechizos. Otras decisiones quedan como recordatorios. |

### Progresión

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-17 | Subir de nivel y actualizar estadísticas dependientes. | Prueba | preview_level_up y apply_level_up | El motor calcula y aplica el nivel. La interfaz vuelve a comparar la previsualización antes de confirmar. |
| RF-18 | Calcular PV, dados de golpe y progresión por clase. | Prueba | progression_engine.py y spend_hit_die | Pruebas de PV iniciales, incrementos y límite de dados. No acreditan todos los rasgos de cada clase. |
| RF-19 | Incorporar rasgos y capacidades obtenidas en cada nivel. | Parcial | feature_names_at_level y catalog_validation.py | El validador advierte falta de progresión estructurada en 12 clases base. |
| RF-20 | Gestionar mejoras y decisiones de subclase. | Parcial | subclass_dd y listado de rasgos por nivel | Selección y resumen disponibles. Las decisiones específicas dependen del catálogo y de anotaciones. |
| RF-21 | Actualizar recursos, usos y espacios de conjuro al subir de nivel. | Parcial | sync_class_resources y sync_spellcasting | Se recalculan máximos. Cambiar nivel cambia el perfil y puede rellenar usos gastados. Revisar también al bajar nivel. |
| RF-22 | Conservar elecciones al modificar el nivel o reconstruir. | Parcial | apply_builder_all y progression_log | Se conservan notas y varias elecciones. Falta comprobar reconstrucción y reversión completa sin pérdida o duplicación. |

### Combate y mesa

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-23 | Calcular CA, iniciativa, velocidad, ataque y daño. | Código | calculate_armor_class, refresh_stats y refresh_weapons | Se calculan CA, iniciativa, ataque y daño. La velocidad se actualiza por raza. Propiedades especiales aparte. |
| RF-24 | Administrar PV, temporales, dados de golpe y salvaciones contra muerte. | Prueba | game_table.py y test_game_table.py | Se prueban PV temporales, daño, curación, dados y salvaciones de muerte. |
| RF-25 | Gestionar condiciones y efectos temporales. | Parcial | toggle_condition | Permite añadir y retirar estados. No controla duración ni caducidad de efectos. |
| RF-26 | Aplicar propiedades de armas: arcanic, defender, pierce, burst, erupt, cleave. | Parcial | special_weapon_properties y weapon_properties_label | El módulo reconoce propiedades. No se encontró aplicación de los seis efectos en el cálculo de ataques. |
| RF-27 | Registrar usos de recursos de combate, gastarlos y recuperarlos. | Código | adjust_class_resource y reset_class_resources | Permite modificar y reiniciar usos. La recuperación por descanso se revisa aparte. |
| RF-28 | Ejecutar descansos cortos y largos según reglas configuradas. | Parcial | tabletop_rest_action y take_rest | La acción exige cinco días y el motor limita los descansos cortos sin consultar la configuración. |
| RF-29 | Sistema de tiradas de dados. | Prueba | roll_dice y record_roll | Se prueban expresiones, ventaja, desventaja, historial y entradas inválidas. |

### Equipo y economía

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-30 | Añadir, modificar, equipar y retirar objetos, armas y armaduras. | Parcial | add_equipment, remove_equipment y apply_armor | Altas y bajas disponibles. Falta edición y estado equipado uniforme para armas y objetos. |
| RF-31 | Gestionar cantidades, propiedades, requisitos y equipo inicial. | Código | add_equipment, weapon_requirement_ok y validate_equipment | Registra cantidades y comprueba requisitos y competencias de equipo. |
| RF-32 | Armaduras especiales y mejoras de CA desde nivel 5. | Código | calculate_armor_class | Selecciona base_ac_5_plus al alcanzar nivel 5 y aplica modificador y escudo. |
| RF-33 | Paquetes de equipo y sus límites. | Código | gear_pack_limit y validate_equipment | Calcula el límite según Fuerza y avisa del exceso. No bloquea toda alta. |
| RF-34 | Dinero en gem pieces, gastos y adquisiciones. | Parcial | change_gems y apply_starting_equipment | Hay libro de ingresos y gastos. Gem Case se añade como objeto y las adquisiciones no concilian el saldo automáticamente. |

### Objetos mágicos

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-35 | Espacios mágicos según nivel, rareza y requisitos. | Prueba | magic_capacity y magic_summary | Pruebas de capacidad, coste y rareza en test_crystalpunk_rules.py. El interruptor de campaña se evalúa en RF-05. |
| RF-36 | Despertar, sintonización, cargas, bloqueo y recuperación de espacios. | Parcial | awaken_magic_item y recharge_magic_items | Despertar, sintonización y cargas presentes. No se identificó un ciclo completo de bloqueo y liberación de espacios. |

### Hechizos

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-37 | Consultar hechizos y descripciones desde un catálogo. | Código | spell_catalog_items y spell_detail_markdown | Consulta y descripciones para los 24 hechizos incluidos. No hay catálogo base completo. |
| RF-38 | Filtrar por clase, nivel y listas autorizadas. | Parcial | filtered_spell_db y show_all_spells | Filtra por clase y nivel. El filtro no garantiza que cada incorporación respete la lista autorizada. |
| RF-39 | Gestionar trucos, conocidos, preparados y disponibles. | Parcial | toggle_spell_prepared y spell_counts | Registro y preparación disponibles. No se acreditan todos los cupos por clase y nivel. |
| RF-40 | CD de salvación, ataque mágico y atributo asociado. | Código | refresh_stats y spellcasting_class_profile | Calcula CD y ataque con competencia y modificador del atributo de lanzamiento. |
| RF-41 | Consumir y recuperar espacios y usos especiales. | Parcial | adjust_spell_slot y reset_spell_slots | Permite gastar y reiniciar espacios. La recuperación especial según descanso no está integrada en todos los perfiles. |
| RF-42 | Incorporar los 24 hechizos nuevos y las modificaciones a existentes. | Parcial | app.py líneas 8489–8492 y data/spell_rules.json | Los 24 nuevos están cargados. El panel busca altered_spells y el archivo declara spell_alterations. Las tres alteraciones no aparecen por esa ruta. |

### Clases y reglas de Crystalpunk

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-43 | Aumentaciones y mejoras de Evolutionist con requisitos y nivel. | Código | evo_eligible_upgrades y add_evo_augmentation | Comprueba nivel y aumentaciones requeridas para ofrecer mejoras. |
| RF-44 | Activación de mejoras, Ignition y recursos de Evolutionist. | Código | activate_evo_upgrade y start_evo_ignition | Hay controles de activación, continuación, coste y término de Ignition. |
| RF-45 | Aspectos, disciplinas, Soul Surge, fragmentos y manifestaciones de Soulshaper. | Código | apply_soulshaper_profile, use_soul_surge y conjure_soulblade | El módulo gestiona aspectos, disciplinas, fragmentos y manifestaciones. |
| RF-46 | Progresión y recuperación automática de recursos de ambas clases. | Parcial | sync_soulshaper_class_resources y tabletop_rest_action | Hay sincronización de clase. Mesa deja la recuperación de recursos especiales a revisión manual. |
| RF-47 | Navigation y Streetwise sustituyendo las habilidades indicadas. | Parcial | skill_to_ui_name y SKILLS | Navigation y Streetwise usan etiquetas combinadas con las habilidades antiguas. Falta validar reemplazo en datos y exportaciones. |
| RF-48 | Reglas de descanso recomendadas. | Parcial | game_table.take_rest y tabletop_rest_confirm | Hay límite de beneficios cortos y confirmación del largo. Falta integrar recursos y opciones de la campaña. |
| RF-49 | Resurrección, alma cercenada y *Blaze of Glory* opcionales. | Parcial | severed_soul_dc y rule_toggle_controls | Hay CD y preferencias. No se identificó resolución completa de resurrección y Blaze of Glory. |
| RF-50 | *Edge Die* cuando la campaña lo habilite. | Parcial | refresh_rules_panel y edge_result_text | Se calcula el resultado sin consultar si Edge Die está habilitado en esa campaña. |

### Validación, ficha y exportación

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-51 | Validar requisitos, elecciones, límites e inconsistencias. | Parcial | final_validation_report | Comprueba múltiples inconsistencias. La cobertura está limitada por los requisitos y elecciones sin estructurar. |
| RF-52 | Mostrar errores, advertencias y pasos concretos. | Código | validation_card y run_validation_fix | Clasifica avisos y muestra acciones de corrección para casos compatibles. |
| RF-53 | Ficha completa, legible y editable. | Parcial | tab_contents y apply_state_to_controls | Hay secciones editables. La legibilidad y la conservación al navegar requieren una prueba gráfica real. |
| RF-54 | Vista rápida de combate y recursos para la partida. | Parcial | refresh_tabletop y refresh_class_automation | Mesa muestra combate e historial. Los recursos de clase y magia se consultan en secciones distintas. |
| RF-55 | Exportar a HTML y a formatos de documento. | Parcial | export_character_html, export_character_md, export_character_txt y build_character_pdf | PDF requiere Playwright y Chromium. requirements.txt no declara Playwright y no se verificó una descarga real. |
| RF-56 | Notas, objetivos, contactos y acontecimientos. | Parcial | notes_tf y gm_ui.py | Hay texto libre y eventos de campaña. La ficha no separa objetivos, contactos y acontecimientos. |
| RF-57 | Datos locales con respaldo y recuperación. | Prueba | write_character_json y restore_latest_character_backup | Rotación y restauración individual probadas. La limitación ZIP corresponde a RF-66. |

### Director de juego

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-58 | Administrar grupos y campañas compartidas. | Parcial | gm_from_config y render_group | Grupo por campaña y traslado por ZIP. Los integrantes se incorporan por nombre sin sincronización en vivo. |
| RF-59 | Vehículos y su combate. | Parcial | vehicle_upgrade y add_participant | Vehículos con CA, velocidad, mejoras, iniciativa y PV. Faltan reglas específicas de maniobra y ataque. |
| RF-60 | Fichas de PNJ, criaturas y monstruos. | Parcial | create_entry y render_records | PNJ y monstruos tienen tipo, CA, PV y notas. El perfil de combate es básico. |
| RF-61 | Encuentros y *Living Nightmares*. | Parcial | add_participant y advance_encounter | Iniciativa, rondas y PV independientes probados. Living Nightmare se distingue por categoría sin mecánicas propias. |
| RF-62 | Misiones, recompensas y acontecimientos. | Parcial | mission_event y set_status | Misiones, recompensas y eventos enlazados. La entrega al saldo individual es manual. |

### Propuestas transversales

| RF | Requisito | Evidencia | Punto de revisión | Resultado y límite |
|---|---|---|---|---|
| RF-63 | **Versión de esquema y migración** de fichas: cada JSON declara su versión y la app migra las antiguas al abrirlas. | Prueba | migrate_character y test_character_services.py | Migra versiones antiguas en memoria, conserva extensiones y rechaza esquemas futuros. |
| RF-64 | **Desglose de atributos** persistente (base, raza, nivel, objetos) con el valor final calculado. | Parcial | ability_breakdown y final_scores | Hay componentes y ajuste manual residual. No se acreditó cálculo automático de bonos desde objetos equipados. |
| RF-65 | **Modelo de datos de campaña** (jugadores, grupo, configuración, reglas activas) separado de la ficha. | Prueba | ensure_campaign y update_gm_config | El archivo de campaña separa grupo, reglas y jugadores. Las pruebas comprueban aislamiento y conservación. |
| RF-66 | **Respaldo y restauración** con ZIP de campaña y respaldos automáticos rotativos antes de sobrescribir. | Parcial | create_campaign_zip y restore_campaign_zip | Caso reproducido con 101 fichas. El exportador genera un respaldo que el restaurador rechaza por número de entradas. |
| RF-67 | **Importar y exportar la ficha en JSON** y abrir fichas de otra instalación. | Prueba | export_character_json e import_character_json | Se prueba el intercambio sin sobrescribir fichas existentes. |
| RF-68 | **Deshacer y registro de cambios** en la ficha (qué cambió y cuándo). | Parcial | record_change y restore_latest_character_backup | Historial de campos y fecha. Solo se puede volver a una copia completa, sin deshacer cada operación. |
| RF-69 | **Idioma unificado:** hoy se mezclan nombres en inglés (reglamento) y en español (habilidades, interfaz). Definir una tabla de términos y una opción de idioma. | Parcial | glossary_markdown y translate_term | Glosario en dos idiomas. Falta un selector que cambie toda la interfaz. |
| RF-70 | **Validación de datos contra el reglamento:** pruebas que comprueben los JSON (referencias cruzadas, campos obligatorios, duplicados). | Parcial | validate_catalogs y test_quality_tools.py | Valida estructura, duplicados y algunas referencias. No acredita correspondencia completa con el manual. |
| RF-71 | **Modo consulta** (solo lectura) de la ficha para compartir en la mesa sin riesgo de editarla. | Prueba | readonly_character_html y test_quality_tools.py | Resumen HTML estático con escape de texto y prueba de que no altera la ficha. |
| RF-72 | **Pruebas de interfaz** (al menos de humo) para Flet y una lista de verificación manual por versión. | Parcial | test_local_release.py y docs/SPRINTS.md | Hay lista manual, compilación e importación con Flet simulado. Falta iniciar una interfaz real en las pruebas. |
