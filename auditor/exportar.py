"""Exportación para herramientas de análisis (Power BI, Excel, Power Query)."""

import csv
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import consultas, integridad
from .clasificador import CALIDAD, EXPLICACIONES, NOMBRE_CALIDAD, NOMBRE_CATEGORIA
from .reglas import palabras
from .rutas import RUTA_RESULTADOS
from .salidas import MANIFIESTO
from .seguridad import neutralizar_formulas, subcarpeta_segura

MAX_FILAS_EXCEL = 1_048_575
APTOS = ("APTO", "APTO_PARCIAL")
COLUMNAS_AUDITORIA = ("numero_fila", "timestamp", "id_sensor", "categoria", "calidad", "motivo")
NOMBRES_SALIDA = {"numero_fila": "fila_origen", "timestamp": "marca_temporal", "id_sensor": "id_sensor",
                  "categoria": "categoria_hallazgo", "calidad": "aptitud", "motivo": "motivo"}


class ErrorExportacion(Exception):
    """La exportación no se pudo realizar, con un mensaje para el usuario."""


def _auditoria(id_ejecucion):
    ejecucion = consultas.ejecucion_de(id_ejecucion)
    if not ejecucion:
        raise ErrorExportacion("La auditoría no existe en la base de datos.")
    carpeta = subcarpeta_segura(RUTA_RESULTADOS, ejecucion.get("carpeta"))
    if not carpeta:
        raise ErrorExportacion("La carpeta de resultados de la auditoría no está disponible.")
    return ejecucion, carpeta


def _verificado(carpeta, nombre):
    """Lee un archivo de la auditoría solo si coincide con su huella del manifiesto."""
    ruta = carpeta / nombre
    manifiesto = carpeta / MANIFIESTO
    if manifiesto.exists():
        huellas = dict(reversed(l.split("  ", 1)) for l in manifiesto.read_text(encoding="utf-8").splitlines()
                       if l and not l.startswith("#") and "  " in l)
        if nombre in huellas and integridad.sha256_de_archivo(ruta) != huellas[nombre]:
            raise ErrorExportacion(f"El archivo {nombre} fue modificado después de la auditoría. Se requiere reprocesar el original.")
    return ruta


