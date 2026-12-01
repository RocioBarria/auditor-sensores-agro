"""Ingesta: convierte CSV, XLSX, JSON y TXT/logs en una tabla de TEXTO."""

import ast
import csv
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd

from . import seguridad
from .seguridad import ArchivoPeligroso, limpio

EXTENSIONES = {".csv", ".xls", ".xlsx", ".json", ".txt", ".log"}


class ErrorIngesta(Exception):
    """Problema al leer un archivo, con un mensaje apto para el usuario."""


csv.field_size_limit(seguridad.MAX_CELDA)


@dataclass
class Tabla:
    nombre: str
    datos: pd.DataFrame                # todas las celdas son texto
    numeros_fila: list                 # posición de cada fila en el original
    errores: dict = field(default_factory=dict)     # índice de fila -> motivo
    avisos: list = field(default_factory=list)
    metadatos: list = field(default_factory=list)   # líneas previas a los datos
    id_fijo: str = ""                  # estación o sensor, cuando lo dice una ficha aparte
    ficha: dict = field(default_factory=dict)   # datos de la estación: nombre, latitud, longitud...


def leer_tablas(contenido, ruta):
    """Devuelve una lista de tablas (un Excel puede tener varias hojas)."""
    try:
        return _leer_tablas(contenido, ruta)
    except (ArchivoPeligroso, csv.Error) as error:
        raise ErrorIngesta(f"Archivo rechazado por seguridad o por daño: {limpio(error)}") from error
    except RecursionError:
        raise ErrorIngesta("La estructura del archivo excede la profundidad admitida.") from None


def _leer_tablas(contenido, ruta):
    ruta = Path(ruta)
    extension = ruta.suffix.lower()
    if extension not in EXTENSIONES:
        raise ErrorIngesta(
            f"Formato no soportado: '{extension}'. Se aceptan: {', '.join(sorted(EXTENSIONES))}"
        )
    if not contenido.strip():
        raise ErrorIngesta("El archivo está vacío.")

    # El tipo se decide por el contenido: la extensión puede estar mal puesta.
    if contenido.startswith(b"PK\x03\x04"):
        seguridad.controlar_excel(contenido)
        tablas = _leer_xlsx(contenido, ruta.stem)
    elif contenido.startswith(b"\xd0\xcf\x11\xe0"):
        tablas = _leer_xls(contenido, ruta.stem)
    elif extension == ".xlsx":
        raise ErrorIngesta("El archivo no corresponde a un libro de Excel válido: posible daño o descarga incompleta.")
    else:
        texto, encoding = _decodificar(contenido)
        if re.match(r"\s*<", texto) and re.search(r"<table\b", texto, flags=re.IGNORECASE):
            tablas = _leer_html(texto, ruta.stem)
        elif extension in (".csv", ".xls"):
            tablas = [_leer_delimitado(texto, ruta.stem)]
        elif extension == ".json":
            tablas = _leer_json(texto, ruta.stem)
        else:
            tablas = [_leer_log(texto, ruta.stem)]
        for tabla in tablas:
            tabla.avisos.insert(0, f"Codificación del texto: {encoding}.")

    tablas = [t for t in tablas if len(t.datos)]
    if not tablas:
        raise ErrorIngesta("No se encontraron filas de datos en el archivo.")
    for tabla in tablas:
        seguridad.controlar_tabla(*tabla.datos.shape)
        _avisar_formulas(tabla)
    return tablas


