"""Notas de una versión, sacadas de `CHANGELOG.md` (formato Keep a Changelog).

    python scripts/changelog.py 1.0.0        # imprime la sección, para el release de GitHub
    python scripts/changelog.py v1.0.0       # la etiqueta tal cual llega del flujo de release
    python scripts/changelog.py --actual     # la versión del paquete

Sin la sección, sale con 1: un release sin notas es un release que nadie puede leer.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from emulator._version import __version__  # noqa: E402
from emulator.console import utf8_stdout  # noqa: E402


def seccion(texto: str, version: str) -> str | None:
    """Cuerpo de `## [version] ...` (sin el encabezado), o None si no está."""
    patron = re.compile(rf"^##\s*\[{re.escape(version)}\][^\n]*\n(.*?)(?=^##\s*\[|\Z)",
                        re.MULTILINE | re.DOTALL)
    m = patron.search(texto)
    return m.group(1).strip() + "\n" if m else None


def version_de(etiqueta: str) -> str:
    """`v1.0.0` y `1.0.0` son la misma versión (la etiqueta de git lleva la uve)."""
    return etiqueta.strip().lstrip("vV")


def main(argv: list[str]) -> int:
    utf8_stdout()
    version = __version__ if argv[:1] == ["--actual"] else version_de(argv[0] if argv else "")
    if not version:
        print("uso: python scripts/changelog.py VERSION | --actual", file=sys.stderr)
        return 2
    texto = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    notas = seccion(texto, version)
    if notas is None:
        print(f"CHANGELOG.md no tiene una sección para la versión {version}", file=sys.stderr)
        return 1
    sys.stdout.write(notas)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
