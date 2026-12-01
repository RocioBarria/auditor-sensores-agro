"""Reglas: carga config_reglas.json y decide qué significa cada columna."""

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


class ErrorConfig(Exception):
    """config_reglas.json tiene un problema."""


def cargar_config(ruta):
    try:
        config = json.loads(Path(ruta).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ErrorConfig(f"No se encontró {ruta}") from None
    except json.JSONDecodeError as error:
        raise ErrorConfig(f"config_reglas.json tiene un error en la línea {error.lineno}: {error.msg}") from None

    for seccion in ("general", "columnas", "variables_agro", "perfiles"):
        if seccion not in config:
            raise ErrorConfig(f"Falta la sección '{seccion}' en config_reglas.json")
    for nombre, regla in config["variables_agro"].items():
        validar_regla(nombre, regla)
        if not regla.get("buscar"):
            raise ErrorConfig(f"La variable '{nombre}' no tiene palabras en 'buscar'")
    for perfil in config["perfiles"].values():
        for nombre, regla in perfil.get("variables", {}).items():
            validar_regla(nombre, regla)
    for pedido in config.get("coherencias", []):
        if not isinstance(pedido, dict) or not pedido.get("menor") or not pedido.get("mayor"):
            raise ErrorConfig("Cada coherencia necesita 'menor' y 'mayor'")
    return config


CAMPOS_NUMERICOS = ("min", "max", "min_esperado", "max_esperado", "salto_max", "horas_sin_cambio", "diferencia_vecinos")


def catalogo_de(config, perfil):
    """Catálogo base con los cambios del perfil. Las variables nuevas del perfil se buscan primero."""
    propio = config["perfiles"].get(perfil, {}).get("catalogo", {})
    base = config["variables_agro"]
    nuevas = {v: {"buscar": [], **r} for v, r in propio.items() if v not in base}
    return {**nuevas, **{v: {**r, **propio.get(v, {})} for v, r in base.items()}}


def validar_regla(nombre, regla):
    for clave in CAMPOS_NUMERICOS:
        valor = regla.get(clave)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor)):
            raise ErrorConfig(f"'{clave}' de '{nombre}' debe ser un número o null")
    minimo, maximo = regla.get("min"), regla.get("max")
    if minimo is not None and maximo is not None and minimo > maximo:
        raise ErrorConfig(f"En '{nombre}' el límite inferior supera al superior")
    esperado_min, esperado_max = regla.get("min_esperado"), regla.get("max_esperado")
    if esperado_min is not None and esperado_max is not None and esperado_min > esperado_max:
        raise ErrorConfig(f"En '{nombre}' el límite agronómico inferior supera al superior")
    for esperado in (esperado_min, esperado_max):
        if esperado is not None and ((minimo is not None and esperado < minimo) or (maximo is not None and esperado > maximo)):
            raise ErrorConfig(f"En '{nombre}' el rango agronómico debe estar contenido en el rango físico")
    for clave in ("salto_max", "horas_sin_cambio", "diferencia_vecinos"):
        if regla.get(clave) is not None and regla[clave] <= 0:
            raise ErrorConfig(f"'{clave}' de '{nombre}' debe ser mayor que cero")


def palabras(nombre):
    """'Temperatura Máx. (°C)' -> ['temperatura', 'max', 'c']"""
    texto = re.sub(r"([a-z]{2})([A-Z])", r"\1 \2", str(nombre))
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", texto)


def coincide(nombre, frase):
    """¿Están todas las palabras de la frase en el nombre de la columna?"""
    tokens = palabras(nombre)
    tokens = set(tokens) | {t.rstrip("0123456789") for t in tokens}   # temp1 -> temp
    for buscada in frase.replace("_", " ").lower().split():
        if buscada.endswith("*"):
            if not any(t.startswith(buscada[:-1]) for t in tokens):
                return False
        elif buscada not in tokens:
            return False
    return True