def _reglas(carpeta):
    try:
        return json.loads(_verificado(carpeta, "reglas_usadas.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def hechos(id_ejecucion, imputar=False, max_huecos=3):
    """Una fila por medición, con la calidad final (respetando los dictámenes) y valores saneados."""
    ejecucion, carpeta = _auditoria(id_ejecucion)
    datos = pd.DataFrame(consultas._consultar(
        "SELECT l.id_lectura, l.numero_fila AS fila_origen, l.timestamp AS marca_temporal, l.id_sensor, "
        "l.categoria AS categoria_registro, l.calidad AS aptitud_registro, m.variable, m.valor_original, m.valor_numerico, "
        "m.categoria AS categoria_hallazgo, m.calidad AS aptitud, m.motivo, d.decision AS dictamen "
        "FROM mediciones_auditadas m JOIN lecturas_auditadas l USING (id_lectura) " + consultas.ULTIMA_DECISION +
        "WHERE l.id_ejecucion = ? ORDER BY m.id_medicion", (id_ejecucion,)))
    if datos.empty:
        raise ErrorExportacion("La auditoría no contiene mediciones para exportar.")

    # El dictamen del especialista prevalece sobre la clasificación automática.
    final = datos["aptitud"].copy()
    final[(datos["dictamen"] == "EVENTO_REAL") & (datos["aptitud"] == "REVISAR")] = "APTO"
    final[datos["dictamen"] == "PROBLEMA_CONFIRMADO"] = "NO_APTO"
    datos["aptitud_final"] = final
    datos["valor_validado"] = datos["valor_numerico"].where(final == "APTO")

    datos["valor_imputado"] = datos["valor_validado"]
    datos["imputado"] = 0
    datos["metodo_imputacion"] = ""
    if imputar:
        continuas = {c for c, info in _reglas(carpeta).get("reglas_por_columna", {}).items()
                     if (info.get("regla") or {}).get("salto_max") is not None}
        _imputar(datos, continuas, max_huecos)

    datos.insert(0, "id_auditoria", id_ejecucion)
    datos["fecha"] = datos["marca_temporal"].str[:10]
    datos["denominacion_hallazgo"] = datos["categoria_hallazgo"].map(NOMBRE_CATEGORIA)
    return datos.drop(columns=["id_lectura"]), ejecucion, carpeta


def _imputar(datos, continuas, max_huecos):
    """Interpolación lineal en el tiempo, solo en huecos internos cortos y en variables continuas."""
    tiempo = pd.to_datetime(datos["marca_temporal"], errors="coerce")
    for (_, variable), g in datos[tiempo.notna()].groupby(["id_sensor", "variable"], sort=False):
        if variable not in continuas:
            continue
        g = g.assign(_t=tiempo[g.index]).sort_values("_t", kind="stable")
        valido = g["valor_validado"].notna().to_numpy()
        if valido.sum() < 2:
            continue
        racha = (valido != np.roll(valido, 1)).cumsum()
        racha[0] = 1
        largo = pd.Series(racha).map(pd.Series(racha).value_counts()).to_numpy()
        primero, ultimo = np.argmax(valido), len(valido) - 1 - np.argmax(valido[::-1])
        posicion = np.arange(len(valido))
        candidatos = ~valido & (largo <= max_huecos) & (posicion > primero) & (posicion < ultimo)
        if not candidatos.any():
            continue
        segundos = (g["_t"] - g["_t"].min()).dt.total_seconds().to_numpy()
        valores = g["valor_validado"].to_numpy()
        estimados = np.interp(segundos[candidatos], segundos[valido], valores[valido])
        indices = g.index[candidatos]
        datos.loc[indices, "valor_imputado"] = np.round(estimados, 4)
        datos.loc[indices, "imputado"] = 1
        datos.loc[indices, "metodo_imputacion"] = f"interpolación lineal temporal (huecos de hasta {max_huecos} lecturas)"


CLAVES_FICHA = {
    "latitud": ("latitud", "latitude", "lat"), "longitud": ("longitud", "longitude", "lon", "long", "lng"),
    "altitud": ("altitud", "altura", "elevacion", "elevation", "alt", "msnm"), "nombre": ("nombre", "name", "station", "estacion"),
    "localidad": ("localidad", "ciudad", "city", "municipio"), "provincia": ("provincia", "state", "estado", "region"),
}


def normalizar_ficha(ficha):
    """Lleva las claves de una ficha de estación a nombres estándar (latitud, longitud, altitud...)."""
    salida = {}
    for clave, valor in ficha.items():
        tokens = palabras(clave)
        estandar = next((k for k, opciones in CLAVES_FICHA.items() if tokens and tokens[0] in opciones), None)
        nombre = estandar or "_".join(tokens) or "dato"
        if estandar in ("latitud", "longitud", "altitud"):
            numero = pd.to_numeric(str(valor).replace(",", "."), errors="coerce")
            valor = None if pd.isna(numero) else float(numero)
        salida.setdefault(nombre, valor)
    return salida


def _fichas_del_informe(carpeta):
    """Auditorías anteriores: la ficha solo quedó escrita en el informe."""
    try:
        texto = (carpeta / "reporte.md").read_text(encoding="utf-8")
    except OSError:
        return {}
    fichas = {}
    bloque = texto.split("## Metadatos del archivo", 1)[-1] if "## Metadatos del archivo" in texto else ""
    for linea in bloque.splitlines():
        if " = " in linea and ":" in linea:
            pares = dict(p.split(" = ", 1) for p in linea.split(":", 1)[1].split("; ") if " = " in p)
            fichas[pares.get("Id Interno", pares.get("ID", ""))] = pares
    return fichas


def dim_sensores(id_ejecucion, sensores, carpeta):
    fichas = {}
    for fila in consultas._consultar("SELECT id_sensor, clave, valor FROM metadatos_fuente WHERE id_ejecucion = ?", (id_ejecucion,)):
        fichas.setdefault(fila["id_sensor"] or "", {})[fila["clave"]] = fila["valor"]
    if not fichas:
        fichas = _fichas_del_informe(carpeta)
    filas = []
    for sensor in sensores:
        ficha = fichas.get(sensor) or (next(iter(fichas.values())) if len(fichas) == 1 and len(sensores) == 1 else {})
        filas.append({"id_sensor": sensor, **normalizar_ficha(ficha)})
    tabla = pd.DataFrame(filas)
    for columna in ("nombre", "localidad", "provincia", "latitud", "longitud", "altitud"):
        if columna not in tabla:
            tabla[columna] = None
    principales = ["id_sensor", "nombre", "localidad", "provincia", "latitud", "longitud", "altitud"]
    return tabla[principales + [c for c in tabla.columns if c not in principales]]


def dim_variables(datos, carpeta):
    reglas = _reglas(carpeta).get("reglas_por_columna", {})
    filas = []
    for variable in datos["variable"].unique():
        info = reglas.get(variable, {})
        regla = info.get("regla") or {}
        filas.append({"variable": variable, "variable_catalogo": info.get("variable"), "unidad": regla.get("unidad"),
                      "limite_fisico_inferior": regla.get("min"), "limite_fisico_superior": regla.get("max"),
                      "limite_agronomico_inferior": regla.get("min_esperado"), "limite_agronomico_superior": regla.get("max_esperado"),
                      "variacion_maxima": regla.get("salto_max"), "persistencia_maxima_horas": regla.get("horas_sin_cambio"),
                      "referencia_tecnica": regla.get("fuente"), "continua": int(regla.get("salto_max") is not None)})
    return pd.DataFrame(filas)


def dim_categorias():
    return pd.DataFrame([{"categoria_hallazgo": c, "denominacion": NOMBRE_CATEGORIA[c], "aptitud": CALIDAD[c],
                          "denominacion_aptitud": NOMBRE_CALIDAD[CALIDAD[c]], "descripcion": EXPLICACIONES[c][0],
                          "accion_recomendada": EXPLICACIONES[c][2]} for c in NOMBRE_CATEGORIA])


def _dataset_ancho(id_ejecucion, solo_aptos, imputar, max_huecos):
    ejecucion, carpeta = _auditoria(id_ejecucion)
    archivo = next(carpeta.glob("*_auditado.csv"), None)
    if archivo is None:
        raise ErrorExportacion("El archivo auditado no está disponible en la carpeta de resultados.")
    tabla = pd.read_csv(_verificado(carpeta, archivo.name), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    # Las columnas de auditoría son las últimas: se identifican por su sufijo (audit_, reaudit_...).
    renombres = {}
    for columna in tabla.columns:
        for clave in COLUMNAS_AUDITORIA:
            if re.fullmatch(rf"(re)*audit_{clave}", columna):
                renombres[columna] = NOMBRES_SALIDA[clave]
    tabla = tabla.rename(columns=renombres)
    lecturas = pd.DataFrame(consultas._consultar(
        "SELECT l.id_lectura, l.calidad, d.decision FROM lecturas_auditadas l " + consultas.ULTIMA_DECISION +
        "WHERE l.id_ejecucion = ? ORDER BY l.id_lectura", (id_ejecucion,)))
    if len(lecturas) != len(tabla):
        raise ErrorExportacion("El archivo auditado no coincide con la base de datos.")
    final = lecturas["calidad"].copy()
    final[(lecturas["decision"] == "EVENTO_REAL") & (lecturas["calidad"] == "REVISAR")] = "APTO"
    final[lecturas["decision"] == "PROBLEMA_CONFIRMADO"] = "NO_APTO"
    tabla["dictamen"] = lecturas["decision"].fillna("").to_numpy()
    tabla["aptitud_final"] = final.to_numpy()
    tabla["denominacion_hallazgo"] = tabla["categoria_hallazgo"].map(NOMBRE_CATEGORIA).fillna("")
    tabla.insert(0, "id_auditoria", id_ejecucion)
    tabla["hash_origen"] = ejecucion["sha256_inicial"]

    if solo_aptos:
        medidas, _, _ = hechos(id_ejecucion, imputar, max_huecos)
        # Valores normalizados: número con punto decimal; lo no apto queda vacío (no "-999" ni texto).
        columna_valor = "valor_imputado" if imputar else "valor_validado"
        posicion = medidas.groupby("fila_origen", sort=False).ngroup()
        for variable, g in medidas.groupby("variable", sort=False):
            if variable in tabla.columns:
                # Una variable sin reglas no es inválida: se conserva su valor (normalizado), sin depurar.
                valores = g[columna_valor].where(g["aptitud_final"] != "SIN_EVALUAR", g["valor_numerico"])
                tabla[variable] = ""
                tabla.loc[posicion[g.index].to_numpy(), variable] = [("" if pd.isna(v) else f"{v:g}") for v in valores]
        tabla = tabla[tabla["aptitud_final"].isin(APTOS)]
    return tabla, ejecucion, carpeta


def _escribir_csv(tabla, ruta):
    neutralizar_formulas(tabla).to_csv(ruta, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)


def _escribir_excel(hojas, ruta):
    for nombre, tabla in hojas.items():
        if len(tabla) > MAX_FILAS_EXCEL:
            raise ErrorExportacion(f"La tabla «{nombre}» tiene {len(tabla)} filas y Excel admite {MAX_FILAS_EXCEL}. Se recomienda el formato CSV.")
    with pd.ExcelWriter(ruta, engine="openpyxl") as libro:
        for nombre, tabla in hojas.items():
            neutralizar_formulas(tabla).to_excel(libro, sheet_name=nombre[:31], index=False)


DICCIONARIO = """# Diccionario de datos: auditoría n.º {id}

Archivo auditado: {archivo}
SHA-256 del original: {hash}
Perfil de reglas: {perfil}
Generado: {fecha}

## Modelo para Power BI

Relaciones (uno a varios):

- dim_sensores[id_sensor] → hechos_mediciones[id_sensor]
- dim_variables[variable] → hechos_mediciones[variable]
- dim_categorias[categoria_hallazgo] → hechos_mediciones[categoria_hallazgo]
- auditoria[id_auditoria] → hechos_mediciones[id_auditoria]

## hechos_mediciones (una fila por variable de cada registro)

| Columna | Descripción |
|---|---|
| id_auditoria | Número de auditoría |
| fila_origen | Fila del archivo original |
| marca_temporal | Fecha y hora ISO 8601 |
| fecha | Fecha (AAAA-MM-DD), para relacionar con una tabla calendario |
| id_sensor | Identificador del sensor o estación |
| categoria_registro / aptitud_registro | Clasificación del registro completo |
| variable | Columna o variable medida |
| valor_original | Valor tal como figura en el archivo |
| valor_numerico | Valor interpretado como número |
| categoria_hallazgo / denominacion_hallazgo | Clasificación de la medición |
| aptitud | Nivel de calidad asignado por la auditoría |
| dictamen | Último dictamen del especialista, si existe |
| aptitud_final | Aptitud considerando el dictamen |
| valor_validado | Valor numérico solo si la aptitud final es APTO; vacío en otro caso |
| valor_imputado | valor_validado, completado por interpolación cuando corresponde |
| imputado | 1 si el valor fue estimado; 0 si es medido |
| metodo_imputacion | Método aplicado |

Para graficar sin valores dudosos, utilizar valor_validado. valor_imputado se recomienda solo para
visualización: no reemplaza a la medición.

Todas las mediciones tienen aptitud asignada (APTO, REVISAR, NO_APTO, SIN_DATOS o SIN_EVALUAR).
SIN_DATOS indica que la fuente no reportó valor; NO_APTO, que el valor existe pero es erróneo.

## Comparación de datos crudos y depurados

Las dos versiones están en la misma fila de hechos_mediciones:

- valor_numerico: dato crudo, tal como lo registró la fuente (incluye valores erróneos).
- valor_validado: dato depurado por la auditoría (vacío si no es apto).

Medidas DAX sugeridas:

    Promedio crudo = AVERAGE(hechos_mediciones[valor_numerico])
    Promedio depurado = AVERAGE(hechos_mediciones[valor_validado])
    Diferencia por depuración = [Promedio crudo] - [Promedio depurado]
    Mediciones crudas = COUNT(hechos_mediciones[valor_numerico])
    Mediciones aptas = COUNT(hechos_mediciones[valor_validado])
    % de datos conservados = DIVIDE([Mediciones aptas], [Mediciones crudas])
    Registros sin datos = CALCULATE(COUNTROWS(hechos_mediciones), hechos_mediciones[aptitud_final] = "SIN_DATOS")

En un gráfico de líneas con fecha en el eje, Promedio crudo y Promedio depurado superpuestos muestran
el efecto de la auditoría; dim_categorias[denominacion] como leyenda de un gráfico de barras muestra el motivo.

Con los datasets en formato ancho, el completo (crudo etiquetado) y el depurado se relacionan por fila_origen.
En el dataset depurado, las variables sin reglas (aptitud SIN_EVALUAR) se conservan con su valor, sin depurar.

## Criterio de imputación

{imputacion}
"""


def exportar(id_ejecucion, tipo, ruta, formato="csv", imputar=False, max_huecos=3):
    """Genera la exportación y devuelve la ruta del archivo o la carpeta creada."""
    ruta = Path(ruta)
    if tipo in ("completo", "depurado"):
        tabla, _, _ = _dataset_ancho(id_ejecucion, tipo == "depurado", imputar, max_huecos)
        if formato == "xlsx":
            _escribir_excel({"datos": tabla}, ruta)
        else:
            _escribir_csv(tabla, ruta)
        return ruta

    if tipo != "modelo":
        raise ErrorExportacion("Tipo de exportación desconocido.")
    medidas, ejecucion, carpeta = hechos(id_ejecucion, imputar, max_huecos)
    columnas = ["id_auditoria", "fila_origen", "marca_temporal", "fecha", "id_sensor", "categoria_registro", "aptitud_registro",
                "variable", "valor_original", "valor_numerico", "categoria_hallazgo", "denominacion_hallazgo", "aptitud", "dictamen",
                "aptitud_final", "valor_validado", "valor_imputado", "imputado", "metodo_imputacion"]
    hojas = {
        "hechos_mediciones": medidas[columnas],
        "dim_sensores": dim_sensores(id_ejecucion, list(medidas["id_sensor"].unique()), carpeta),
        "dim_variables": dim_variables(medidas, carpeta),
        "dim_categorias": dim_categorias(),
        "auditoria": pd.DataFrame([{"id_auditoria": id_ejecucion, **{k: ejecucion.get(k) for k in (
            "fecha_hora", "archivo", "tabla", "perfil", "analista", "fuente_declarada", "licencia_declarada", "total_filas",
            "sha256_inicial", "integridad_ok")}}]),
    }
    diccionario = DICCIONARIO.format(
        id=id_ejecucion, archivo=ejecucion["archivo"], hash=ejecucion["sha256_inicial"], perfil=ejecucion["perfil"],
        fecha=datetime.now().astimezone().isoformat(timespec="seconds"),
        imputacion=(f"Interpolación lineal en el tiempo, solo en variables continuas (con variación máxima definida), en huecos "
                    f"internos de hasta {max_huecos} lecturas consecutivas y entre dos valores aptos." if imputar else
                    "No se aplicó imputación: valor_imputado coincide con valor_validado."))
    if formato == "xlsx":
        hojas["diccionario"] = pd.DataFrame({"diccionario": diccionario.splitlines()})
        _escribir_excel(hojas, ruta)
        return ruta
    ruta.mkdir(parents=True, exist_ok=False)
    for nombre, tabla in hojas.items():
        _escribir_csv(tabla, ruta / f"{nombre}.csv")
    (ruta / "diccionario_datos.md").write_text(diccionario, encoding="utf-8")
    return ruta
