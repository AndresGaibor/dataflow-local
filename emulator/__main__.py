"""`python -m emulator`: el mismo CLI que el comando `dfemu`, sin depender del PATH.

En Windows el acceso directo de la instalacion editable a veces no queda en el PATH (y en Git
Bash el `.exe` se ejecuta peor): este punto de entrada deja `python -m emulator ...` funcionando
igual que `dfemu ...`, con el mismo codigo de salida.
"""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