def buscar_variable(nombre, catalogo):
    """Devuelve (nombre de variable, regla) del catálogo, o (None, None)."""
    for variable, regla in catalogo.items():
        if any(coincide(nombre, frase) for frase in regla["buscar"]):
            if set(palabras(nombre)) & set(regla.get("excluir", [])):
                return None, None    # por ejemplo, temperatura en Fahrenheit
            return variable, regla
    return None, None


def buscar_columna(columnas, frases):
    for frase in frases:
        for columna in columnas:
            if coincide(columna, frase):
                return columna
    return None


NUMERO_PUNTO = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
NUMERO_COMA = r"[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+),\d+"


def es_faltante(serie, config):
    codigos = {str(c).upper() for c in config["general"]["valores_faltantes"]}
    textos = serie.astype(str).str.strip().str.upper()
    numericos = {float(c) for c in codigos if re.fullmatch(NUMERO_PUNTO, c)}
    como_numero = pd.to_numeric(textos.str.replace(",", ".", regex=False), errors="coerce")
    return textos.isin(codigos) | como_numero.isin(numericos)    # -999 y -999.0


def a_numero(serie, faltante):
    """Convierte a número respetando la coma decimal. Lo ilegible queda vacío (NaN)."""
    textos = serie.astype(str).str.strip()
    con_punto = textos.str.fullmatch(NUMERO_PUNTO)
    con_coma = textos.str.fullmatch(NUMERO_COMA)
    tiene_punto = con_punto & textos.str.contains(".", regex=False)
    enteros = con_punto & ~tiene_punto
    if con_coma.sum() > tiene_punto.sum():
        validos = con_coma | enteros
        textos = textos.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    else:
        validos = con_punto
    return pd.to_numeric(textos.where(validos & ~faltante), errors="coerce").astype(float)


def _formatos():
    """Pares (forma que debe tener el texto, formato de fecha)."""
    dias = [
        (r"\d{1,2}/\d{1,2}/\d{4}", "%d/%m/%Y"), (r"\d{1,2}/\d{1,2}/\d{4}", "%m/%d/%Y"),
        (r"\d{1,2}-\d{1,2}-\d{4}", "%d-%m-%Y"), (r"\d{1,2}-\d{1,2}-\d{4}", "%m-%d-%Y"),
        (r"\d{1,2}\.\d{1,2}\.\d{4}", "%d.%m.%Y"), (r"\d{4}/\d{1,2}/\d{1,2}", "%Y/%m/%d"),
        (r"\d{4}-\d{1,2}-\d{1,2}", "%Y-%m-%d"),
        (r"\d{1,2}/\d{1,2}/\d{2}", "%d/%m/%y"), (r"\d{1,2}/\d{1,2}/\d{2}", "%m/%d/%y"),
    ]
    horas = [
        ("", ""), (r" \d{1,2}:\d{2}", " %H:%M"), (r" \d{1,2}:\d{2}:\d{2}", " %H:%M:%S"),
        (r" \d{1,2}:\d{2}:\d{2}\.\d+", " %H:%M:%S.%f"),
        (r" \d{1,2}:\d{2} [AaPp][Mm]", " %I:%M %p"), (r" \d{1,2}:\d{2}:\d{2} [AaPp][Mm]", " %I:%M:%S %p"),
    ]
    lista = [(d + h, fd + fh) for d, fd in dias for h, fh in horas]
    lista.append((r"\d{8}", "%Y%m%d"))
    lista.append((r"\d{8}", "%d%m%Y"))
    lista.append((r"\d{10}", "%Y%m%d%H"))
    lista.append((r"\d{12}", "%Y%m%d%H%M"))
    return lista


FORMA_ISO = r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?\s?(?:Z|[+-]\d{2}:?\d{2})?)?"