def _decodificar(contenido):
    """Prueba las codificaciones más comunes en Windows y Linux."""
    if contenido[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return contenido.decode("utf-16", errors="replace"), "utf-16"
    try:
        return contenido.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return contenido.decode("cp1252"), "cp1252 (Windows)"
    except UnicodeDecodeError:
        return contenido.decode("latin-1"), "latin-1"


def _nombres_unicos(nombres):
    """Da nombre a las columnas sin título y diferencia las repetidas."""
    usados, resultado = set(), []
    for i, nombre in enumerate(nombres, start=1):
        base = str(nombre).strip() or f"columna_{i}"
        unico, n = base, 2
        while unico in usados:
            unico, n = f"{base}_{n}", n + 1
        usados.add(unico)
        resultado.append(unico)
    return resultado


def _parece_encabezado(celdas):
    """Un encabezado tiene texto; una fila de datos tiene números o fechas."""
    llenas = [c.strip() for c in celdas if c.strip()]
    textos = [c for c in llenas if re.match(r"[^\W\d_]", c) or c.startswith("_")]
    return len(textos) * 2 >= len(llenas) and len(textos) > 0


def _avisar_formulas(tabla):
    """Celdas que Excel ejecutaría como fórmula (riesgo conocido en ciberdefensa)."""
    cantidad = 0
    for columna in tabla.datos.columns:
        serie = tabla.datos[columna].astype(str).str.strip()
        cantidad += int((serie.str.match(seguridad.FORMULA) & (serie.str.strip("-") != "")).sum())
    if cantidad:
        tabla.avisos.append(
            f"SEGURIDAD: {cantidad} celda(s) con prefijo de fórmula (=, @, + o -). "
            "En los CSV de resultados se neutralizan con un apóstrofo para impedir su ejecución."
        )


def _armar_tabla(nombre, filas, ancho, avisos, metadatos):
    """filas: lista de (número de fila original, lista de celdas)."""
    seguridad.controlar_tabla(len(filas), ancho)
    inicio = 0
    for i, (_, celdas) in enumerate(filas):
        if len(celdas) == ancho:
            inicio = i
            break
    metadatos = metadatos + [" ".join(c).strip() for _, c in filas[:inicio]]
    filas = filas[inicio:]
    if inicio:
        avisos.append(f"Se guardaron {inicio} línea(s) previas al encabezado como metadatos.")

    if _parece_encabezado(filas[0][1]):
        columnas = _nombres_unicos(filas[0][1])
        filas = filas[1:]
    else:
        columnas = [f"columna_{i + 1}" for i in range(ancho)]
        avisos.append("El archivo no tiene encabezado: se asignó numeración a las columnas.")

    errores, cuerpo, numeros, extras = {}, [], [], []
    for i, (numero, celdas) in enumerate(filas):
        sobrante = celdas[ancho:]
        if len(celdas) < ancho:
            errores[i] = f"registro con {len(celdas)} campos; se esperaban {ancho}"
            celdas = celdas + [""] * (ancho - len(celdas))
        elif any(c.strip() for c in sobrante):
            errores[i] = f"registro con {len(celdas)} campos; se esperaban {ancho}"
        extras.append(" | ".join(sobrante) if any(c.strip() for c in sobrante) else "")
        cuerpo.append(celdas[:ancho])
        numeros.append(numero)

    datos = pd.DataFrame(cuerpo, columns=columnas, dtype=object)
    if any(extras):  # nada se descarta: lo que sobra queda en su propia columna
        datos[_nombres_unicos(columnas + ["campos_extra"])[-1]] = extras
    return Tabla(nombre, datos, numeros, errores, avisos, metadatos)


def _leer_delimitado(texto, nombre):
    avisos, metadatos, desplazamiento, ficha = [], [], 0, {}

    # NASA POWER separa sus metadatos con esta marca.
    marca = re.search(r"^-END HEADER-.*$\r?\n?", texto, flags=re.MULTILINE)
    if marca:
        previo = texto[: marca.end()]
        metadatos = [l for l in previo.splitlines() if l.strip()]
        desplazamiento = len(previo.splitlines())
        texto = texto[marca.end():]
        avisos.append(f"Encabezado NASA POWER detectado ({desplazamiento} líneas).")
        ficha = {}
        ubicacion = re.search(r"latitude\s+(-?[\d.]+)\s+longitude\s+(-?[\d.]+)", previo)
        if ubicacion:
            ficha = {"Latitud": ubicacion.group(1), "Longitud": ubicacion.group(2)}
        elevacion = re.search(r"elevation[^=\n]*=\s*(-?[\d.]+)\s*meters", previo)
        if elevacion:
            ficha["Altitud"] = elevacion.group(1)

    separador, ancho = _detectar_separador(texto)
    if separador is None:
        filas = [(i, [l]) for i, l in enumerate(texto.splitlines(), 1) if l.strip()]
        ancho = 1
        avisos.append("Separador no detectado: se procesó como columna única.")
    else:
        filas, vacias = _partir(texto, separador)
        avisos.append(f"Separador detectado: {'tabulación' if separador == chr(9) else repr(separador)}.")
        if vacias:
            avisos.append(f"{vacias} línea(s) en blanco, no consideradas registros.")
    if not filas:
        raise ErrorIngesta("No se encontraron filas de datos en el archivo.")
    filas = [(n + desplazamiento, c) for n, c in filas]
    tabla = _armar_tabla(nombre, filas, ancho, avisos, metadatos)
    tabla.ficha = ficha
    return tabla


def _partir(texto, separador):
    """Separa el texto en celdas conservando el número de línea."""
    def leer(modo):
        lector = csv.reader(io.StringIO(texto, newline=""), delimiter=separador, quoting=modo)
        return [(lector.line_num, celdas) for celdas in lector]

    try:
        filas = leer(csv.QUOTE_MINIMAL)
        roto = any("\n" in c for _, celdas in filas for c in celdas)
    except csv.Error:
        roto = True
    if roto:  # una comilla sin cerrar puede "tragarse" varias filas en una
        filas = leer(csv.QUOTE_NONE)
    llenas = [(n, c) for n, c in filas if any(x.strip() for x in c)]
    # Una fila de puros separadores (";;;") sí es un registro: llegó sin datos.
    sin_datos = [(n, c) for n, c in filas if len(c) > 1 and not any(x.strip() for x in c)]
    vacias = len(filas) - len(llenas) - len(sin_datos)
    return sorted(llenas + sin_datos, key=lambda f: f[0]), vacias


def _detectar_separador(texto):
    """Elige el separador que parte más líneas en la misma cantidad de campos."""
    muestra = [l for l in texto.splitlines()[:2000] if l.strip()]
    mejor, mejor_puntaje = (None, 1), (0, 0)
    for separador in (";", "\t", "|", ","):
        anchos = Counter(
            len(c) for c in csv.reader(muestra, delimiter=separador, quoting=csv.QUOTE_MINIMAL)
        )
        anchos.pop(1, None)
        if not anchos:
            continue
        ancho, veces = anchos.most_common(1)[0]
        if (veces, ancho) > mejor_puntaje:
            mejor, mejor_puntaje = (separador, ancho), (veces, ancho)
    return mejor


def _leer_xlsx(contenido, nombre):
    """Excel moderno (.xlsx)."""
    from openpyxl import load_workbook

    try:
        libro = load_workbook(io.BytesIO(contenido), data_only=True)
    except Exception as error:
        raise ErrorIngesta(f"No fue posible abrir el libro de Excel: {limpio(error)}") from error
    return _tablas_de_hojas(nombre, [(h.title, h.iter_rows(values_only=True)) for h in libro.worksheets])


def _leer_xls(contenido, nombre):
    """Excel 97-2003 (.xls). Lee solo los valores: no ejecuta macros."""
    import xlrd

    def valor(libro, celda):
        if celda.ctype == xlrd.XL_CELL_DATE:
            try:
                return xlrd.xldate_as_datetime(celda.value, libro.datemode)
            except (ValueError, OverflowError):
                return celda.value
        if celda.ctype == xlrd.XL_CELL_NUMBER:    # .xls guarda 25 como 25.0
            return int(celda.value) if celda.value.is_integer() else celda.value
        if celda.ctype == xlrd.XL_CELL_BOOLEAN:
            return bool(celda.value)
        if celda.ctype == xlrd.XL_CELL_ERROR:
            return xlrd.error_text_from_code.get(celda.value, "#ERROR")
        return celda.value

    try:
        # logfile propio: en la versión portable no hay consola donde escribir.
        libro = xlrd.open_workbook(file_contents=contenido, logfile=io.StringIO())
        hojas = [(h.name, [[valor(libro, c) for c in h.row(i)] for i in range(h.nrows)]) for h in libro.sheets()]
    except Exception as error:    # un .xls dañado puede fallar de muchas maneras
        raise ErrorIngesta(f"No fue posible abrir el libro de Excel: {limpio(error)}") from error
    return _tablas_de_hojas(nombre, hojas)


class _LectorHTML(HTMLParser):
    """Extrae las celdas de las tablas. No interpreta scripts, estilos ni enlaces."""

    def __init__(self):
        super().__init__()
        self.tablas, self.celda = [], None

    def handle_starttag(self, etiqueta, atributos):
        if etiqueta == "table":
            self.tablas.append([])
        elif etiqueta == "tr" and self.tablas:
            self._cerrar_celda()
            self.tablas[-1].append([])
        elif etiqueta in ("td", "th") and self.tablas and self.tablas[-1]:
            self._cerrar_celda()
            self.celda = []

    def handle_endtag(self, etiqueta):
        if etiqueta in ("td", "th", "tr", "table"):
            self._cerrar_celda()

    def handle_data(self, texto):
        if self.celda is not None:
            self.celda.append(texto)

    def _cerrar_celda(self):
        if self.celda is not None:
            self.tablas[-1][-1].append(" ".join("".join(self.celda).split()))
            self.celda = None


def _leer_html(texto, nombre):
    """Muchos sitios entregan una tabla HTML con extensión .xls."""
    lector = _LectorHTML()
    lector.feed(texto)
    lector.close()
    return _tablas_de_hojas(nombre, [(f"tabla {n}", filas) for n, filas in enumerate(lector.tablas, 1)])


def _tablas_de_hojas(nombre, hojas):
    """hojas: lista de (nombre de la hoja, filas de valores)."""
    tablas = []
    for titulo_hoja, valores in hojas:
        filas = []
        for numero, celdas in enumerate(valores, start=1):
            textos = [_a_texto(c) for c in celdas]
            if any(t.strip() for t in textos):
                filas.append((numero, textos))
        if not filas:
            continue
        # Las filas de título suelen tener una sola celda llena: son metadatos.
        llenas = [sum(bool(t.strip()) for t in f) for _, f in filas]
        tipico = Counter(llenas).most_common(1)[0][0]
        inicio = next(i for i, n in enumerate(llenas) if n >= tipico)
        metadatos = [" ".join(t for t in f if t) for _, f in filas[:inicio]]
        filas = filas[inicio:]
        titulo = nombre if len(hojas) == 1 else f"{nombre}_{titulo_hoja}"
        tablas.append(_armar_tabla(titulo, filas, len(filas[0][1]), [f"Hoja: {titulo_hoja}."], metadatos))

    # Una hoja de una o dos filas se toma como ficha de la estación.
    fichas = [t for t in tablas if len(t.datos) <= 2]
    if fichas and len(fichas) < len(tablas):
        tablas = [t for t in tablas if len(t.datos) > 2]
        for ficha in fichas:
            lineas = [f"{limpio(ficha.nombre, 60)}: " + "; ".join(f"{c} = {v}" for c, v in fila.items() if str(v).strip())
                      for _, fila in ficha.datos.iterrows()]
            identificadores = [v for c, v in ficha.datos.iloc[0].items() if len(ficha.datos) == 1 and str(v).strip()
                               and re.fullmatch(r"(id|codigo|código)([ _](interno|estaci[oó]n|sensor|station))?", str(c).strip(), re.IGNORECASE)]
            for tabla in tablas:
                tabla.id_fijo = tabla.id_fijo or (str(identificadores[0]).strip() if identificadores else "")
                if len(ficha.datos) == 1:
                    tabla.ficha = {str(c): str(v) for c, v in ficha.datos.iloc[0].items() if str(v).strip()}
                tabla.metadatos += lineas
                tabla.avisos.append(f"La hoja '{limpio(ficha.nombre, 60)}' se incorporó como ficha de metadatos (véase el final del informe).")
    return tablas


def _a_texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if hasattr(valor, "isoformat"):      # fechas y horas
        return valor.isoformat(sep=" ") if hasattr(valor, "hour") and hasattr(valor, "year") else valor.isoformat()
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False)
    return str(valor)


