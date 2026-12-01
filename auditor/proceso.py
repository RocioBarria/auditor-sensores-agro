"""Une los pasos: leer -> interpretar -> clasificar -> guardar."""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import controles, integridad, salidas, seguridad
from .clasificador import Resultado, auditar
from .ingesta import ErrorIngesta, Tabla, leer_tablas
from .perfiles import configuracion_completa
from .reglas import Mapeo, detectar_mapeo
from .rutas import RUTA_RESULTADOS


@dataclass
class Auditoria:
    id_ejecucion: int
    tabla: str
    mapeo: Mapeo
    resultado: Resultado
    carpeta: Path
    integridad_ok: bool


def leer_protegido(ruta):
    """Lee el original respetando el límite de tamaño."""
    try:
        seguridad.controlar_tamano(ruta)
    except seguridad.ArchivoPeligroso as error:
        raise ErrorIngesta(str(error)) from None
    return integridad.leer_original(ruta)


def reglas_usadas(config, mapeo):
    """Foto exacta de las reglas aplicadas: con ella otra persona puede repetir la auditoría."""
    perfil = {k: v for k, v in config["perfiles"][mapeo.perfil].items() if k != "propio"}
    return json.dumps({
        "general": config["general"], "coherencias": config.get("coherencias", []), "perfil": mapeo.perfil,
        "datos_del_perfil": perfil, "fecha": mapeo.fecha, "id_sensor": mapeo.id_sensor,
        "tipo": mapeo.tipo, "valor": mapeo.valor, "reglas_por_columna": {
            columna: {"variable": variable, "regla": regla} for columna, (variable, regla) in mapeo.variables.items()},
        # En formato largo las variables salen del contenido: se guarda el catálogo entero.
        "catalogo": mapeo.catalogo if mapeo.valor else {},
    }, ensure_ascii=False, indent=2, sort_keys=True)


def _sin_avance(_fraccion, _etapa):
    pass


def _guardar(tabla, mapeo, resultado, config, archivos, fichas, resultados, extra):
    """Escribe todas las salidas de una tabla auditada. archivos: [{archivo, ruta, sha256_inicial, fuente, licencia}]."""
    sensores = list(dict.fromkeys(resultado.filas["id_sensor"]))
    resultado.distancias, avisos = controles.distancias(fichas, sensores, config["general"].get("distancia_max_vecinos_km", 50))
    resultado.avisos += avisos
    reglas = reglas_usadas(config, mapeo)
    for a in archivos:
        a["sha256_final"] = integridad.sha256_de_archivo(a.pop("ruta"))
    integro = all(a["sha256_inicial"] == a["sha256_final"] for a in archivos)
    if len(archivos) == 1:
        nombre, sha_inicial, sha_final = archivos[0]["archivo"], archivos[0]["sha256_inicial"], archivos[0]["sha256_final"]
    else:
        # Huella del conjunto: SHA-256 de la lista ordenada "nombre  huella" de cada archivo.
        nombre = f"Conjunto ({len(archivos)}): " + ", ".join(a["archivo"] for a in archivos)
        sha_inicial = integridad.sha256_de_bytes("\n".join(f"{a['archivo']}  {a['sha256_inicial']}" for a in archivos).encode("utf-8"))
        sha_final = integridad.sha256_de_bytes("\n".join(f"{a['archivo']}  {a['sha256_final']}" for a in archivos).encode("utf-8"))
    resultados.mkdir(parents=True, exist_ok=True)
    carpeta = salidas.crear_carpeta(resultados, tabla.nombre)
    (carpeta / "reglas_usadas.json").write_bytes(reglas.encode("utf-8"))
    unicos = list(dict.fromkeys(a.get("fuente") for a in archivos if a.get("fuente")))
    licencias = list(dict.fromkeys(a.get("licencia") for a in archivos if a.get("licencia")))
    ejecucion = {
        "fecha_hora": datetime.now().astimezone().isoformat(timespec="seconds"),
        "archivo": seguridad.limpio(nombre, 400), "tabla": tabla.nombre,
        "sha256_inicial": sha_inicial, "sha256_final": sha_final, "integridad_ok": int(integro),
        "perfil": mapeo.perfil, "sha256_config": integridad.sha256_de_bytes(reglas.encode("utf-8")),
        "fuente_declarada": "; ".join(unicos)[:500] or None, "licencia_declarada": "; ".join(licencias)[:500] or None,
        "total_filas": len(resultado.filas), "carpeta": carpeta.name, "analista": extra.get("analista") or None,
    }
    salidas.guardar_csv(carpeta, tabla, resultado, config)
    salidas.guardar_mediciones(carpeta, tabla, resultado, config)
    ruta_db = resultados / "auditoria_sensores.db"
    id_ejecucion = salidas.siguiente_ejecucion(ruta_db)
    salidas.guardar_reporte(carpeta, tabla, mapeo, resultado, ejecucion, id_ejecucion)
    # El manifiesto va último: lleva la huella de todo lo anterior.
    ejecucion["sha256_manifiesto"] = salidas.guardar_manifiesto(carpeta, [(a["archivo"], a["sha256_inicial"]) for a in archivos])
    salidas.guardar_sqlite(ruta_db, ejecucion, resultado, id_ejecucion, archivos, fichas)
    return Auditoria(id_ejecucion, tabla.nombre, mapeo, resultado, carpeta, integro)


