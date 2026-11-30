# Changelog

Todo lo que cambia de cara a quien usa el paquete se anota aquí. Formato:
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y
[versionado semántico](https://semver.org/lang/es/): `MAYOR.MENOR.PARCHE`.

## [Sin publicar]

## [1.0.0] - 2026-11-28

Primera versión pensada para instalarse y usarse fuera del repositorio.

### Añadido

- **Paquete instalable**: `pip install dfemu-1.0.0-py3-none-any.whl` deja el comando `dfemu`, el
  catálogo `processors.json` y el marcador `py.typed` (tipos publicados).
- **`dfemu doctor [--online]`**: comprueba Python, paquete, CLI de Qlik, contexto, espacio de
  pruebas, flujo base, corpus, escritura en `out/` y sesión de navegador. Separa lo que **falta**
  (código de salida 1) de lo que es un aviso, y nunca imprime la API key, el host del tenant ni ids.
- **Reintentos de lecturas transitorias** en `Bridge`: solo `GET`, solo ante timeout, 429/5xx o los
  códigos medidos (`RELOADS-010`, `GENERIC ABORTED`). Las escrituras **nunca** se reintentan.
  Ajustable con `DFEMU_RETRIES` y `DFEMU_RETRY_BACKOFF`.
- **Release por etiqueta**: `.github/workflows/release.yml` construye sdist+wheel, comprueba que la
  etiqueta coincide con la versión, valida los metadatos, prueba el wheel en un entorno limpio y
  publica el release con las notas del CHANGELOG.
- **Puerta de calidad en CI**: `ruff`, `mypy` y la suite en la matriz 3.11/3.12 × ubuntu/windows,
  más un trabajo que instala el wheel y lo ejecuta. Cobertura con piso (`--min 85`).
- `SECURITY.md` con el modelo de seguridad y cómo reportar un fallo; `docs/OPERACION.md` con
  instalación, variables, códigos de salida, diagnóstico y actualización.

### Cambiado

- La versión vive en un solo sitio, `emulator/_version.py`; `pyproject.toml` la lee de ahí y el
  servidor MCP ya no lleva una copia a mano.
- `dfemu compare`, `dfemu cleanup` y `dfemu pull` devuelven 0 al terminar bien (antes
  devolvían `None`, así que el código de salida se quedaba en 0 aunque hubiera diferencias).

### Corregido

- `dfemu_script_set --path` fallaba con `TypeError` en Python 3.11 y 3.12
  (`Path.read_text(newline=...)` solo existe desde 3.13).
- Un processor sin entrada conectada generaba SQL con un `None` dentro; ahora falla con
  `Unsupported` y el motivo.
- `compare._close` y `runner._write` no contemplaban `None` en los agregados de una columna vacía.
- Nombres de variable que pisaban funciones del módulo en `runner.py` y `script.py`.

### Notas

- 602 pruebas, 85,9 % de cobertura de `emulator/`, `mypy` sin avisos y todo `emulator/` con
  `disallow_untyped_defs`.
- Los `.dfw` de `samples/` son ejemplos desidentificados: no se suben a un tenant.
