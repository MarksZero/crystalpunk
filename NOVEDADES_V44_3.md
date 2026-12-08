# Crystalpunk v44.3 local candidate — consistencia de atributos

Base: **v44.2**, confirmada funcional en Windows/PyCharm.

## Qué mejora

- **Aplicar raza** sustituye las bonificaciones raciales fijas anteriores por las de la raza y subraza elegidas. Pulsar el botón dos veces no las duplica.
- **Construir todo** utiliza la misma operación, para impedir la doble suma al cambiar de raza.
- En **Stats**, el texto pequeño «Raza aplicada / pendiente» muestra los bonos fijos documentados. No se rediseñan las seis tarjetas ni se bloquean habilidades.
- **Arreglo estándar / 4d6:** cuando se reemplazan los seis valores base, se respetan los ASI manuales registrados y los bonos raciales que ya estaban aplicados para la raza actual.
- Al seleccionar otra raza **sin** aplicarla y reemplazar las puntuaciones base, se elimina la marca racial anterior y se solicita «Aplicar raza»; nunca se arrastra silenciosamente el bono previo.
- La ficha JSON guarda `race_asi_snapshot` con el origen y los bonos fijos aplicados. Las fichas anteriores, que solo tienen `race_asi_applied`, son compatibles si su origen figura en los catálogos disponibles.
- **Builder, Flujo y Validación** detectan una raza seleccionada distinta de la previamente aplicada.
- No hay conexión con AWS; se conservan las funcionalidades de v44.1 y v44.2.

## Lo que no cambia

- Guardado/carga de personajes en `characters/`.
- Exportaciones en `exports/`, HTML y fondo visual.
- Asistente de habilidades y casillas manuales sin bloqueo.
- Los métodos de atributos: manual, arreglo estándar y 4d6 descartando el menor.
- Estadísticas compactas de v42.

## Instalación sobre v44.2

1. Detén la aplicación con `Ctrl+C`.
2. Descarga `crystalpunk_v44_3_local_patch.zip` a Descargas.
3. En PowerShell:

```powershell
$proyecto = "C:\Users\pablo\PycharmProjects\crystalpunk"
Copy-Item "$proyecto\app.py" "$proyecto\app.py.respaldo_v44_2" -Force
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\crystalpunk_v44_3_local_patch.zip" -DestinationPath $proyecto -Force
Set-Location $proyecto
.\.venv\Scripts\python.exe iniciar.py
```

El ZIP no contiene ni sobreescribe `characters/`, `exports/`, `data/`, `assets/` ni `.venv/`.

## Pruebas de aceptación en el navegador

1. En personaje nuevo, asigna atributos base de 10, elige **Beastfolk / Furborn** y pulsa «Aplicar raza». Debe sumar **Sabiduría +1** y **Constitución +2**.
2. Cambia a **Beastfolk / Scaleborn** y pulsa «Aplicar raza». Debe **retirar Constitución +2** y **sumar Fuerza +2**, sin volver a sumar Sabiduría +1.
3. Pulsa otra vez «Aplicar raza» y después «Construir todo». Las estadísticas no deben cambiar de nuevo por la raza.
4. Cambia a **Human**, pulsa «Aplicar raza» y comprueba que se retiran los bonos fijos previos.
5. Prueba el arreglo estándar y los dados, aplica un bono de raza, vuelve a generar atributos y revisa los valores finales.
6. Guarda el personaje, cierra la aplicación, vuelve a cargarlo y repite el cambio de subraza.
7. Comprueba el asistente de habilidades (por ejemplo, Mercenary + Evolutionist) y exporta la ficha HTML.

## Limitación importante

Las fichas antiguas ya afectadas por la doble suma de bonos **no se pueden corregir automáticamente con seguridad**: los campos guardan valores finales, no siempre hay información sobre cada modificación manual previa. Examina esos personajes y corrige sus valores si corresponde.

Las mejoras ASI manuales se siguen conservando al cambiar de raza, pero **no se identifica automáticamente si fueron una elección racial o una mejora de nivel**. Revísalas al cambiar de linaje.

Se ejecutaron 32 pruebas automáticas. La interfaz de v44.3 todavía requiere la validación en Windows; **no se declara estable hasta entonces**.
