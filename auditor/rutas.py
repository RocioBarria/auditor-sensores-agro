"""Ubicación de los archivos de la aplicación."""

import sys
from pathlib import Path

# En la versión portable, reglas, perfiles y resultados van junto al programa.
RAIZ = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
RUTA_CONFIG = RAIZ / "config_reglas.json"
RUTA_PERFILES = RAIZ / "perfiles"
RUTA_RESULTADOS = RAIZ / "resultados_auditoria"