def _cargar_json(texto):
    # parse_float/parse_int = str conserva el número exactamente como se escribió.
    return json.loads(texto, parse_float=str, parse_int=str, parse_constant=str)


def _leer_json(texto, nombre):
    try:
        raiz = _cargar_json(texto)
    except (json.JSONDecodeError, RecursionError):
        if "{" not in texto:
            raise ErrorIngesta("El archivo no contiene JSON válido.") from None
        tabla = _leer_log(texto, nombre)   # puede ser un JSON por línea
        if len(tabla.errores) == len(tabla.datos):
            raise ErrorIngesta("El archivo no contiene JSON válido.") from None
        return [tabla]

    encontradas = _buscar_registros(raiz, nombre)
    if not encontradas and isinstance(raiz, dict):
        encontradas = [(nombre, [raiz])]   # una única lectura
    return [_tabla_de_registros(n, r) for n, r in encontradas]


def _buscar_registros(objeto, nombre, nivel=0):
    """Encuentra dónde están las lecturas dentro de un JSON."""
    if nivel > 4:
        return []
    if isinstance(objeto, list):
        if any(isinstance(x, (dict, list)) for x in objeto):
            return [(nombre, objeto)]
        return []
    if not isinstance(objeto, dict):
        return []

    # NASA POWER: {"parameter": {"T2M": {"20240701": 9.1, ...}, ...}}
    parametros = objeto.get("parameter")
    if isinstance(parametros, dict) and parametros and all(isinstance(v, dict) for v in parametros.values()):
        fechas = list(dict.fromkeys(f for v in parametros.values() for f in v))
        return [(nombre, [{"fecha": f, **{p: v.get(f, "") for p, v in parametros.items()}} for f in fechas])]

    # Open-Meteo y similares: {"hourly": {"time": [...], "temperature_2m": [...]}}
    listas = {k: v for k, v in objeto.items() if isinstance(v, list)}
    if len(listas) >= 2 and len({len(v) for v in listas.values()}) == 1:
        if not any(isinstance(x, (dict, list)) for v in listas.values() for x in v):
            return [(nombre, [dict(zip(listas, fila)) for fila in zip(*listas.values())])]

    resultado = []
    for clave, valor in objeto.items():
        resultado += _buscar_registros(valor, f"{nombre}_{clave}", nivel + 1)
    return resultado


