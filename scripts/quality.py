"""Puerta de calidad del repo: `ruff` (defectos), `mypy` (tipos) y la suite de pruebas.

    python scripts/quality.py            # las tres cosas, en orden
    python scripts/quality.py --fast     # sin pruebas (solo estatico, para iterar)
    python scripts/quality.py --fix      # ademas aplica los arreglos seguros de ruff

Es lo mismo que corre el CI en `.github/workflows/tests.yml`; si algo no esta instalado
(`pip install -e .[dev]`) se dice y se sale con error, en vez de fingir que pasa.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from emulator.console import utf8_stdout  # noqa: E402


def run(nombre: str, cmd: list[str]) -> bool:
    print(f"== {nombre}: {' '.join(cmd)}", flush=True)
    p = subprocess.run(cmd, cwd=ROOT, check=False)
    print(f"== {nombre}: {'ok' if p.returncode == 0 else 'FALLA'}", flush=True)
    return p.returncode == 0


def main(argv: list[str]) -> int:
    utf8_stdout()
    fix = "--fix" in argv
    pasos: list[tuple[str, list[str]]] = []
    for herramienta, args in (("ruff", ["check", ".", *(["--fix"] if fix else [])]), ("mypy", [])):
        if shutil.which(herramienta) is None:
            print(f"falta {herramienta}: pip install -e .[dev]", file=sys.stderr)
            return 2
        pasos.append((herramienta, [herramienta, *args]))
    if "--fast" not in argv:
        pasos.append(("pytest", [sys.executable, "-m", "pytest", "-q"]))
    fallos = [nombre for nombre, cmd in pasos if not run(nombre, cmd)]
    if fallos:
        print(f"no pasa: {', '.join(fallos)}", file=sys.stderr)
        return 1
    print("todo en verde")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
