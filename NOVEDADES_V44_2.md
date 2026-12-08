# Crystalpunk v44.2 — Habilidades guiadas (candidata)

La v44.2 **continúa a partir de v44.1**: conserva el arreglo estándar, las tiradas 4d6, el diseño de estadísticas y el guardado local sin AWS.

## Nuevo: asistente de competencias por origen

En la pestaña **Estadísticas → Habilidades**, sobre la grilla manual, aparece un asistente opcional:

- Enseña opciones y número de elecciones disponibles para cada grupo explícito del trasfondo y de la clase.
- Cada botón asigna una competencia; pulsarlo de nuevo libera su cupo. No se deshabilitan ni ocultan casillas.
- Evita usar una misma habilidad como dos elecciones guiadas diferentes.
- Las competencias fijas del trasfondo se distinguen de las que se eligen (activar las fijas mediante **Aplicar background**).
- Guarda el origen en `guided_skill_choices` y recuerda qué casillas activó el asistente en `guided_skill_auto_checked`, junto al JSON del personaje.
- Integra los cupos y opciones con **Builder → Pendientes accionables**.
- Los datos existentes de fichas anteriores siguen cargándose. Si una ficha antigua no registra el origen, el cupo inicial es una estimación a partir de las competencias marcadas. No se asigna automáticamente un origen incierto.
- Al cambiar de clase o trasfondo, **no se borran automáticamente habilidades anteriores**. Revisa las casillas manuales para evitar proficiencias residuales.

## Límites reconocidos

Los catálogos incluidos describen `skills_choose` solamente para **Evolutionist** y **Soulshaper**. La aplicación no inventa opciones para las otras doce clases de D&D 5e. Las competencias debidas a razas no están estructuradas en forma uniforme y continúan sujetas a revisión manual.

El trasfondo **Spellworker** describe su elección en lenguaje natural (habilidad apropiada a la especialidad); no dispone de una lista que podamos aplicar automáticamente con seguridad. El asistente lo señala en lugar de crear una habilidad inexistente.

**Importante:** si cambias manualmente una casilla que había asignado el asistente, este libera su origen en el registro, para que el contador no quede desfasado.

## Instalación de parche en Windows / PyCharm

1. Cierra la aplicación con `Ctrl+C`.
2. Haz copia de `characters/` y de `app.py`.
3. Descarga `crystalpunk_v44_2_local_patch.zip` en Descargas.
4. En PowerShell, desde cualquier directorio:

```powershell
$proyecto = 'C:\Users\pablo\PycharmProjects\crystalpunk'
Copy-Item "$proyecto\app.py" "$proyecto\app.py.respaldo_v44_1" -Force
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\crystalpunk_v44_2_local_patch.zip" -DestinationPath $proyecto -Force
Set-Location $proyecto
.\.venv\Scripts\python.exe iniciar.py
```

El parche reemplaza `app.py`, añade `skill_guidance.py`, documentación y pruebas; no contiene ni elimina `characters/`, `exports/`, `data/` ni `.venv/`. No es necesario reinstalar Flet. Si `requirements.txt` ya tiene `fastapi==0.144.0`, consérvalo.

## Qué comprobar visualmente

1. Selecciona trasfondo **Mercenary** y clase **Evolutionist**.
2. En **Estadísticas → Habilidades**, asigna dos elecciones de Mercenary y dos de Evolutionist sin repetir.
3. Quita una y sustitúyela por otra. Comprueba que el cupo vuelve a completarse y que no cambia el tamaño de las estadísticas.
4. Guarda, reinicia y carga la ficha; comprueba que los botones conservan sus elecciones.
5. Cambia a **Barbarian**; la edición manual debe seguir accesible. Revisa competencias anteriores al cambiar el origen.

La sintaxis y las reglas del asistente tienen pruebas automáticas. **Falta validar los controles con Flet real en Windows** antes de declarar estable v44.2.