def _convertir(textos, forma, formato):
    vacio = pd.Series(pd.NaT, index=textos.index, dtype="datetime64[us]")
    sirve = textos.str.fullmatch(forma)
    if not sirve.any():
        return vacio
    elegidos = textos[sirve]
    if formato == "ISO":
        fechas = pd.to_datetime(elegidos, format="ISO8601", errors="coerce", utc=True)
    elif formato in ("s", "ms"):
        numeros = pd.to_numeric(elegidos)
        fechas = pd.to_datetime(numeros, unit=formato, errors="coerce", utc=True)
    else:
        fechas = pd.to_datetime(elegidos, format=formato, errors="coerce", utc=True)
    fechas = fechas.dt.tz_localize(None)
    # Años absurdos indican que el formato elegido no era el correcto.
    fechas = fechas.where((fechas.dt.year >= 1900) & (fechas.dt.year <= 2200))
    vacio.loc[elegidos.index] = fechas.astype("datetime64[us]")
    return vacio


def a_fecha(serie):
    """Detecta el formato de fecha del archivo. Devuelve (fechas, formato, avisos)."""
    textos = serie.astype(str).str.strip()
    avisos = []
    candidatos = [(FORMA_ISO, "ISO")] + _formatos()
    candidatos += [(r"\d{10}(?:\.\d+)?", "s"), (r"\d{13}", "ms")]

    llenos = textos[textos != ""]
    paso = max(1, len(llenos) // 2000)
    muestra = llenos.iloc[::paso]
    puntajes = []
    for forma, formato in candidatos:
        fechas = _convertir(muestra, forma, formato).dropna()
        if len(fechas):
            cambios = fechas.diff().dt.total_seconds()
            desorden = min((cambios < 0).sum(), (cambios > 0).sum())
            puntajes.append((-len(fechas), desorden, forma, formato))
    if not puntajes:
        return pd.Series(pd.NaT, index=serie.index, dtype="datetime64[us]"), None, avisos

    # Más fechas legibles; a igualdad, la que deja el archivo mejor ordenado.
    puntajes.sort(key=lambda p: (p[0], p[1]))
    mejor = puntajes[0]
    empate = [p for p in puntajes[1:] if p[:2] == mejor[:2]]
    if any("%d/%m" in mejor[3] and "%m/%d" in p[3] or "%d-%m" in mejor[3] and "%m-%d" in p[3] for p in empate):
        avisos.append("FECHA AMBIGUA: no es posible distinguir día/mes de mes/día. Se adoptó día/mes.")
    fechas = _convertir(textos, mejor[2], mejor[3])
    if mejor[3] == "ISO" and textos.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True).any():
        if textos.str.contains("T|:", regex=True).any() and textos.str.contains(r":\d{2}.*(?:Z|[+-]\d{2}:?\d{2})$").any():
            avisos.append("Las fechas con zona horaria se expresan en UTC.")
    return fechas, mejor[3], avisos


@dataclass
class Mapeo:
    """Qué papel cumple cada columna del archivo."""
    perfil: str = "General"
    fecha: dict = field(default_factory=dict)      # {"columna": ...} o {"anio":..., ...}
    id_sensor: str | None = None
    tipo: str | None = None                        # formato largo: columna que dice qué se midió
    valor: str | None = None                       # formato largo: columna con el valor
    variables: dict = field(default_factory=dict)  # columna -> (variable, regla) o (None, None)
    fijas: set = field(default_factory=set)        # reglas elegidas a mano o por perfil
    contexto: list = field(default_factory=list)   # columnas que no son mediciones
    avisos: list = field(default_factory=list)
    catalogo: dict = field(default_factory=dict)   # variables conocidas con este perfil


def elegir_perfil(columnas, config):
    for nombre, perfil in config["perfiles"].items():
        necesarias = perfil.get("detectar_si_tiene")
        if necesarias and set(necesarias) <= set(columnas):
            return nombre
    return "General"


