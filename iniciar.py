"""Iniciador local de Crystalpunk v44.3. No requiere AWS ni MySQL."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
def main():
    parser = argparse.ArgumentParser(description="Ejecutar Crystalpunk en navegador local")
    parser.add_argument("--port", type=int, default=8550, help="Puerto de localhost")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1024 y 65535")
    required = ["races", "classes", "backgrounds", "spells", "rules", "gear", "weapons", "armor", "evolutionist_data", "soulshaper_data"]
    missing = [f"data/{name}.json" for name in required if not (ROOT / "data" / f"{name}.json").is_file()]
    if missing:
        print("Faltan archivos de datos:", ", ".join(missing), file=sys.stderr)
        return 2
    script_dir = Path(sys.executable).parent
    executable = script_dir / ("flet.exe" if os.name == "nt" else "flet")
    if not executable.exists():
        print("Flet no está instalado en este entorno de Python.", file=sys.stderr)
        print("Ejecuta: python -m pip install -r requirements.txt", file=sys.stderr)
        return 2
    env = dict(os.environ)
    env["CRYSTALPUNK_LOCAL_ONLY"] = "1"
    env["CRYSTALPUNK_STORAGE"] = "files"
    env["PUBLIC_BASE_URL"] = f"http://127.0.0.1:{args.port}"
    url = f"http://127.0.0.1:{args.port}"
    print(f"Crystalpunk local: {url}",flush=True)
    print("Los personajes se guardan en characters/ y los archivos exportados en exports/", flush=True)
    args_cmd = [str(executable), "run", "--web", "--host", "127.0.0.1", "--port", str(args.port), "--assets", "assets", "app.py"]
    try:
        return subprocess.call(args_cmd, cwd=ROOT, env=env)
    except KeyboardInterrupt:
        return 130
if __name__ == "__main__":
    raise SystemExit(main())
