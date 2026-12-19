# Iniciar Crystalpunk Web en Linux (CachyOS, Arch y otras distribuciones)

Crystalpunk se ejecuta como una web local mediante **Python y Flet**, sin AWS, RDS, MySQL ni Docker.

- Repositorio: https://github.com/MarksZero/crystalpunk
- Rama de pruebas: `sprint/00-estabilizacion`
- Carpeta de ejemplo: `~/Documentos/crystalpunk`
- Dirección web: http://127.0.0.1:8550
- Archivos de personajes: `characters/<campaña>/<personaje>.json`
- Exportaciones: `exports/<campaña>/`

> Los datos de personajes y las exportaciones son locales. No borres estas carpetas ni las añadas a los commits de Git.

## 1. Preparar el sistema

### CachyOS y Arch Linux

Abre una terminal y comprueba las herramientas:

```sh
python --version
git --version
```

Si falta Python o Git:

```sh
sudo pacman -Syu
sudo pacman -S --needed python python-pip git
```

El instalador necesita conexión a internet la primera vez, para obtener los paquetes de Python.

### Ubuntu y Debian

```sh
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git
```

Usa una versión de Python compatible con la configuración del proyecto. La guía de Windows documenta Python 3.11, 3.12 y 3.13; si tu distribución ofrece otra versión, verifica primero la compatibilidad de Flet.

## 2. Descargar el repositorio o actualizarlo

Para **una instalación nueva**:

```sh
mkdir -p ~/Documentos
git clone https://github.com/MarksZero/crystalpunk.git ~/Documentos/crystalpunk
cd ~/Documentos/crystalpunk
git fetch origin
git switch --track origin/sprint/00-estabilizacion
```

Para **una instalación existente**, sin volver a clonar:

```sh
cd ~/Documentos/crystalpunk
git status
git fetch origin
git switch sprint/00-estabilizacion
```

Si aún no existe la rama local y `git switch` falla:

```sh
git switch --track origin/sprint/00-estabilizacion
```

En el selector de ramas de **PyCharm**, también puedes abrir **Remote Branches → origin/sprint/00-estabilizacion → Checkout as New Local Branch**.

**Antes de cambiar de rama:** si `git status` muestra archivos modificados, consérvalos y revísalos. No utilices `git reset --hard` ni `git clean -fdx` para cambiar de versión; podrían borrar trabajo o datos.

## 3. Crear el entorno virtual e instalar dependencias

Desde la carpeta del proyecto:

```sh
cd ~/Documentos/crystalpunk
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

En Ubuntu o Debian, utiliza `python3 -m venv .venv` si `python` no existe.

Las versiones compatibles se especifican en el repositorio:

```text
flet[all]==0.85.3
fastapi==0.144.0
```

No es necesario activar `.venv`: utilizar `.venv/bin/python` funciona tanto en **Bash como en fish**.

### Activación opcional del entorno

- Bash / Zsh: `source .venv/bin/activate`
- fish: `source .venv/bin/activate.fish`

El archivo `activate.fish` aparece después de crear correctamente el entorno virtual.

## 4. Iniciar la web

```sh
cd ~/Documentos/crystalpunk
.venv/bin/python iniciar.py
```

La terminal debe mostrar, entre otras líneas:

```text
Crystalpunk local: http://127.0.0.1:8550
Los personajes se guardan en characters/ y los archivos exportados en exports/
```

Abre en el navegador:

**http://127.0.0.1:8550**

Para detener el servidor, pulsa **Ctrl+C** en la terminal.

Si el puerto 8550 está ocupado:

```sh
.venv/bin/python iniciar.py --port 8551
```

Abre http://127.0.0.1:8551.

El servidor escucha en `127.0.0.1`: por defecto, la web solo se utiliza desde el mismo equipo. No está publicada en Internet.

## 5. Inicio rápido con el script incluido

También puedes ejecutar:

```sh
cd ~/Documentos/crystalpunk
bash iniciar_linux.sh
```

Este script crea `.venv` si falta, instala o verifica los paquetes de `requirements.txt` y ejecuta `iniciar.py`. Por ello, puede intentar comprobar paquetes contra el índice de Python en cada arranque; para trabajar sin conexión o iniciar directamente, usa `.venv/bin/python iniciar.py` si los paquetes ya están instalados.

No es necesario cambiar permisos de ejecución cuando lo llamas con `bash`, incluso si tu terminal habitual es fish.

## 6. Configurar PyCharm en Linux

1. Abre `~/Documentos/crystalpunk` en PyCharm.
2. Ve a **Settings → Project → Python Interpreter** y selecciona el intérprete existente `~/Documentos/crystalpunk/.venv/bin/python`.
3. Abre **Run → Edit Configurations → + → Python**.
4. Nombre: `Crystalpunk local web`.
5. Script path: `~/Documentos/crystalpunk/iniciar.py` (en el selector de archivos, usa la ruta real de tu usuario).
6. Working directory: carpeta del proyecto `crystalpunk`.
7. Python interpreter: `.venv/bin/python`.
8. Guarda y pulsa **Run**.

El iniciador llama a Flet en modo web; para usar la configuración prevista, ejecuta `iniciar.py` y no `app.py` directamente.

## 7. Probar la instalación y el Sprint 0

Pruebas automáticas:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Prueba manual recomendada:

1. Crea un personaje llamado `ark` y guárdalo.
2. Comprueba `characters/default/ark.json`.
3. Detén el servidor, reinicia y carga `ark.json`.
4. Guarda nuevamente: **no** debe generarse `ark_json.json`.
5. Guarda varias veces y revisa `characters/default/_backups/` (máximo cinco copias anteriores por ficha).
6. Exporta a HTML y comprueba que se abre correctamente.

## 8. Problemas frecuentes

### `No module named pip`, `No module named venv` o falla la creación de .venv

Instala los paquetes Python/venv propios de tu distribución; en Ubuntu/Debian es `python3-venv`. Si un entorno se creó incompleto, revisa primero su contenido antes de volver a crearlo. No uses `sudo pip install` ni instales las dependencias del proyecto en el Python del sistema.

### Falta `flet_desktop`

```sh
.venv/bin/python -m pip install -r requirements.txt
```

### `FastAPI.__init__() got an unexpected keyword argument 'openapi_prefix'`

```sh
.venv/bin/python -m pip show fastapi
.venv/bin/python -m pip install -r requirements.txt
```

El proyecto requiere `fastapi==0.144.0` para la versión de Flet fijada.

### La URL no abre o el navegador queda esperando

- Confirma que la terminal no muestre un traceback.
- Comprueba que la URL y el puerto sean los impresos por `iniciar.py`.
- Prueba con `--port 8551` si el puerto está ocupado.
- Evita cerrar la terminal mientras utilizas la web.

### Error de permisos al guardar fichas

Guarda el proyecto en una carpeta del usuario, como `~/Documentos/crystalpunk`; evita iniciar Crystalpunk como root.

## 9. Actualización, datos locales y respaldo

Antes de actualizar, guarda una copia de `characters/` **fuera del repositorio**; cambiar de rama no reemplaza un respaldo:

```sh
mkdir -p ~/RespaldosCrystalpunk
cp -a ~/Documentos/crystalpunk/characters ~/RespaldosCrystalpunk/characters-copia
```

Para actualizar la rama actual:

```sh
cd ~/Documentos/crystalpunk
git status
git pull --ff-only
```

El archivo `.gitignore` evita agregar **nuevos** datos de usuario por accidente, pero no elimina archivos que ya hayan sido versionados previamente. Comprueba siempre `git status` antes de hacer commits.

## Otros documentos

- [Instrucciones para Windows y PyCharm](INICIAR_WEB_LOCAL.md)
- [Plan de sprints](SPRINTS.md)
- [Cambios del Sprint 0](CHANGELOG_SPRINT_00.md)