def auditar_archivo(ruta, perfil=None, fuente="", licencia="", analista="", confirmar=None, resultados=None, progreso=None):
    """Audita un archivo. 'confirmar' es una función opcional que deja al usuario revisar el mapeo:"""
    ruta, resultados = Path(ruta).resolve(), Path(resultados or RUTA_RESULTADOS)
    progreso = progreso or _sin_avance
    config = configuracion_completa()

    progreso(0.02, "Lectura")
    # Se calcula el hash sobre los MISMOS bytes que se van a analizar.
    contenido = leer_protegido(ruta)
    sha_inicial = integridad.sha256_de_bytes(contenido)
    tablas = leer_tablas(contenido, ruta)
    progreso(0.15, "Interpretación de columnas")

    hechas = []
    for n, tabla in enumerate(tablas):
        base, tramo = 0.15 + 0.85 * n / len(tablas), 0.85 / len(tablas)
        mapeo = detectar_mapeo(tabla.datos, config, perfil)
        if confirmar:
            mapeo = confirmar(tabla, mapeo, config)
        resultado = auditar(tabla, mapeo, config, avance=lambda f, e: progreso(base + tramo * 0.75 * f, e))
        progreso(base + tramo * 0.8, "Generación de resultados")
        archivos = [{"archivo": ruta.name, "ruta": ruta, "sha256_inicial": sha_inicial, "fuente": fuente, "licencia": licencia}]
        fichas = {tabla.id_fijo or "": tabla.ficha} if tabla.ficha else {}
        hechas.append(_guardar(tabla, mapeo, resultado, config, archivos, fichas, resultados, {"analista": analista}))
    progreso(1.0, "Finalizado")
    return hechas


def auditar_conjunto(entradas, perfil=None, analista="", resultados=None, progreso=None):
    """Audita varios archivos como una sola serie, identificando cada uno como un sensor."""
    resultados, progreso = Path(resultados or RUTA_RESULTADOS), progreso or _sin_avance
    if len(entradas) < 2:
        raise ErrorIngesta("La auditoría conjunta requiere al menos dos archivos.")
    config = configuracion_completa()
    partes, archivos, fichas, avisos, metadatos, errores, numeros = [], [], {}, [], [], {}, []
    usados = set()
    for n, entrada in enumerate(entradas):
        ruta = Path(entrada["ruta"]).resolve()
        progreso(0.25 * n / len(entradas), f"Lectura de {ruta.name}")
        contenido = leer_protegido(ruta)
        tablas = leer_tablas(contenido, ruta)
        if len(tablas) != 1:
            raise ErrorIngesta(f"La auditoría conjunta requiere archivos de una sola tabla: {ruta.name} contiene {len(tablas)}.")
        tabla = tablas[0]
        sensor = (tabla.id_fijo or ruta.stem).strip()
        while sensor in usados:      # dos archivos de la misma estación
            sensor += "'"
        usados.add(sensor)
        datos = tabla.datos.copy()
        datos.insert(0, "id_estacion", sensor)
        for i, motivo in tabla.errores.items():
            errores[sum(len(p) for p in partes) + i] = motivo
        partes.append(datos)
        numeros += tabla.numeros_fila
        avisos += [f"{ruta.name}: {a}" for a in tabla.avisos]
        metadatos += [f"{ruta.name}: {m}" for m in tabla.metadatos]
        if tabla.ficha:
            fichas[sensor] = tabla.ficha
        archivos.append({"archivo": ruta.name, "ruta": ruta, "sha256_inicial": integridad.sha256_de_bytes(contenido),
                         "fuente": entrada.get("fuente", ""), "licencia": entrada.get("licencia", "")})
    if len(set(tuple(p.columns[1:]) for p in partes)) > 1:
        avisos.append("Los archivos no comparten exactamente las mismas columnas: las ausentes se consideran sin dato.")
    datos = pd.concat(partes, ignore_index=True, sort=False).fillna("").astype(object)
    nombre = re.sub(r"\s+", " ", f"Conjunto de {len(partes)} archivos")
    tabla = Tabla(nombre, datos, numeros, errores, avisos, metadatos)
    progreso(0.3, "Interpretación de columnas")
    mapeo = detectar_mapeo(datos, config, perfil, {"id_sensor": "id_estacion"})
    resultado = auditar(tabla, mapeo, config, avance=lambda f, e: progreso(0.3 + 0.55 * f, e))
    progreso(0.88, "Generación de resultados")
    hecha = _guardar(tabla, mapeo, resultado, config, archivos, fichas, resultados, {"analista": analista})
    progreso(1.0, "Finalizado")
    return [hecha]