def _aplanar(registro, prefijo=""):
    """{"a": {"b": 1}} -> {"a.b": "1"}"""
    plano = {}
    for clave, valor in registro.items():
        if isinstance(valor, dict):
            plano.update(_aplanar(valor, f"{prefijo}{clave}."))
        else:
            plano[f"{prefijo}{clave}"] = _a_texto(valor)
    return plano


def _tabla_de_registros(nombre, registros, numeros=None, errores=None, avisos=None):
    errores = dict(errores or {})
    filas = []
    for i, registro in enumerate(registros):
        if isinstance(registro, dict):
            filas.append(_aplanar(registro))
        elif isinstance(registro, list):
            filas.append({f"columna_{j + 1}": _a_texto(v) for j, v in enumerate(registro)})
        else:
            filas.append({"contenido_original": _a_texto(registro)})
            errores[i] = "el registro no tiene la estructura esperada"
    columnas = list(dict.fromkeys(c for f in filas for c in f))
    datos = pd.DataFrame([[f.get(c, "") for c in columnas] for f in filas], columns=columnas, dtype=object)
    return Tabla(nombre, datos, numeros or list(range(1, len(filas) + 1)), errores, avisos or [])


FECHA_EN_LINEA = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?")
CLAVE_VALOR = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*[=:]\s*\"?([+-]?\d+(?:[.,]\d+)?|[A-Za-z][\w-]*)")


