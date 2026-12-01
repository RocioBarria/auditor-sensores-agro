"""Protecciones ante archivos dañinos o malformados."""

import io
import os
import tempfile
import zipfile
from pathlib import Path

MAX_ARCHIVO_MB = 200          # tamaño del archivo
MAX_EXCEL_MB = 250            # tamaño de un Excel ya descomprimido (contra "bombas zip")
MAX_FILAS = 2_000_000
MAX_COLUMNAS = 500
MAX_CELDA = 100_000           # caracteres
MAX_LINEA = 1_000_000


class ArchivoPeligroso(Exception):
    """El archivo supera un límite de seguridad."""


def limpio(texto, largo=120):
    """Texto apto para mostrar: sin caracteres de control (que podrían engañar a."""
    texto = "".join(c if c.isprintable() else " " for c in str(texto))
    return texto if len(texto) <= largo else texto[:largo] + "..."


def controlar_tamano(ruta):
    mb = Path(ruta).stat().st_size / 1e6
    if mb > MAX_ARCHIVO_MB:
        raise ArchivoPeligroso(f"El archivo pesa {mb:.0f} MB y el máximo es {MAX_ARCHIVO_MB} MB.")


def controlar_excel(contenido):
    """Un .xlsx es un zip: se suma cuánto ocupa descomprimido ANTES de abrirlo."""
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
            total = sum(parte.file_size for parte in archivo.infolist())
    except zipfile.BadZipFile:
        raise ArchivoPeligroso("El archivo no corresponde a un libro de Excel válido.") from None
    if total > MAX_EXCEL_MB * 1e6:
        raise ArchivoPeligroso(f"El Excel descomprimido ocupa {total / 1e6:.0f} MB (máximo {MAX_EXCEL_MB} MB).")


def controlar_tabla(filas, columnas):
    if filas > MAX_FILAS:
        raise ArchivoPeligroso(f"La tabla tiene {filas} filas y el máximo es {MAX_FILAS}. Se requiere dividir el archivo.")
    if columnas > MAX_COLUMNAS:
        raise ArchivoPeligroso(f"La tabla tiene {columnas} columnas y el máximo es {MAX_COLUMNAS}.")


# Una celda que empieza así puede ejecutarse como fórmula en Excel.
# Los números con signo (-5, +3.2) no son peligrosos y no se tocan.
FORMULA = r"^\s*(?:[=@\t\r]|[+\-](?![\d.,]))"


def neutralizar_formulas(tabla):
    """Antepone un apóstrofo a las celdas peligrosas. Se usa SOLO en los CSV de salida."""
    tabla = tabla.copy()
    for columna in tabla.columns:
        if tabla[columna].dtype.kind in "ifb":
            continue
        textos = tabla[columna].astype(object)
        peligrosas = textos.map(lambda v: isinstance(v, str)) & textos.astype(str).str.match(FORMULA) & (
            textos.astype(str).str.strip().str.strip("-") != "")
        if peligrosas.any():
            tabla[columna] = textos.where(~peligrosas, "'" + textos.astype(str))
    tabla.columns = ["'" + str(c) if str(c).strip()[:1] in ("=", "@", "+") else c for c in tabla.columns]
    return tabla


def escribir_atomico(ruta, texto):
    """Escribe en un temporal y recién al final reemplaza: nunca deja un archivo a medias."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporal = tempfile.mkstemp(dir=ruta.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            archivo.write(texto)
        os.replace(temporal, ruta)
    except BaseException:
        Path(temporal).unlink(missing_ok=True)
        raise


def subcarpeta_segura(base, nombre):
    """Devuelve base/nombre solo si es una carpeta real DENTRO de base; si no, None."""
    if not nombre:
        return None
    base, destino = Path(base).resolve(), (Path(base) / nombre).resolve()
    return destino if destino.parent == base and destino.is_dir() else None
