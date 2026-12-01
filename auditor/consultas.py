"""Consultas a la base de resultados, decisiones del analista y verificaciones."""

import csv
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import integridad
from .clasificador import SIN_ALERTA
from .ingesta import EXTENSIONES
from .rutas import RUTA_RESULTADOS
from .salidas import MANIFIESTO, preparar_base
from .seguridad import neutralizar_formulas, subcarpeta_segura

NO_ALERTAS = "(" + ", ".join(f"'{c}'" for c in SIN_ALERTA) + ")"    # constantes del código
RUTA_DB = RUTA_RESULTADOS / "auditoria_sensores.db"

# Qué puede decidir el analista sobre una fila marcada y qué calidad final le da.
DECISIONES = {
    "EVENTO_REAL": ("Evento real: dato válido", "APTO"),
    "PROBLEMA_CONFIRMADO": ("Anomalía confirmada: dato no válido", "NO_APTO"),
    "PENDIENTE": ("Pendiente de verificación", "REVISAR"),
}


def _abrir():
    conexion = sqlite3.connect(RUTA_DB)
    conexion.row_factory = sqlite3.Row
    return conexion


def _consultar(sql, parametros=()):
    if not Path(RUTA_DB).exists():
        return []
    with closing(_abrir()) as conexion:
        return [dict(fila) for fila in conexion.execute(sql, parametros)]


def actualizar_base():
    """Agrega a una base anterior las columnas y tablas nuevas, sin perder datos."""
    if Path(RUTA_DB).exists():
        with closing(_abrir()) as conexion, conexion:
            preparar_base(conexion)


def historial(limite=200):
    return _consultar(
        f"SELECT e.*, SUM(CASE WHEN r.categoria NOT IN {NO_ALERTAS} THEN r.cantidad ELSE 0 END) AS para_revisar "
        "FROM ejecuciones_auditoria e JOIN resumen_anomalias r USING (id_ejecucion) "
        "GROUP BY e.id_ejecucion ORDER BY e.id_ejecucion DESC LIMIT ?", (limite,))


def ejecucion_de(id_ejecucion):
    filas = _consultar("SELECT * FROM ejecuciones_auditoria WHERE id_ejecucion = ?", (id_ejecucion,))
    return filas[0] if filas else None


def valores_previos(columna):
    """Lo que ya se escribió antes en un campo, para ofrecerlo como sugerencia."""
    if columna not in ("analista", "fuente_declarada", "licencia_declarada"):
        raise ValueError("Campo desconocido")
    return [f["v"] for f in _consultar(f"SELECT {columna} AS v, MAX(id_ejecucion) AS n FROM ejecuciones_auditoria "
                                       f"WHERE {columna} IS NOT NULL GROUP BY {columna} ORDER BY n DESC LIMIT 15")]


def resumen_de(id_ejecucion):
    return _consultar("SELECT categoria, cantidad, porcentaje FROM resumen_anomalias "
                      "WHERE id_ejecucion = ? ORDER BY id_resumen", (id_ejecucion,))


def calidades_de(id_ejecucion):
    return {f["calidad"]: f["n"] for f in _consultar(
        "SELECT calidad, COUNT(*) AS n FROM lecturas_auditadas WHERE id_ejecucion = ? AND calidad IS NOT NULL "
        "GROUP BY calidad", (id_ejecucion,))}


ULTIMA_DECISION = ("LEFT JOIN decisiones_analista d ON d.id_decision = "
                   "(SELECT MAX(id_decision) FROM decisiones_analista WHERE id_lectura = l.id_lectura) ")


def lecturas_de(id_ejecucion, categoria=None, limite=500):
    """Filas de una auditoría. Sin categoría, devuelve las que hay que revisar."""
    if categoria:
        filtro, parametros = "l.categoria = ?", (id_ejecucion, categoria, limite)
    else:
        filtro, parametros = f"l.categoria NOT IN {NO_ALERTAS}", (id_ejecucion, limite)
    return _consultar("SELECT l.*, d.decision FROM lecturas_auditadas l " + ULTIMA_DECISION +
                      f"WHERE l.id_ejecucion = ? AND {filtro} ORDER BY l.id_lectura LIMIT ?", parametros)


