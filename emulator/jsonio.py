"""JSON que entra al programa: la forma se comprueba en un solo sitio.

`json.load` devuelve `Any`, y un `Any` que viaja es un error que aparece lejos de su origen: un
`.dfw` que era una lista reventaba tres funciones despues con un `TypeError` sin contexto. Aqui se
comprueba la forma al entrar y se devuelve ya tipado, con el archivo en el mensaje.
"""
from __future__ import annotations

import json
from typing import Any

Objeto = dict[str, Any]


def objeto(datos: object, origen: str) -> Objeto:
    """`datos` como objeto JSON, o `ValueError` diciendo de donde salio."""
    if not isinstance(datos, dict):
        raise ValueError(f"{origen}: se esperaba un objeto JSON, no {type(datos).__name__}")
    return datos


def read_object(path: str) -> Objeto:
    """Objeto JSON de un archivo, con errores que nombran el archivo."""
    with open(path, encoding="utf-8") as f:
        datos = json.load(f)
    return objeto(datos, path)


def loads_object(texto: str, origen: str) -> Objeto:
    """Objeto JSON de un texto ya leido (la CLI de Qlik, una captura del navegador)."""
    try:
        datos = json.loads(texto)
    except ValueError as err:
        raise ValueError(f"{origen}: JSON invalido ({err})") from err
    return objeto(datos, origen)


def texto(valor: object, origen: str) -> str:
    """Cadena obligatoria dentro de un objeto JSON (un `script`, un id, un nombre)."""
    if not isinstance(valor, str):
        raise ValueError(f"{origen}: se esperaba texto, no {type(valor).__name__}")
    return valor
