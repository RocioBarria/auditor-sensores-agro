"""Integridad: lectura en modo solo-lectura y huellas SHA-256."""

import hashlib
from pathlib import Path


def leer_original(ruta):
    """Lee el archivo completo. El modo "rb" (read binary) no permite escribir."""
    with open(ruta, "rb") as archivo:
        return archivo.read()


def sha256_de_bytes(contenido):
    return hashlib.sha256(contenido).hexdigest()


def sha256_de_archivo(ruta):
    """Vuelve a leer el archivo del disco, de a partes, y calcula su huella."""
    huella = hashlib.sha256()
    with open(Path(ruta), "rb") as archivo:
        while parte := archivo.read(1024 * 1024):
            huella.update(parte)
    return huella.hexdigest()