def mediciones_de(id_lectura):
    return _consultar("SELECT variable, valor_original, categoria, calidad, motivo FROM mediciones_auditadas "
                      "WHERE id_lectura = ? ORDER BY id_medicion", (id_lectura,))


def variables_de(id_ejecucion):
    return _consultar("SELECT * FROM resumen_variables WHERE id_ejecucion = ? ORDER BY id_resumen_variable", (id_ejecucion,))


def completitud_de(id_ejecucion):
    return _consultar("SELECT * FROM completitud_sensores WHERE id_ejecucion = ? ORDER BY id_completitud", (id_ejecucion,))


def vecinos_de(id_ejecucion):
    return _consultar("SELECT * FROM comparacion_sensores WHERE id_ejecucion = ? ORDER BY posible_deriva DESC, id_comparacion", (id_ejecucion,))


def distancias_de(id_ejecucion):
    return _consultar("SELECT * FROM distancias_sensores WHERE id_ejecucion = ? ORDER BY km", (id_ejecucion,))


def serie_de(id_ejecucion, sensor, variable):
    """Valores en el tiempo, para el gráfico."""
    return _consultar(
        "SELECT l.numero_fila, l.timestamp, m.valor_numerico, m.categoria, m.calidad FROM mediciones_auditadas m "
        "JOIN lecturas_auditadas l USING (id_lectura) WHERE l.id_ejecucion = ? AND l.id_sensor = ? AND m.variable = ? "
        "AND l.timestamp IS NOT NULL AND m.valor_numerico IS NOT NULL ORDER BY l.timestamp", (id_ejecucion, sensor, variable))


def decidir(id_lectura, decision, analista, comentario):
    """Registra la decisión. Nunca se pisa la anterior: queda todo el historial."""
    if decision not in DECISIONES:
        raise ValueError("Decisión desconocida")
    if not analista.strip():
        raise ValueError("Debe indicarse el responsable de la auditoría.")
    if decision != "PENDIENTE" and not comentario.strip():
        raise ValueError("Debe indicarse el fundamento del dictamen.")
    with closing(_abrir()) as conexion, conexion:
        conexion.execute("PRAGMA foreign_keys = ON")
        conexion.execute(
            "INSERT INTO decisiones_analista (id_lectura, fecha_hora, analista, decision, comentario) VALUES (?, ?, ?, ?, ?)",
            (id_lectura, datetime.now().astimezone().isoformat(timespec="seconds"), analista.strip()[:100], decision,
             comentario.strip()[:1000]))


def estado_dictamenes(id_ejecucion):
    """Cantidad de registros con dictamen y el último emitido."""
    filas = _consultar(
        "SELECT COUNT(DISTINCT d.id_lectura) AS n, MAX(d.id_decision) AS ultimo FROM decisiones_analista d "
        "JOIN lecturas_auditadas l USING (id_lectura) WHERE l.id_ejecucion = ?", (id_ejecucion,))
    if not filas or not filas[0]["n"]:
        return 0, None
    ultimo = _consultar("SELECT * FROM decisiones_analista WHERE id_decision = ?", (filas[0]["ultimo"],))
    return filas[0]["n"], ultimo[0] if ultimo else None


def archivos_de_ejecucion(id_ejecucion):
    return _consultar("SELECT * FROM archivos_auditados WHERE id_ejecucion = ? ORDER BY id_archivo", (id_ejecucion,))


def decisiones_de(id_lectura):
    return _consultar("SELECT * FROM decisiones_analista WHERE id_lectura = ? ORDER BY id_decision DESC", (id_lectura,))