def detectar_mapeo(datos, config, perfil=None, ajustes=None):
    """Propone el papel de cada columna."""
    ajustes = ajustes or {}
    columnas = list(datos.columns)
    nombre_perfil = perfil or elegir_perfil(columnas, config)
    if nombre_perfil not in config["perfiles"]:
        raise ErrorConfig(f"No existe el perfil '{nombre_perfil}' en config_reglas.json")
    reglas_perfil = config["perfiles"][nombre_perfil]
    nombres = config["columnas"]
    catalogo = catalogo_de(config, nombre_perfil)
    mapeo = Mapeo(perfil=nombre_perfil, catalogo=catalogo)

    # 1. Fecha
    if "fecha" in ajustes:
        mapeo.fecha = {"columna": ajustes["fecha"]} if ajustes["fecha"] else {}
    elif reglas_perfil.get("timestamp"):
        mapeo.fecha = {k: c for k, c in reglas_perfil["timestamp"].items()}
        faltan = [c for c in mapeo.fecha.values() if c not in columnas]
        if faltan:
            mapeo.avisos.append(f"El perfil esperaba la(s) columna(s) {faltan}: se aplicó la detección automática de la marca temporal.")
            mapeo.fecha = _detectar_fecha(datos, nombres, mapeo.avisos)
    else:
        mapeo.fecha = _detectar_fecha(datos, nombres, mapeo.avisos)
    usadas = set(mapeo.fecha.values())

    # 2. ID del sensor
    if "id_sensor" in ajustes:
        mapeo.id_sensor = ajustes["id_sensor"] or None
    else:
        candidata = reglas_perfil.get("id_sensor") or buscar_columna(
            [c for c in columnas if c not in usadas], nombres["id_sensor"])
        if candidata in columnas:
            distintos = datos[candidata].nunique()
            # Si cada fila tiene un "ID" distinto, identifica registros y no sensores.
            if len(datos) > 20 and distintos > len(datos) / 2:
                mapeo.avisos.append(f"'{candidata}' difiere en casi todos los registros: no se utilizó como identificador de sensor.")
            elif candidata not in reglas_perfil.get("variables", {}) and not _es_medicion(datos[candidata], candidata, config):
                mapeo.id_sensor = candidata
    if mapeo.id_sensor:
        usadas.add(mapeo.id_sensor)

    # 3. Formato largo: una columna dice QUÉ se midió y otra CUÁNTO
    libres = [c for c in columnas if c not in usadas]
    tipo, valor = buscar_columna(libres, nombres["tipo"]), buscar_columna(libres, nombres["valor"])
    if tipo and valor and tipo != valor and valor not in reglas_perfil.get("variables", {}):
        if any(buscar_variable(t, catalogo)[0] for t in datos[tipo].unique()):
            mapeo.tipo, mapeo.valor = tipo, valor
            usadas |= {tipo, valor}

    # 4. Variables medidas
    for columna in columnas:
        if columna in usadas:
            continue
        elegida = ajustes.get("variables", {}).get(columna)
        if elegida == "":      # el usuario pidió no aplicarle reglas
            mapeo.variables[columna] = (None, None)
        elif elegida in catalogo:
            mapeo.variables[columna] = (elegida, catalogo[elegida])
            mapeo.fijas.add(columna)
        elif columna in reglas_perfil.get("variables", {}):
            mapeo.variables[columna] = (columna, reglas_perfil["variables"][columna])
            mapeo.fijas.add(columna)
        else:
            variable, regla = buscar_variable(columna, catalogo)
            es_numerica = _es_medicion(datos[columna], columna, config)
            if variable and (es_numerica or es_faltante(datos[columna], config).all()):
                mapeo.variables[columna] = (variable, regla)
            elif es_numerica and not any(coincide(columna, f) for f in nombres["no_medidas"]):
                mapeo.variables[columna] = (None, None)
            else:
                mapeo.contexto.append(columna)
    return mapeo


def _es_medicion(serie, columna, config):
    """Una columna es numérica si al menos la mitad de sus valores son números."""
    faltante = es_faltante(serie, config)
    if faltante.all():
        return False
    return a_numero(serie, faltante)[~faltante].notna().mean() >= 0.5


