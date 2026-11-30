"""Salida de texto en UTF-8, también con la consola de Windows (cp1252).

Los nombres de la paleta y los mensajes llevan tildes ("Unión", "Fechas"): en Windows
una consola o una redirección escriben cp1252 y salen caracteres rotos. Todos los
puntos de entrada del CLI lo arreglan igual, con una sola implementación.
"""
from __future__ import annotations

import sys
from typing import TextIO


def utf8(stream: TextIO | None = None) -> None:
    """Fuerza UTF-8 en `stream` (por omisión `sys.stdout`) si el stream lo permite.

    Un stream ya empaquetado (pytest, un pipe, `tqdm`) no ofrece `reconfigure`: ahí no
    hay nada que arreglar y tampoco es un error.
    """
    reiniciar = getattr(stream if stream is not None else sys.stdout, "reconfigure", None)
    if reiniciar is None:
        return
    reiniciar(encoding="utf-8", errors="replace")


def utf8_stdout() -> None:
    """Deja `stdout` y `stderr` en UTF-8 (lo llaman todos los `main` del CLI)."""
    utf8(sys.stdout)
    utf8(sys.stderr)