def exportar_decisiones(id_ejecucion):
    """CSV con una fila por registro: lo que dijo la app, lo que decidió el analista y la calidad final."""
    import pandas as pd

    ejecucion = ejecucion_de(id_ejecucion)
    carpeta = subcarpeta_segura(RUTA_RESULTADOS, ejecucion["carpeta"])
    if not carpeta:
        raise FileNotFoundError("La carpeta de resultados de la auditoría no está disponible.")
    tabla = pd.DataFrame(_consultar(
        "SELECT l.numero_fila, l.timestamp, l.id_sensor, l.categoria, l.calidad AS calidad_app, l.motivo, d.decision, "
        "d.analista, d.comentario, d.fecha_hora AS fecha_decision FROM lecturas_auditadas l " + ULTIMA_DECISION +
        "WHERE l.id_ejecucion = ? ORDER BY l.id_lectura", (id_ejecucion,)))
    tabla["calidad_final"] = [DECISIONES[d][1] if d in DECISIONES else c for d, c in zip(tabla["decision"], tabla["calidad_app"])]
    ruta = carpeta / f"decisiones_{datetime.now():%Y%m%d_%H%M%S}.csv"
    neutralizar_formulas(tabla).to_csv(ruta, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL, mode="x")
    return ruta


def comparar_archivo(ruta):
    """¿Este archivo es idéntico a alguno ya auditado? Devuelve (hash, mensaje)."""
    ruta = Path(ruta)
    huella = integridad.sha256_de_archivo(ruta)
    iguales = _consultar("SELECT id_ejecucion, fecha_hora FROM ejecuciones_auditoria "
                         "WHERE sha256_inicial = ? ORDER BY id_ejecucion", (huella,))
    distintos = _consultar("SELECT 1 FROM ejecuciones_auditoria WHERE archivo = ? AND sha256_inicial <> ?", (ruta.name, huella))
    mensajes = []
    if iguales:
        mensajes.append(f"Contenido idéntico al de la auditoría n.º {iguales[0]['id_ejecucion']} ({iguales[0]['fecha_hora']}).")
    if distintos:
        mensajes.append("ADVERTENCIA: existe una auditoría de un archivo con igual nombre y contenido DISTINTO.")
    return huella, " ".join(mensajes) or "El archivo no registra auditorías previas."


def verificar_resultados(id_ejecucion):
    """¿Los archivos de una auditoría siguen igual que cuando se generaron? Devuelve lista de problemas."""
    ejecucion = ejecucion_de(id_ejecucion)
    if not ejecucion or not ejecucion.get("sha256_manifiesto"):
        return ["La auditoría corresponde a una versión anterior, sin manifiesto."]
    carpeta = subcarpeta_segura(RUTA_RESULTADOS, ejecucion["carpeta"])
    if not carpeta or not (carpeta / MANIFIESTO).exists():
        return ["La carpeta o el manifiesto no están disponibles."]
    if integridad.sha256_de_archivo(carpeta / MANIFIESTO) != ejecucion["sha256_manifiesto"]:
        return ["El manifiesto fue modificado."]
    problemas = []
    for linea in (carpeta / MANIFIESTO).read_text(encoding="utf-8").splitlines():
        if linea.startswith("#") or "  " not in linea:
            continue
        huella, nombre = linea.split("  ", 1)
        archivo = carpeta / Path(nombre).name
        if not archivo.exists():
            problemas.append(f"Archivo ausente: {nombre}")
        elif integridad.sha256_de_archivo(archivo) != huella:
            problemas.append(f"Archivo modificado: {nombre}")
    # La base también debe coincidir con lo que se guardó.
    total = _consultar("SELECT COUNT(*) AS n FROM lecturas_auditadas WHERE id_ejecucion = ?", (id_ejecucion,))[0]["n"]
    if total != ejecucion["total_filas"]:
        problemas.append("La base de datos no contiene la totalidad de los registros.")
    conteo = {f["categoria"]: f["n"] for f in _consultar(
        "SELECT categoria, COUNT(*) AS n FROM lecturas_auditadas WHERE id_ejecucion = ? GROUP BY categoria", (id_ejecucion,))}
    if any(conteo.get(r["categoria"], 0) != r["cantidad"] for r in resumen_de(id_ejecucion)):
        problemas.append("Las categorías almacenadas no coinciden con el resumen.")
    return problemas


def archivos_de(carpeta):
    """Archivos compatibles de una carpeta, sin incluir los propios resultados."""
    resultados = RUTA_RESULTADOS.resolve()
    return sorted(a for a in Path(carpeta).iterdir()
                  if a.is_file() and a.suffix.lower() in EXTENSIONES
                  and not a.name.startswith("~$") and resultados not in a.resolve().parents)