def _leer_log(texto, nombre):
    """Detecta si cada línea trae un JSON, pares clave=valor o columnas."""
    lineas = [(i, l.strip()) for i, l in enumerate(texto.splitlines(), 1) if l.strip()]
    if not lineas:
        raise ErrorIngesta("No se encontraron filas de datos en el archivo.")
    if max(len(l) for _, l in lineas) > seguridad.MAX_LINEA:
        raise ArchivoPeligroso("longitud de línea superior a la admitida")

    con_llave = sum("{" in l for _, l in lineas)
    if con_llave and con_llave >= 0.2 * len(lineas):
        return _leer_lineas_json(lineas, nombre)

    separador, ancho = _detectar_separador(texto)
    con_clave = sum(bool(re.search(r"[A-Za-z_]\w*\s*[=:]\s*[+-]?\d", l)) for _, l in lineas)
    if con_clave >= 0.5 * len(lineas):
        return _leer_clave_valor(lineas, nombre)
    if separador:
        return _leer_delimitado(texto, nombre)

    # Último recurso: columnas separadas por espacios.
    filas = [(i, l.split()) for i, l in lineas]
    ancho = Counter(len(c) for _, c in filas).most_common(1)[0][0]
    if _parece_encabezado(filas[0][1]) and len(filas[0][1]) > 1:
        # Con encabezado, la última columna puede ser un nombre con espacios.
        ancho = len(filas[0][1])
        filas = [(i, l.split(maxsplit=ancho - 1)) for i, l in lineas]
    return _armar_tabla(nombre, filas, ancho, ["Columnas separadas por espacios."], [])


