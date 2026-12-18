# Iniciar Crystalpunk Web en Windows y PyCharm

Esta guía permite ejecutar Crystalpunk **localmente**, sin AWS, RDS, MySQL ni Docker.

**Repositorio:** https://github.com/MarksZero/crystalpunk  
**Rama para probar Sprint 0:** `sprint/00-estabilizacion`  
**Ruta de ejemplo:** `C:\Users\pablo\PycharmProjects\crystalpunk`  
**URL de acceso:** http://127.0.0.1:8550

> **Seguridad de datos:** los personajes se guardan en `characters/` y las exportaciones en `exports/`. No borres estas carpetas ni subas su contenido a GitHub.

## 1. Abrir el proyecto y cambiar de rama

1. Abre la carpeta `C:\Users\pablo\PycharmProjects\crystalpunk` en PyCharm.
2. Comprueba en **Git → Commit** que no existan cambios locales sin respaldar.
3. Usa **Git → Fetch** para actualizar las referencias remotas.
4. Pulsa el nombre de la rama actual (por ejemplo, `master`) en el selector de Git de PyCharm.
5. En **Remote Branches**, localiza `origin/sprint/00-estabilizacion` y elige **Checkout as New Local Branch**.
6. Confirma que la rama activa sea `sprint/00-estabilizacion`.

Alternativa por terminal de PyCharm (PowerShell):

```powershell
git fetch origin
git switch --track origin/sprint/00-estabilizacion
```

Si la rama local ya existe:

```powershell
git switch sprint/00-estabilizacion
```

> Si Git bloquea el cambio de rama por archivos modificados, **no descartes los cambios**. Respalda primero los archivos relevantes y revisa `git status`.

## 2. Comprobar Python y el intérprete

Abre **Terminal** en PyCharm y sitúate en el proyecto:

```powershell
Set-Location "C:\Users\pablo\PycharmProjects\crystalpunk"
py --version
```

Se puede usar Python 3.11, 3.12 o 3.13. Si no existe `.venv`, créalo:

```powershell
py -3 -m venv .venv
```

En PyCharm, comprueba que **Settings → Project → Python Interpreter** apunte a:

```text
C:\Users\pablo\PycharmProjects\crystalpunk\.venv\Scripts\python.exe
```

No es necesario activar `.venv` manualmente: los comandos siguientes llaman directamente a su Python.

## 3. Instalar las dependencias

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

El repositorio fija `flet[all]==0.85.3` y `fastapi==0.144.0` en `requirements.txt`. Se necesitan los componentes de Flet para web, CLI y escritorio; la versión indicada de FastAPI conserva la compatibilidad con esta versión de Flet.

Evita actualizar FastAPI a una versión distinta sin comprobar antes la compatibilidad con Flet.

## 4. Iniciar la aplicación web

En **Terminal**:

```powershell
.\.venv\Scripts\python.exe iniciar.py
```

Debes ver una salida similar a:

```text
Crystalpunk local: http://127.0.0.1:8550
Los personajes se guardan en characters/ y los archivos exportados en exports/
```

Abre **http://127.0.0.1:8550** en tu navegador.

Para detener el servidor, vuelve a la terminal y pulsa **Ctrl+C**.

### Puerto alternativo

Si el puerto 8550 ya está en uso, selecciona otro:

```powershell
.\.venv\Scripts\python.exe iniciar.py --port 8551
```

Después abre http://127.0.0.1:8551.

## 5. Iniciar desde el botón Run de PyCharm

1. Abre `iniciar.py`.
2. Elige **Run → Edit Configurations → + → Python**.
3. Nombre: `Crystalpunk local web`.
4. Script path: `C:\Users\pablo\PycharmProjects\crystalpunk\iniciar.py`.
5. Working directory: `C:\Users\pablo\PycharmProjects\crystalpunk`.
6. Python interpreter: `.venv\Scripts\python.exe`.
7. Guarda la configuración y pulsa **Run**.

La aplicación utiliza `iniciar.py` para lanzar Flet en modo web; **no ejecutes `app.py` directamente** cuando quieras utilizar el iniciador configurado.

## 6. Comprobar el Sprint 0

1. Crea un personaje con nombre `ark` y guárdalo.
2. Comprueba que exista `characters/default/ark.json`.
3. Cierra el servidor, vuélvelo a abrir y carga `ark.json`.
4. Guarda otra vez y verifica que **no** aparezca `ark_json.json`.
5. Repite el guardado: las copias anteriores se conservan en `characters/default/_backups/`, con un máximo de cinco por ficha.
6. Exporta a HTML y comprueba que se siga abriendo correctamente.

Las pruebas automáticas de código pueden ejecutarse con:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Las pruebas unitarias no sustituyen la validación de la interfaz en Windows.

## 7. Solución de errores conocidos

### `ModuleNotFoundError: No module named 'flet_desktop'`

Instala de nuevo las dependencias completas:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### `FastAPI.__init__() got an unexpected keyword argument 'openapi_prefix'`

Comprueba la versión instalada:

```powershell
.\.venv\Scripts\python.exe -m pip show fastapi
```

Si no es la versión fijada en el proyecto, reinstala las dependencias con `requirements.txt`; el archivo especifica `fastapi==0.144.0`.

### El navegador no conecta

- Comprueba que `iniciar.py` sigue ejecutándose sin error en la terminal.
- Confirma que la URL coincide con el puerto mostrado.
- Comprueba si otra aplicación está usando ese puerto; prueba `--port 8551`.

## 8. Guardado, respaldos y actualizaciones

- Personajes: `characters/<campaña>/<personaje>.json`.
- Copias automáticas de una ficha: `characters/<campaña>/_backups/` (Sprint 0).
- Archivos exportados: `exports/`.
- Las carpetas de usuarios y respaldos se excluyen de los nuevos commits mediante `.gitignore`.
- **Cambiar de rama o ejecutar `git pull` no es una estrategia de respaldo de personajes**. Guarda una copia independiente de `characters/` antes de operaciones importantes.

Para obtener los cambios nuevos de la rama activa:

```powershell
git pull --ff-only
```

Antes de fusionar el Sprint 0 a `master`, se deben completar los pasos de comprobación manual y revisar que el PR tenga las pruebas aprobadas.

Consulta también [Plan de sprints](SPRINTS.md) y [Cambios del Sprint 0](CHANGELOG_SPRINT_00.md).
