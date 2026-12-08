# Crystalpunk v44.3 local candidate

**Estado:** candidata a estable, construida desde la **v42 stable** (confirmada funcional en AWS). No incorpora los experimentos fallidos de v43.

**Novedad v44.1:** métodos de atributos por arreglo estándar y 4d6, con asignación e intercambio de valores. Lee `NOVEDADES_V44_1.md`.

**Novedad v44.2:** selección guiada de competencias por clase y trasfondo, sin bloquear casillas, con cupos y persistencia local. Lee `NOVEDADES_V44_2.md`.

**Novedad v44.3:** aplicación/reemplazo seguro de bonificaciones raciales fijas, incluso al cambiar de subraza, y estado de aplicación en Stats. Lee `NOVEDADES_V44_3.md`.

## Qué incluye

- Código completo de la hoja Flet de v42, con todas sus funciones de creación y edición.
- 12 archivos JSON de datos: razas, clases, subclases, trasfondos, hechizos, reglas, armas, equipo y módulos especiales. La disponibilidad de archivos no significa que el catálogo cubra todo el libro Crystalpunk.
- 5 fondos visuales de la ficha HTML.
- Guardado y carga **en archivos JSON locales** por campaña.
- Exportaciones HTML, TXT y Markdown. Los archivos quedan en `exports/` y sus versiones servidas en `assets/downloads/`.
- `iniciar.py`, `iniciar_windows.bat` e `iniciar_linux.sh` para usar navegador local en `127.0.0.1:8550`.
- Pruebas automáticas de consistencia de archivos (`python -m unittest discover -s tests -v`).

## Iniciar en Windows 11 (sin AWS)

1. Descomprime el ZIP completo en una carpeta editable, no lo ejecutes desde el ZIP.
2. Ten Python 3.11, 3.12 o 3.13 instalado, con pip y acceso a internet para la primera instalación.
3. Ejecuta `iniciar_windows.bat` (o, en PowerShell):

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe iniciar.py
   ```

4. Abre <http://127.0.0.1:8550> en un navegador. Detén con `Ctrl+C`.

No hace falta habilitar scripts PowerShell ni configurar claves AWS.

## Iniciar en Linux (Bazzite / Fedora Atomic y otras distribuciones)

Necesitas Python con `venv` y `pip` disponibles en un entorno con permisos de usuario.

```bash
chmod +x iniciar_linux.sh
./iniciar_linux.sh
```

También puedes crear un entorno desde PyCharm y ejecutar `iniciar.py` con ese intérprete. Los paquetes de Python se descargan durante la primera instalación; después, la aplicación funciona sin internet.

## Desde PyCharm

1. Abre la carpeta de Crystalpunk como proyecto (por ejemplo, `C:\Users\pablo\PycharmProjects\crystalpunk`).
2. Crea o selecciona un intérprete Python virtual `.venv`.
3. Instala `requirements.txt` desde su terminal.
4. Ejecuta `iniciar.py` con ese mismo intérprete.

El iniciador llama a la CLI de Flet del entorno seleccionado. No es necesario ejecutar `app.py` directamente.

## Datos y copias manuales

- Personajes: `characters/<campaña>/<nombre>.json`.
- Exportaciones: `exports/<campaña>/`.
- Imágenes del personaje: `assets/`.
- Para hacer una copia, **con la aplicación cerrada** guarda manualmente las carpetas `characters` y `exports`.
- No se generan carpetas de backup adicionales automáticamente.
- Si los personajes antiguos estaban **solo en RDS**, no están dentro de este ZIP; necesitarás obtener los JSON o una copia de base de datos si más adelante recuperas acceso.
- Por defecto NO hay conexiones a MySQL/RDS ni a AWS.

## Exportación PDF

Recomendada: **exporta HTML y elige Imprimir → Guardar como PDF** en el navegador.
La función PDF integrada de v42 puede requerir herramientas externas (Playwright y navegador); no se considera validada en este paquete local.

## Límites y cambios pospuestos

El objetivo de esta entrega es **estabilizar primero la ejecución sin AWS**. Por seguridad:

- Se añadió un asistente opcional de atributos sin rediseñar las tarjetas de estadísticas de v42.
- No se introdujo un contador fijo de 27 puntos de atributos.
- No se deshabilitaron ni ocultaron casillas de habilidades.
- Se conserva el Builder y `Pendientes accionables`; desde v44.2 las elecciones guiadas se conectan a los pendientes.
- El asistente v44.2 utiliza solo cupos y opciones explícitos de los datos: Evolutionist, Soulshaper y trasfondos. No inventa reglas para las otras doce clases; las habilidades de origen racial requieren más datos estructurados.

## Estado de calidad

Se ejecutan verificaciones de sintaxis, presencia de 12 archivos JSON, estructura de los datos, funciones base de personajes y modo de almacenamiento local. **La interfaz Flet aún requiere comprobación en un PC con Flet instalado**; sin esa prueba, `v44.3` permanece como *candidate*, no como *stable*.

## Si no inicia

Desde la carpeta del proyecto, comprueba:

```bash
python -m unittest discover -s tests -v
```

La salida de `iniciar.py` debe mostrar errores de dependencias o de puertos. Si falla después de arrancar, adjunta ese error exacto.