def _leer_lineas_json(lineas, nombre):
    registros, numeros, errores, ignoradas = [], [], {}, []
    for numero, linea in lineas:
        if "{" not in linea and "}" not in linea:
            ignoradas.append(f"línea {numero}: {linea[:120]}")
            continue
        inicio, fin = max(linea.find("{"), 0), linea.rfind("}") + 1
        trozo = linea[inicio:fin] if fin > inicio else linea[inicio:]
        registro = None
        try:
            registro = _cargar_json(trozo)
        except (json.JSONDecodeError, RecursionError):
            try:  # Python imprime los diccionarios con comillas simples
                # literal_eval solo lee datos, no ejecuta código.
                registro = ast.literal_eval(trozo) if len(trozo) < seguridad.MAX_CELDA else None
            except (ValueError, SyntaxError, MemoryError, RecursionError):
                pass
        if not isinstance(registro, dict):
            errores[len(registros)] = "mensaje truncado o corrupto"
            registro = {"contenido_original": linea}
        registros.append(registro)
        numeros.append(numero)

    tabla = _tabla_de_registros(nombre, registros, numeros, errores)
    if ignoradas:
        tabla.avisos.append(f"{len(ignoradas)} línea(s) sin lecturas (mensajes de estado).")
        tabla.metadatos = ignoradas[:50]
    return tabla


def _leer_clave_valor(lineas, nombre):
    registros, numeros, ignoradas = [], [], []
    for numero, linea in lineas:
        fecha = FECHA_EN_LINEA.search(linea)
        resto = linea.replace(fecha.group(), " ") if fecha else linea
        pares = dict(CLAVE_VALOR.findall(resto))
        if not pares:
            ignoradas.append(f"línea {numero}: {linea[:120]}")
            continue
        if fecha:
            pares = {"timestamp": fecha.group(), **pares}
        registros.append(pares)
        numeros.append(numero)
    tabla = _tabla_de_registros(nombre, registros, numeros)
    if ignoradas:
        tabla.avisos.append(f"{len(ignoradas)} línea(s) sin lecturas.")
        tabla.metadatos = ignoradas[:50]
    return tabla
