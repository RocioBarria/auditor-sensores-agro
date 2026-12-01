"""Salidas: CSV etiquetado, base SQLite y reporte. Solo escribe en resultados_auditoria/."""

import csv
import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import datetime

from .clasificador import CALIDADES, EXPLICACIONES, NOMBRE_CALIDAD, NOMBRE_CATEGORIA, SIN_ALERTA
from .reglas import CAMPOS_NUMERICOS
from .seguridad import neutralizar_formulas

MANIFIESTO = "manifiesto_sha256.txt"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ejecuciones_auditoria (
    id_ejecucion       INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha_hora         TEXT NOT NULL,
    archivo            TEXT NOT NULL,
    tabla              TEXT NOT NULL,
    sha256_inicial     TEXT NOT NULL,
    sha256_final       TEXT NOT NULL,
    integridad_ok      INTEGER NOT NULL CHECK (integridad_ok IN (0, 1)),
    perfil             TEXT NOT NULL,
    sha256_config      TEXT NOT NULL,
    fuente_declarada   TEXT,
    licencia_declarada TEXT,
    total_filas        INTEGER NOT NULL,
    carpeta            TEXT,
    analista           TEXT,
    sha256_manifiesto  TEXT
);
CREATE TABLE IF NOT EXISTS lecturas_auditadas (
    id_lectura   INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    numero_fila  INTEGER NOT NULL,
    timestamp    TEXT,
    id_sensor    TEXT NOT NULL,
    categoria    TEXT NOT NULL,
    motivo       TEXT NOT NULL,
    calidad      TEXT
);
CREATE TABLE IF NOT EXISTS mediciones_auditadas (
    id_medicion    INTEGER PRIMARY KEY AUTOINCREMENT,
    id_lectura     INTEGER NOT NULL REFERENCES lecturas_auditadas(id_lectura),
    variable       TEXT NOT NULL,
    valor_original TEXT,
    valor_numerico REAL,
    categoria      TEXT NOT NULL,
    motivo         TEXT NOT NULL,
    calidad        TEXT
);
CREATE TABLE IF NOT EXISTS resumen_anomalias (
    id_resumen   INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    categoria    TEXT NOT NULL,
    cantidad     INTEGER NOT NULL,
    porcentaje   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS resumen_variables (
    id_resumen_variable INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion    INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    id_sensor       TEXT NOT NULL,
    variable        TEXT NOT NULL,
    total           INTEGER NOT NULL,
    apto            INTEGER NOT NULL,
    revisar         INTEGER NOT NULL,
    no_apto         INTEGER NOT NULL,
    sin_evaluar     INTEGER NOT NULL,
    porcentaje_apto REAL NOT NULL,
    faltante        INTEGER,
    minimo          REAL,
    media           REAL,
    maximo          REAL
);
CREATE TABLE IF NOT EXISTS completitud_sensores (
    id_completitud     INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion       INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    id_sensor          TEXT NOT NULL,
    desde              TEXT NOT NULL,
    hasta              TEXT NOT NULL,
    frecuencia_minutos REAL NOT NULL,
    esperadas          INTEGER NOT NULL,
    recibidas          INTEGER NOT NULL,
    porcentaje         REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS comparacion_sensores (
    id_comparacion INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion   INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    id_sensor      TEXT NOT NULL,
    variable       TEXT NOT NULL,
    comparaciones  INTEGER NOT NULL,
    desvio         REAL NOT NULL,
    deriva         REAL,
    limite         REAL,
    posible_deriva INTEGER NOT NULL CHECK (posible_deriva IN (0, 1))
);
CREATE TABLE IF NOT EXISTS archivos_auditados (
    id_archivo     INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion   INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    archivo        TEXT NOT NULL,
    sha256_inicial TEXT NOT NULL,
    sha256_final   TEXT NOT NULL,
    fuente         TEXT,
    licencia       TEXT
);
CREATE TABLE IF NOT EXISTS metadatos_fuente (
    id_metadato  INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    id_sensor    TEXT,
    clave        TEXT NOT NULL,
    valor        TEXT
);
CREATE TABLE IF NOT EXISTS distancias_sensores (
    id_distancia INTEGER PRIMARY KEY AUTOINCREMENT,
    id_ejecucion INTEGER NOT NULL REFERENCES ejecuciones_auditoria(id_ejecucion),
    sensor_a     TEXT NOT NULL,
    sensor_b     TEXT NOT NULL,
    km           REAL NOT NULL,
    comparable   INTEGER NOT NULL CHECK (comparable IN (0, 1))
);
CREATE TABLE IF NOT EXISTS decisiones_analista (
    id_decision INTEGER PRIMARY KEY AUTOINCREMENT,
    id_lectura  INTEGER NOT NULL REFERENCES lecturas_auditadas(id_lectura),
    fecha_hora  TEXT NOT NULL,
    analista    TEXT NOT NULL,
    decision    TEXT NOT NULL CHECK (decision IN ('EVENTO_REAL', 'PROBLEMA_CONFIRMADO', 'PENDIENTE')),
    comentario  TEXT
);
CREATE INDEX IF NOT EXISTS idx_decisiones_lectura ON decisiones_analista(id_lectura);
CREATE INDEX IF NOT EXISTS idx_lecturas_ejecucion ON lecturas_auditadas(id_ejecucion);
CREATE INDEX IF NOT EXISTS idx_mediciones_lectura ON mediciones_auditadas(id_lectura);
"""


# Columnas que no existían en versiones anteriores de la base.
COLUMNAS_NUEVAS = {"ejecuciones_auditoria": ("carpeta", "analista", "sha256_manifiesto"),
                   "lecturas_auditadas": ("calidad",), "mediciones_auditadas": ("calidad",), "resumen_variables": ("faltante",), "comparacion_sensores": ("referencia",)}


def preparar_base(conexion):
    conexion.executescript(ESQUEMA)
    for tabla, columnas in COLUMNAS_NUEVAS.items():
        existentes = {f[1] for f in conexion.execute(f"PRAGMA table_info({tabla})")}
        for columna in columnas:
            if columna not in existentes:
                conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {'INTEGER' if columna == 'faltante' else 'TEXT'}")


def siguiente_ejecucion(ruta_db):
    """Número que tendrá la auditoría (el reporte lo necesita antes de guardar)."""
    with closing(sqlite3.connect(ruta_db)) as conexion, conexion:
        preparar_base(conexion)
        usado = conexion.execute("SELECT seq FROM sqlite_sequence WHERE name = 'ejecuciones_auditoria'").fetchone()
        return (usado[0] if usado else 0) + 1


def guardar_manifiesto(carpeta, originales):
    """Huella de cada archivo generado. Permite comprobar después que nadie los cambió."""
    lineas = ["# Huellas SHA-256 de los archivos de esta auditoría."]
    lineas += [f"# Archivo original auditado: {nombre}  {sha}" for nombre, sha in originales]
    for archivo in sorted(carpeta.iterdir()):
        lineas.append(f"{hashlib.sha256(archivo.read_bytes()).hexdigest()}  {archivo.name}")
    contenido = ("\n".join(lineas) + "\n").encode("utf-8")
    (carpeta / MANIFIESTO).write_bytes(contenido)
    return hashlib.sha256(contenido).hexdigest()


def nombre_seguro(texto):
    """Quita caracteres que no sirven en nombres de archivo."""
    return re.sub(r"[^\w.-]+", "_", texto).strip("._")[:60] or "archivo"


def crear_carpeta(base, nombre):
    """Cada auditoría va a una carpeta nueva: nunca se pisa un resultado anterior."""
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    n = 1
    while True:
        carpeta = base / (f"{marca}_{nombre_seguro(nombre)}" + (f"_{n}" if n > 1 else ""))
        try:
            carpeta.mkdir(parents=True, exist_ok=False)
            return carpeta
        except FileExistsError:
            n += 1


def guardar_csv(carpeta, tabla, resultado, config):
    """Todas las filas y columnas originales, más las columnas de auditoría."""
    prefijo = "audit_"
    while any(str(c).startswith(prefijo) for c in tabla.datos.columns):
        prefijo = "re" + prefijo      # el archivo ya venía de una auditoría
    salida = tabla.datos.reset_index(drop=True).copy()
    for columna in ("numero_fila", "timestamp", "id_sensor", "categoria", "calidad", "motivo"):
        salida[prefijo + columna] = resultado.filas[columna].values
    ruta = carpeta / f"{nombre_seguro(tabla.nombre)}_auditado.csv"
    separador = config["general"].get("separador_csv_salida", ",")
    # utf-8-sig permite que Excel y Power BI muestren bien los acentos.
    neutralizar_formulas(salida).to_csv(ruta, index=False, sep=separador, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
    return ruta


def guardar_mediciones(carpeta, tabla, resultado, config):
    """Una fila por medición: el formato más cómodo para graficar en Power BI."""
    salida = resultado.mediciones[["variable", "valor_original", "valor_numerico", "categoria", "calidad", "motivo"]].copy()
    filas = resultado.filas.iloc[resultado.mediciones["fila"].astype(int)]
    for posicion, columna in enumerate(("numero_fila", "timestamp", "id_sensor")):
        salida.insert(posicion, columna, filas[columna].values)
    ruta = carpeta / f"{nombre_seguro(tabla.nombre)}_mediciones.csv"
    neutralizar_formulas(salida).to_csv(ruta, index=False, sep=config["general"].get("separador_csv_salida", ","), encoding="utf-8-sig")
    return ruta


def guardar_sqlite(ruta_db, ejecucion, resultado, id_ejecucion, archivos=(), fichas=None):
    with closing(sqlite3.connect(ruta_db)) as conexion:
        conexion.execute("PRAGMA foreign_keys = ON")
        preparar_base(conexion)
        with conexion:    # transacción: se guarda todo o no se guarda nada
            ejecucion = {"id_ejecucion": id_ejecucion, **ejecucion}
            columnas = list(ejecucion)
            conexion.execute(
                f"INSERT INTO ejecuciones_auditoria ({', '.join(columnas)}) "
                f"VALUES ({', '.join('?' * len(columnas))})", list(ejecucion.values()))
            siguiente = conexion.execute("SELECT COALESCE(MAX(id_lectura), 0) + 1 FROM lecturas_auditadas").fetchone()[0]
            conexion.executemany(
                "INSERT INTO lecturas_auditadas (id_lectura, id_ejecucion, numero_fila, timestamp, id_sensor, categoria, "
                "motivo, calidad) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ((siguiente + i, id_ejecucion, *f) for i, f in enumerate(resultado.filas[
                    ["numero_fila", "timestamp", "id_sensor", "categoria", "motivo", "calidad"]].itertuples(index=False))))
            conexion.executemany(
                "INSERT INTO mediciones_auditadas (id_lectura, variable, valor_original, valor_numerico, categoria, motivo, "
                "calidad) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ((siguiente + int(f.fila), f.variable, f.valor_original,
                  None if f.valor_numerico != f.valor_numerico else float(f.valor_numerico), f.categoria, f.motivo, f.calidad)
                 for f in resultado.mediciones.itertuples(index=False)))
            conexion.executemany(
                "INSERT INTO resumen_anomalias (id_ejecucion, categoria, cantidad, porcentaje) VALUES (?, ?, ?, ?)",
                ((id_ejecucion, f.categoria, int(f.cantidad), float(f.porcentaje))
                 for f in resultado.resumen.itertuples(index=False)))
            for tabla, filas in (("resumen_variables", resultado.calidad_variables.to_dict("records")),
                                 ("completitud_sensores", resultado.completitud),
                                 ("comparacion_sensores", resultado.vecinos), ("distancias_sensores", resultado.distancias)):
                for fila in filas:
                    # NaN (no hay valor) se guarda como NULL.
                    fila = {"id_ejecucion": id_ejecucion, **{k: None if v != v else v for k, v in fila.items()}}
                    conexion.execute(f"INSERT INTO {tabla} ({', '.join(fila)}) VALUES ({', '.join('?' * len(fila))})",
                                     list(fila.values()))
            conexion.executemany(
                "INSERT INTO archivos_auditados (id_ejecucion, archivo, sha256_inicial, sha256_final, fuente, licencia) VALUES (?, ?, ?, ?, ?, ?)",
                ((id_ejecucion, a["archivo"], a["sha256_inicial"], a["sha256_final"], a.get("fuente") or None, a.get("licencia") or None)
                 for a in archivos))
            conexion.executemany(
                "INSERT INTO metadatos_fuente (id_ejecucion, id_sensor, clave, valor) VALUES (?, ?, ?, ?)",
                ((id_ejecucion, sensor, str(clave)[:100], str(valor)[:500]) for sensor, ficha in (fichas or {}).items() for clave, valor in ficha.items()))


SIGNIFICADO_CALIDAD = {
    "APTO": "Cumple los controles aplicados", "APTO_PARCIAL": "Las variables presentes cumplen los controles; registro incompleto",
    "REVISAR": "Requiere dictamen profesional",
    "NO_APTO": "No se recomienda su uso",
    "SIN_DATOS": "Sin medición: la fuente no reportó valores", "SIN_EVALUAR": "Sin reglas aplicables"}


def _celda(texto):
    """Evita que un texto del dataset rompa la tabla Markdown."""
    return str(texto).replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")[:200]


def guardar_reporte(carpeta, tabla, mapeo, resultado, ejecucion, id_ejecucion):
    r, e = resultado, ejecucion
    fecha = " + ".join(mapeo.fecha.values()) or "no disponible"
    lineas = [
        f"# Informe de auditoría: {_celda(e['archivo'])}", "",
        f"- Auditoría n.º {id_ejecucion}, {e['fecha_hora']}",
        f"- Tabla: {_celda(e['tabla'])}",
        f"- Registros auditados: **{e['total_filas']}** (sin eliminación de registros)",
        f"- Perfil de reglas: {e['perfil']}",
        f"- Responsable: {_celda(e['analista'] or 'no informado')}",
        f"- Origen declarado: {_celda(e['fuente_declarada'] or 'no informada')}",
        f"- Licencia declarada: {_celda(e['licencia_declarada'] or 'no informada')}", "",
        "## Integridad del archivo original", "",
        f"- SHA-256 inicial: `{e['sha256_inicial']}`",
        f"- SHA-256 final: `{e['sha256_final']}`",
        f"- Resultado: **{'archivo sin modificaciones' if e['integridad_ok'] else 'ALERTA: ARCHIVO MODIFICADO DURANTE LA AUDITORÍA'}**",
        f"- SHA-256 de las reglas aplicadas: `{e['sha256_config']}`", "",
        "## Aptitud de los datos", "", "| Nivel | Registros | % | Descripción |", "|---|---:|---:|---|",
        *[f"| {NOMBRE_CALIDAD[c]} ({c}) | {int((r.filas['calidad'] == c).sum())} | {(r.filas['calidad'] == c).mean() * 100:.2f} | {SIGNIFICADO_CALIDAD[c]} |"
          for c in CALIDADES], "",
        "## Detalle por categoría", "", "| Categoría | Registros | % |", "|---|---:|---:|",
    ]
    for f in r.resumen.itertuples(index=False):
        lineas.append(f"| {NOMBRE_CATEGORIA[f.categoria]} ({f.categoria}) | {f.cantidad} | {f.porcentaje:.2f} |")

    lineas += ["", "## Interpretación de los hallazgos", ""]
    for f in r.resumen.itertuples(index=False):
        if f.cantidad:
            que, causas, hacer = EXPLICACIONES[f.categoria]
            lineas += [f"**{NOMBRE_CATEGORIA[f.categoria]}.** {que}", f"- Consideraciones: {causas}", f"- Acción recomendada: {hacer}", ""]

    lineas += ["## Asignación de columnas", "", f"- Marca temporal: {_celda(fecha)}",
               f"- Identificador del sensor: {_celda(mapeo.id_sensor or 'no tiene')}"]
    if mapeo.valor:
        lineas.append(f"- Formato largo: '{_celda(mapeo.tipo)}' dice qué se midió y '{_celda(mapeo.valor)}' cuánto")
    if mapeo.contexto:
        lineas.append(f"- Columnas no evaluadas (texto o identificadores): {_celda(', '.join(mapeo.contexto))}")
    lineas += ["", "| Variable | Rango físico | Rango agronómico | Variación máxima | Persistencia máxima (h) | Discrepancia máxima | Unidad supuesta | Referencia técnica | Evaluada |",
               "|---|---|---|---|---|---|---|---|---|"]
    for variable, regla, evaluada in r.cobertura:
        regla = regla or {}
        dato = {k: regla.get(k) if regla.get(k) is not None else "-" for k in CAMPOS_NUMERICOS}
        valores = [f"{dato['min']} a {dato['max']}", f"{dato['min_esperado']} a {dato['max_esperado']}", dato["salto_max"],
                   dato["horas_sin_cambio"], dato["diferencia_vecinos"], _celda(regla.get("unidad") or "-"), _celda(regla.get("fuente") or "-")]
        lineas.append(f"| {_celda(variable)} | {' | '.join(str(v) for v in valores)} | {'sí' if evaluada else 'NO'} |")
    lineas += ["", "Debe verificarse que la unidad supuesta coincida con la del conjunto de datos.", "", "## Coherencia entre variables", ""]
    lineas += ([f"- {_celda(a)} no debe superar a {_celda(b)}" + (f" (tolerancia {t:g})" if t else "") for a, b, t, _ in r.coherencias]
               or ["Sin variables comparables."])
    lineas += ["", "## Calidad por variable", "", "Los estadísticos se calculan exclusivamente con datos aptos.", "",
               "| Sensor | Variable | Total | Apto | Requiere revisión | No apto | Sin datos | No evaluado | % apto | Mínimo | Media | Máximo |",
               "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for f in r.calidad_variables.head(200).itertuples(index=False):
        numeros = ["-" if v is None or v != v else f"{v:g}" for v in (f.minimo, f.media, f.maximo)]
        lineas.append(f"| {_celda(f.id_sensor)} | {_celda(f.variable)} | {f.total} | {f.apto} | {f.revisar} | {f.no_apto} | {f.faltante} | "
                      f"{f.sin_evaluar} | {f.porcentaje_apto:.2f} | {' | '.join(numeros)} |")
    lineas += ["", "## Comparación entre sensores", ""]
    if r.distancias:
        lineas += ["| Estación A | Estación B | Distancia (km) | Ubicaciones comparables |", "|---|---|---:|---|"]
        lineas += [f"| {_celda(d['sensor_a'])} | {_celda(d['sensor_b'])} | {d['km']:g} | {'sí' if d['comparable'] else 'NO'} |" for d in r.distancias]
        lineas.append("")
    if r.vecinos:
        lineas += ["Con tres o más sensores, la referencia es la mediana del conjunto en el mismo instante. Con dos, la referencia de cada "
                   "uno es el otro y la comparación es informativa: no clasifica registros. La deriva expresa la variación del desvío entre "
                   "el primer y el último cuarto del período. Válido únicamente para sensores en ubicaciones comparables.", "",
                   "| Sensor | Variable | Referencia | Comparaciones | Desvío mediano | Deriva | Límite | Posible deriva |",
                   "|---|---|---|---:|---:|---:|---:|---|"]
        lineas += [f"| {_celda(v['id_sensor'])} | {_celda(v['variable'])} | {_celda(v.get('referencia') or '-')} | {v['comparaciones']} | {v['desvio']:g} | "
                   f"{'-' if v['deriva'] is None else format(v['deriva'], 'g')} | {'-' if v['limite'] is None else format(v['limite'], 'g')} | "
                   f"{'SÍ' if v['posible_deriva'] else 'límite no definido' if v['limite'] is None else 'no'} |" for v in r.vecinos[:200]]
    else:
        lineas.append("Comparación no aplicable: se requieren al menos dos sensores con mediciones simultáneas de la misma variable "
                      "(auditoría conjunta de varios archivos o un archivo con identificador de sensor).")
    lineas += ["", "## Completitud por sensor", ""]
    if r.completitud:
        lineas += ["| Sensor | Desde | Hasta | Cada (min) | Esperadas | Recibidas | % |", "|---|---|---|---:|---:|---:|---:|"]
        lineas += [f"| {_celda(c['id_sensor'])} | {c['desde']} | {c['hasta']} | {c['frecuencia_minutos']:g} | {c['esperadas']} | "
                   f"{c['recibidas']} | {c['porcentaje']:.2f} |" for c in r.completitud[:200]]
    else:
        lineas.append("No calculable.")
    lineas.append("")

    avisos = tabla.avisos + r.avisos
    lineas += ["## Avisos", ""] + [f"- {_celda(a)}" for a in avisos] + [""]

    lineas += ["## Períodos sin registro", ""]
    if r.huecos:
        lineas += [f"Total: {len(r.huecos)}. Se presentan hasta 20.", "",
                   "| Sensor | Desde | Hasta | Lecturas faltantes (aprox.) |", "|---|---|---|---:|"]
        lineas += [f"| {_celda(s)} | {d} | {h} | {n} |" for s, d, h, n in r.huecos[:20]]
    else:
        lineas.append("No se detectaron." if mapeo.fecha else "Control no aplicable: marca temporal no disponible.")

    malas = r.filas[~r.filas["categoria"].isin(SIN_ALERTA)]
    lineas += ["", "## Registros observados", ""]
    if len(malas):
        lineas += [f"Total: {len(malas)}. Se presentan hasta 30; el detalle completo consta en el CSV.", "",
                   "| Fila original | Marca temporal | Sensor | Categoría | Observación |", "|---:|---|---|---|---|"]
        lineas += [f"| {f.numero_fila} | {f.timestamp or '-'} | {_celda(f.id_sensor)} | {NOMBRE_CATEGORIA[f.categoria]} | {_celda(f.motivo)} |"
                   for f in malas.head(30).itertuples(index=False)]
    else:
        lineas.append("Sin registros observados.")

    if tabla.metadatos:
        lineas += ["", "## Metadatos del archivo", "", "```"]
        lineas += [m.replace("```", "'''")[:300] for m in tabla.metadatos[:30]] + ["```"]
    lineas += ["", "## Alcance y limitaciones", "",
               "- La auditoría señala indicios. No acredita intencionalidad ni sustituye el criterio profesional.",
               "- Una alteración dentro de los rangos admitidos puede resultar conforme.",
               "- El hash acredita la integridad durante la auditoría, no la autenticidad previa del archivo.",
               "- El origen y la licencia son declarados por el responsable; la aplicación no los verifica.", ""]
    ruta = carpeta / "reporte.md"
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta
