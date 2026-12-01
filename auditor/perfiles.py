"""Perfiles propios: reglas adaptadas a un cultivo, una zona o un equipo de sensores."""

import copy
import json
import math
import re
from datetime import date
from pathlib import Path

from .reglas import CAMPOS_NUMERICOS, ErrorConfig, cargar_config, validar_regla
from .rutas import RUTA_CONFIG, RUTA_PERFILES
from .seguridad import escribir_atomico

NOMBRE_VALIDO = re.compile(r"[^\W_][\w .-]{0,39}")
NOMBRE_VARIABLE = re.compile(r"[^\W\d_][\w-]{0,39}")
CAMPOS_TEXTO = {"unidad", "fuente"}
CAMPOS_REGLA = set(CAMPOS_NUMERICOS) | CAMPOS_TEXTO | {"buscar", "excluir"}
CAMPOS_PERFIL = {"nombre", "descripcion", "autor", "fecha", "catalogo", "variables", "timestamp", "id_sensor"}
MAX_PERFIL = 1_000_000    # bytes


def configuracion_completa(ruta_config=None, carpeta=None):
    """Catálogo base + perfiles propios. Un perfil roto se avisa y no frena la app."""
    config = cargar_config(ruta_config or RUTA_CONFIG)
    config["avisos_perfiles"] = []
    for perfil in config["perfiles"].values():
        perfil["propio"] = False
    carpeta = Path(carpeta or RUTA_PERFILES)
    for ruta in sorted(carpeta.glob("*.json")) if carpeta.is_dir() else []:
        try:
            perfil = leer_perfil(ruta)
            if perfil["nombre"] in config["perfiles"]:
                raise ErrorConfig(f"ya existe un perfil llamado '{perfil['nombre']}'")
            config["perfiles"][perfil["nombre"]] = {**perfil, "propio": True}
        except (ErrorConfig, OSError) as error:
            config["avisos_perfiles"].append(f"{ruta.name}: {error}")
    return config


def leer_perfil(ruta):
    ruta = Path(ruta)
    if ruta.stat().st_size > MAX_PERFIL:
        raise ErrorConfig("el archivo es demasiado grande para ser un perfil")
    try:
        perfil = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise ErrorConfig("no es un archivo JSON válido") from None
    validar_perfil(perfil)
    return perfil


def validar_perfil(perfil):
    """Un perfil puede venir de otra persona: se acepta solo lo que se conoce."""
    if not isinstance(perfil, dict):
        raise ErrorConfig("el perfil no tiene la estructura esperada")
    if extra := set(perfil) - CAMPOS_PERFIL:
        raise ErrorConfig(f"campos desconocidos en el perfil: {sorted(map(str, extra))}")
    nombre = perfil.get("nombre")
    if not isinstance(nombre, str) or not NOMBRE_VALIDO.fullmatch(nombre):
        raise ErrorConfig("el nombre del perfil debe tener hasta 40 letras, números, espacios, puntos o guiones")
    for campo in ("descripcion", "autor", "fecha"):
        valor = perfil.get(campo, "")
        if not isinstance(valor, str) or len(valor) > 500:
            raise ErrorConfig(f"'{campo}' debe ser un texto de hasta 500 caracteres")
    if not isinstance(perfil.get("id_sensor", None), (str, type(None))):
        raise ErrorConfig("'id_sensor' debe ser un texto")
    fecha = perfil.get("timestamp")
    if fecha is not None and not (isinstance(fecha, dict) and all(isinstance(v, str) for v in fecha.values())
                                  and set(fecha) <= {"columna", "hora", "anio", "mes", "dia", "dia_del_anio"}
                                  and ("columna" in fecha or {"anio", "dia_del_anio"} <= set(fecha)
                                       or {"anio", "mes", "dia"} <= set(fecha))):
        raise ErrorConfig("'timestamp' no tiene la estructura esperada")
    for seccion in ("catalogo", "variables"):
        reglas = perfil.get(seccion, {})
        if not isinstance(reglas, dict) or len(reglas) > 500:
            raise ErrorConfig(f"'{seccion}' no tiene la estructura esperada")
        for variable, regla in reglas.items():
            # En 'catalogo' son variables; en 'variables', nombres exactos de columnas.
            if seccion == "catalogo" and not NOMBRE_VARIABLE.fullmatch(variable):
                raise ErrorConfig(f"nombre de variable no válido: '{variable[:60]}'")
            _validar_campos(variable, regla)
            validar_regla(variable, regla)


def _validar_campos(variable, regla):
    if not isinstance(regla, dict):
        raise ErrorConfig(f"la regla de '{variable}' no tiene la estructura esperada")
    if extra := set(regla) - CAMPOS_REGLA:
        raise ErrorConfig(f"campos desconocidos en '{variable}': {sorted(map(str, extra))}")
    for campo in CAMPOS_TEXTO:
        if not isinstance(regla.get(campo, ""), str) or len(regla.get(campo, "")) > 300:
            raise ErrorConfig(f"'{campo}' de '{variable}' debe ser un texto de hasta 300 caracteres")
    for campo in ("buscar", "excluir"):
        lista = regla.get(campo, [])
        if not isinstance(lista, list) or len(lista) > 50 or not all(isinstance(x, str) and 0 < len(x) <= 60 for x in lista):
            raise ErrorConfig(f"'{campo}' de '{variable}' debe ser una lista de palabras")


def ruta_de(nombre, carpeta=None):
    return Path(carpeta or RUTA_PERFILES) / (re.sub(r"[^\w-]+", "_", nombre.lower()) + ".json")


def limpiar(perfil):
    """Solo los campos que se guardan (sin los internos de la app)."""
    return {k: copy.deepcopy(v) for k, v in perfil.items() if k in CAMPOS_PERFIL}


def guardar(perfil, carpeta=None):
    perfil = limpiar(perfil)
    perfil["fecha"] = date.today().isoformat()
    validar_perfil(perfil)
    ruta = ruta_de(perfil["nombre"], carpeta)
    if ruta.exists() and leer_perfil(ruta)["nombre"] != perfil["nombre"]:
        raise ErrorConfig("existe otro perfil con una denominación equivalente")
    escribir_atomico(ruta, json.dumps(perfil, ensure_ascii=False, indent=2, allow_nan=False))
    return ruta


def eliminar(nombre, carpeta=None):
    """No se borra: se renombra a .eliminado, por si hay que recuperarlo."""
    ruta = ruta_de(nombre, carpeta)
    destino, n = ruta.with_suffix(".eliminado"), 2
    while destino.exists():
        destino, n = ruta.with_suffix(f".eliminado{n}"), n + 1
    ruta.rename(destino)


def a_numero_o_nada(texto, campo):
    """Lo que se escribe en un formulario: acepta coma decimal; vacío significa 'no controlar'."""
    texto = texto.strip().replace(",", ".")
    if not texto:
        return None
    try:
        numero = float(texto)
    except ValueError:
        raise ErrorConfig(f"'{campo}' debe ser un número") from None
    if not math.isfinite(numero):
        raise ErrorConfig(f"'{campo}' debe ser un número")
    return int(numero) if numero.is_integer() else numero