def _detectar_fecha(datos, nombres, avisos):
    columnas = list(datos.columns)

    def legible(columna):
        fechas, formato, _ = a_fecha(datos[columna])
        llenas = (datos[columna].astype(str).str.strip() != "").sum()
        return (fechas.notna().sum() >= 0.5 * llenas and llenas > 0), formato

    for frase in nombres["fecha"]:
        for columna in columnas:
            if coincide(columna, frase):
                sirve, formato = legible(columna)
                if sirve:
                    hora = buscar_columna([c for c in columnas if c != columna], nombres["hora"])
                    sin_hora = formato in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%Y/%m/%d",
                                           "%Y-%m-%d", "%Y%m%d", "%d%m%Y", "%d/%m/%y", "%m/%d/%y", "%d.%m.%Y") or (
                        formato == "ISO" and not datos[columna].str.contains(":", regex=False).any())
                    if hora and sin_hora:
                        valores = datos[hora].astype(str).str.strip()
                        if valores.str.fullmatch(r"\d{1,2}(?::\d{2}){0,2}").mean() >= 0.5:
                            return {"columna": columna, "hora": hora}
                    return {"columna": columna}

    # Fecha repartida en varias columnas (año + día del año, o año + mes + día)
    partes = {p: buscar_columna(columnas, nombres[p]) for p in ("anio", "mes", "dia", "dia_del_anio", "hora")}
    if partes["anio"] and partes["dia_del_anio"]:
        return {"anio": partes["anio"], "dia_del_anio": partes["dia_del_anio"]}
    if partes["anio"] and partes["mes"] and partes["dia"]:
        fecha = {k: partes[k] for k in ("anio", "mes", "dia")}
        if partes["hora"]:
            fecha["hora"] = partes["hora"]
        return fecha

    # Sin nombre reconocible: alguna columna que casi siempre parezca una fecha
    for columna in columnas:
        if datos[columna].astype(str).str.contains(r"\d[-/]\d", regex=True).mean() >= 0.9 and legible(columna)[0]:
            avisos.append(f"Se usó '{columna}' como marca temporal según su contenido.")
            return {"columna": columna}
    return {}


def armar_fechas(datos, fecha):
    """Construye una única columna de fechas. Devuelve (fechas, texto original, avisos)."""
    if "columna" in fecha:
        textos = datos[fecha["columna"]].astype(str).str.strip()
        if "hora" in fecha:
            original = textos + " " + datos[fecha["hora"]].astype(str).str.strip()
            fechas, _, avisos = a_fecha(textos)
            return fechas + _horas(datos[fecha["hora"]]), original, avisos
        fechas, _, avisos = a_fecha(textos)
        return fechas, textos, avisos

    partes = {k: datos[c].astype(str).str.strip() for k, c in fecha.items()}
    original = partes["anio"]
    for clave in ("mes", "dia", "dia_del_anio", "hora"):
        if clave in partes:
            original = original + "-" + partes[clave]
    if "dia_del_anio" in partes:
        textos = partes["anio"] + partes["dia_del_anio"].str.zfill(3)
        fechas = pd.to_datetime(textos.where(textos.str.fullmatch(r"\d{7}")), format="%Y%j", errors="coerce")
        # El día 366 solo existe en años bisiestos.
        fechas = fechas.where(fechas.dt.year.astype("Int64").astype(str) == partes["anio"])
    else:
        textos = partes["anio"] + "-" + partes["mes"].str.zfill(2) + "-" + partes["dia"].str.zfill(2)
        fechas = pd.to_datetime(textos.where(textos.str.fullmatch(r"\d{4}-\d{2}-\d{2}")), format="%Y-%m-%d", errors="coerce")
    fechas = fechas.astype("datetime64[us]")
    if "hora" in partes:
        fechas = fechas + _horas(partes["hora"])
    return fechas, original, []


def _horas(serie):
    """'14', '14:30' o '14:30:00' -> duración. Horas imposibles quedan vacías."""
    textos = serie.astype(str).str.strip()
    partes = textos.str.extract(r"^(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?$")
    h, m, s = (pd.to_numeric(partes[i], errors="coerce") for i in range(3))
    m, s = m.fillna(0).where(h.notna()), s.fillna(0).where(h.notna())
    h = h.where((h <= 24) & (m < 60) & (s < 60))
    return pd.to_timedelta(h * 3600 + m * 60 + s, unit="s").astype("timedelta64[us]")
