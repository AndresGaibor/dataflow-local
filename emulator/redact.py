"""Texto que se puede enseñar: sin el host del tenant, sin URLs y sin nada con pinta de clave.

Los errores del tenant viajan al usuario y al asistente: la CLI de Qlik mete el host y la URL en
su `stderr`, y un mensaje de error no es motivo para publicar el tenant ni la credencial. Todo lo
que se imprime o se devuelve por MCP pasa por aquí.

No es un antivirus de secretos: es la regla del repositorio (ni host, ni clave), aplicada en un
solo sitio para que no dependa de que cada módulo se acuerde. Se redacta lo que parece un dominio
de verdad (`.com`, `.cloud`...), no `salida.csv` ni `1.0.0`.
"""
from __future__ import annotations

import re

_URL = re.compile(r"https?://[^\s'\"<>]+")
# Un dominio necesita su extensión: así no se come nombres de archivo ni versiones.
_DOMINIO = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|cloud|app|dev|ai|co|us|eu|es|uk|de)\b",
                      re.IGNORECASE)
# JWT y cadenas largas con pinta de clave (la API key de Qlik es base64 largo)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)*\b")
_LARGO = re.compile(r"\b[A-Za-z0-9_-]{40,}\b")


def texto(valor: object, limite: int = 400) -> str:
    """El mensaje de un error, listo para enseñar: sin URL, sin host, sin clave, y corto."""
    limpio = _URL.sub("<tenant>", str(valor))
    limpio = _JWT.sub("<clave>", limpio)
    limpio = _LARGO.sub("<valor>", limpio)
    limpio = _DOMINIO.sub("<host>", limpio)
    return limpio[:limite]
