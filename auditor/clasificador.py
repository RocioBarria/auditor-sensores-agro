"""Motor de auditoría: etiqueta cada fila. Nunca borra ni corrige datos."""

from dataclasses import dataclass, field

import pandas as pd

from . import controles
from .reglas import CAMPOS_NUMERICOS, a_numero, armar_fechas, buscar_variable, es_faltante
from .seguridad import limpio

# Orden de prioridad: si una fila tiene varios problemas, manda el primero.
CATEGORIAS = [
    "ERROR_TIMESTAMP", "DUPLICADO_O_REPLAY", "ERROR_FORMATO", "DATO_FALTANTE",
    "FUERA_DE_RANGO", "INCOHERENTE", "VALOR_CONGELADO", "DISCREPANTE", "SALTO_ANOMALO", "VALOR_INUSUAL",
    "DATO_INCOMPLETO", "NO_EVALUADO", "OK",
]
# Categorías que no piden una revisión fila por fila.
SIN_ALERTA = ("OK", "NO_EVALUADO", "DATO_INCOMPLETO")
PRIORIDAD = {c: i for i, c in enumerate(CATEGORIAS)}

# La categoría dice qué pasa con el dato; la calidad, si se puede usar.
# SIN_DATOS: la fuente no reportó valor. NO_APTO: el valor existe pero es erróneo.
CALIDADES = ["APTO", "APTO_PARCIAL", "REVISAR", "NO_APTO", "SIN_DATOS", "SIN_EVALUAR"]
CALIDAD = {"OK": "APTO", "DATO_INCOMPLETO": "APTO_PARCIAL", "NO_EVALUADO": "SIN_EVALUAR", "VALOR_INUSUAL": "REVISAR", "SALTO_ANOMALO": "REVISAR",
           "VALOR_CONGELADO": "REVISAR", "DISCREPANTE": "REVISAR", "INCOHERENTE": "REVISAR", "FUERA_DE_RANGO": "NO_APTO",
           "DATO_FALTANTE": "SIN_DATOS", "ERROR_FORMATO": "NO_APTO", "DUPLICADO_O_REPLAY": "NO_APTO",
           "ERROR_TIMESTAMP": "NO_APTO"}

# Denominaciones que se presentan en la ventana y en el informe.
NOMBRE_CATEGORIA = {
    "OK": "Conforme", "NO_EVALUADO": "No evaluado", "DATO_INCOMPLETO": "Registro incompleto", "VALOR_INUSUAL": "Valor atípico",
    "SALTO_ANOMALO": "Variación anómala", "DISCREPANTE": "Discrepancia entre sensores", "VALOR_CONGELADO": "Señal congelada",
    "INCOHERENTE": "Incoherencia", "FUERA_DE_RANGO": "Fuera de rango físico", "DATO_FALTANTE": "Dato faltante", "ERROR_FORMATO": "Error de formato",
    "DUPLICADO_O_REPLAY": "Duplicado o replay", "ERROR_TIMESTAMP": "Error de marca temporal"}
NOMBRE_CALIDAD = {"APTO": "Apto", "APTO_PARCIAL": "Apto parcial", "REVISAR": "Requiere revisión", "NO_APTO": "No apto", "SIN_DATOS": "Sin datos", "SIN_EVALUAR": "No evaluado"}

# Descripción técnica: (significado, causas posibles, acción recomendada)
EXPLICACIONES = {
    "OK": (
        "El registro cumple todos los controles aplicables.",
        "La conformidad no certifica la veracidad del dato; indica ausencia de anomalías detectables.",
        "Utilizar en el análisis."),
    "NO_EVALUADO": (
        "No existen reglas aplicables a las variables del registro.",
        "Variable ausente del catálogo o sin asignación.",
        "Definir la regla en un perfil o asignar la variable en la configuración de columnas."),
    "DATO_FALTANTE": (
        "El registro no contiene valores, o contiene códigos de ausencia (por ejemplo, -999).",
        "Agotamiento de batería, interrupción de la comunicación o desconexión del sensor.",
        "Excluir del análisis. La ausencia de dato no equivale a un valor nulo o cero."),
    "DATO_INCOMPLETO": (
        "El registro carece de algunas variables; las presentes cumplen los controles.",
        "Sensor no instalado, desconectado o dado de baja en la estación.",
        "Utilizar las variables presentes. La calidad individual consta en el archivo de mediciones."),
    "ERROR_FORMATO": (
        "El registro presenta una estructura o un tipo de dato no válido.",
        "Transmisión truncada, error del sistema de registro o edición manual.",
        "Examinar el registro original y consultar al proveedor de los datos."),
    "FUERA_DE_RANGO": (
        "El valor excede el rango físicamente posible de la variable.",
        "Falla o descalibración del sensor, unidad incorrecta o alteración del dato.",
        "Verificar la unidad. Si es correcta, excluir el valor y documentarlo."),
    "VALOR_INUSUAL": (
        "El valor es físicamente posible, pero excede el rango agronómico esperado o se aparta del histórico del sensor.",
        "Evento extremo real (helada, ola de calor, tormenta) o inicio de una falla.",
        "Contrastar con otras estaciones y con el manejo del lote antes de emitir un dictamen."),
    "VALOR_CONGELADO": (
        "El sensor registra un valor idéntico durante un período superior al admitido.",
        "Sensor detenido, sonda desconectada o reenvío del último valor almacenado.",
        "Inspeccionar el equipo y excluir el período de promedios y acumulados."),
    "DISCREPANTE": (
        "El valor difiere significativamente de la mediana de los sensores en el mismo instante.",
        "Deriva de calibración, ubicación inadecuada, microclima o alteración de los datos.",
        "Verificar ubicación y calibración. Analizar la deriva en la comparación entre sensores."),
    "INCOHERENTE": (
        "Dos variables del registro son mutuamente incompatibles (por ejemplo, mínima superior a máxima).",
        "Columnas intercambiadas, diferencias de calibración o alteración de los datos.",
        "Verificar ambas variables: el control no determina cuál es incorrecta."),
    "SALTO_ANOMALO": (
        "La variación respecto de la lectura anterior excede el máximo admitido.",
        "Falla eléctrica, reubicación del sensor, evento extremo o alteración del dato.",
        "Contrastar con una fuente independiente del mismo período."),
    "DUPLICADO_O_REPLAY": (
        "El registro reitera una lectura anterior, o existen valores distintos para un mismo instante.",
        "Retransmisión de red, suscripción múltiple, copia manual o ataque de repetición (replay).",
        "Conservar una única instancia. Ante valores distintos, verificar la fuente antes de seleccionar."),
    "ERROR_TIMESTAMP": (
        "La marca temporal está ausente, no es interpretable, es futura o altera el orden cronológico.",
        "Reloj del equipo desconfigurado, reinicio del dispositivo o inserción de registros.",
        "Excluir del análisis temporal hasta determinar la fecha correcta."),
}


@dataclass
class Resultado:
    filas: pd.DataFrame        # una por registro original
    mediciones: pd.DataFrame   # una por variable de cada registro
    resumen: pd.DataFrame
    huecos: list = field(default_factory=list)
    avisos: list = field(default_factory=list)
    cobertura: list = field(default_factory=list)  # (variable, regla, evaluada)
    coherencias: list = field(default_factory=list)   # comparaciones entre variables que se aplicaron
    completitud: list = field(default_factory=list)   # por sensor
    calidad_variables: pd.DataFrame = None            # por sensor y variable
    vecinos: list = field(default_factory=list)       # comparación entre sensores
    distancias: list = field(default_factory=list)    # entre estaciones con coordenadas


def auditar(tabla, mapeo, config, ahora=None, avance=None):
    """avance (opcional) recibe (fracción de 0 a 1, etapa) para informar el progreso."""
    avance = avance or (lambda _f, _e: None)
    ahora = pd.Timestamp(ahora or pd.Timestamp.now("UTC").tz_localize(None))
    datos = tabla.datos.reset_index(drop=True)
    avisos = list(mapeo.avisos)
    problemas = [[] for _ in range(len(datos))]    # por fila: (categoría, motivo)

    for i, motivo in tabla.errores.items():
        problemas[i].append(("ERROR_FORMATO", motivo))

    # --- identificación del sensor
    if mapeo.id_sensor:
        sensor = datos[mapeo.id_sensor].astype(str).str.strip()
        for i in datos.index[es_faltante(datos[mapeo.id_sensor], config)]:
            problemas[i].append(("ERROR_FORMATO", "identificador de sensor ausente"))
    else:
        sensor = pd.Series(tabla.id_fijo or "SIN_ID", index=datos.index)
        avisos.append(f"Sensor identificado por la ficha de metadatos: {limpio(tabla.id_fijo, 60)}." if tabla.id_fijo else
                      "El archivo no identifica al sensor: se procesó como fuente única.")

    # --- fechas
    avance(0.05, "Control de marcas temporales")
    if mapeo.fecha:
        fechas, originales, extra = armar_fechas(datos, mapeo.fecha)
        avisos += extra
        _revisar_fechas(fechas, originales, sensor, config, ahora, problemas, avisos)
    else:
        fechas = pd.Series(pd.NaT, index=datos.index, dtype="datetime64[us]")
        avisos.append("LIMITACIÓN: sin marca temporal no es posible controlar duplicados, "
                      "orden ni períodos sin registro. Las variaciones se evalúan según el orden del archivo.")

    # --- valores
    avance(0.25, "Control de valores")
    mediciones, cobertura = _tabla_mediciones(datos, mapeo, config, sensor, fechas, avisos)
    # Una variable que un sensor nunca midió no se cuenta como faltante en ese sensor (auditoría conjunta).
    if len(mediciones) and mediciones["sensor"].nunique() > 1:
        nunca = mediciones.groupby(["sensor", "variable"])["faltante"].transform("all")
        for (s, v), _ in mediciones[nunca].groupby(["sensor", "variable"]):
            avisos.append(f"El sensor {limpio(s, 40)} no tiene datos de {limpio(v, 60)}: esa variable no se evaluó para ese sensor.")
        mediciones = mediciones[~nunca].reset_index(drop=True)
    _revisar_valores(mediciones, config)
    coherencias, vecinos = [], []
    avance(0.5, "Controles agronómicos")
    if len(mediciones):
        controles.valor_congelado(mediciones, PRIORIDAD)
        controles.valor_inusual(mediciones, PRIORIDAD)
        controles.fuera_de_lo_habitual(mediciones, PRIORIDAD, config["general"].get("habitual_desvios", 8))
        vecinos = controles.comparar_sensores(mediciones, PRIORIDAD)
        coherencias = controles.incoherencias(mediciones, mapeo, config, PRIORIDAD)

    # --- duplicados y repeticiones
    avance(0.7, "Control de duplicados y replay")
    if mapeo.fecha and len(mediciones):
        _revisar_duplicados(mediciones, mapeo, fechas, sensor, config, problemas, avisos)

    # Problemas de la fila entera (fecha, duplicado, formato): inhabilitan todas sus mediciones.
    de_fila = {i: "; ".join(motivo for _, motivo in lista) for i, lista in enumerate(problemas)
               if any(CALIDAD[c] == "NO_APTO" for c, _ in lista)}

    # --- de las mediciones a las filas
    faltantes = mediciones[mediciones["categoria"] == "DATO_FALTANTE"]
    por_fila = mediciones.groupby("fila").size()
    for fila, g in faltantes.groupby("fila"):
        if len(g) == por_fila[fila]:
            problemas[fila].append(("DATO_FALTANTE", "registro sin datos" if len(g) > 1 else
                                    f"{g['variable'].iloc[0]}: {g['motivo'].iloc[0]}"))
        else:
            nombres = ", ".join(limpio(v, 40) for v in g["variable"].head(4)) + ("..." if len(g) > 4 else "")
            problemas[fila].append(("DATO_INCOMPLETO", f"{len(g)} de {por_fila[fila]} variables ausentes: {nombres}"))
    malas = mediciones[~mediciones["categoria"].isin(["OK", "NO_EVALUADO", "DATO_FALTANTE"])]
    for fila, variable, categoria, motivo in malas[["fila", "variable", "categoria", "motivo"]].itertuples(index=False):
        for parte in motivo.split("; "):
            # Las incoherencias ya nombran a sus dos variables: así no se repiten por cada una.
            problemas[fila].append((categoria, parte if " es mayor que " in parte and categoria == "INCOHERENTE"
                                    and " (" in parte else f"{variable}: {parte}"))

    # --- y de las filas a las mediciones
    if len(mediciones):
        mediciones["calidad"] = mediciones["categoria"].map(CALIDAD).astype(object)
        afectadas = mediciones["fila"].isin(list(de_fila))
        mediciones.loc[afectadas, "calidad"] = "NO_APTO"
        mediciones.loc[afectadas, "motivo"] = [
            f"registro observado: {de_fila[f]}" + ("" if motivo in ("conforme", "sin reglas aplicables") else f"; {motivo}")
            for f, motivo in mediciones.loc[afectadas, ["fila", "motivo"]].itertuples(index=False)]

    evaluadas = mediciones[mediciones["categoria"] != "NO_EVALUADO"].groupby("fila").size()
    totales = mediciones.groupby("fila").size()
    categorias, motivos = [], []
    for i, lista in enumerate(problemas):
        if lista:
            lista.sort(key=lambda p: PRIORIDAD[p[0]])
            categorias.append(lista[0][0])
            motivos.append("; ".join(dict.fromkeys(m for _, m in lista)))
            continue
        cantidad, total = int(evaluadas.get(i, 0)), int(totales.get(i, 0))
        if cantidad == 0:
            categorias.append("NO_EVALUADO")
            motivos.append("sin reglas aplicables")
        else:
            categorias.append("OK")
            motivos.append("conforme" if cantidad == total
                           else f"conforme en {cantidad} de {total} variables; las restantes carecen de reglas")

    filas = pd.DataFrame({
        "numero_fila": tabla.numeros_fila,
        "timestamp": fechas.map(lambda f: None if pd.isna(f) else f.isoformat()).astype(object),
        "id_sensor": sensor.map(lambda s: limpio(s, 60)), "categoria": categorias,
        "calidad": [CALIDAD[c] for c in categorias], "motivo": motivos,
    })
    for v in vecinos:
        if v["posible_deriva"]:
            avisos.append(f"POSIBLE DERIVA: '{limpio(v['id_sensor'], 40)}' presenta una deriva de {v['deriva']:g} respecto de los demás sensores en "
                          f"'{limpio(v['variable'], 40)}'. Se recomienda verificar su calibración.")
    conteo = filas["categoria"].value_counts()
    resumen = pd.DataFrame({"categoria": CATEGORIAS, "cantidad": [int(conteo.get(c, 0)) for c in CATEGORIAS]})
    resumen["porcentaje"] = (resumen["cantidad"] / len(filas) * 100).round(2)
    # Las marcas temporales inválidas (futuras o fuera de orden) no cuentan para huecos ni completitud.
    fechas_validas = fechas.where(filas["categoria"].ne("ERROR_TIMESTAMP").to_numpy())
    huecos = _buscar_huecos(fechas_validas, sensor, config)
    return Resultado(filas, mediciones, resumen, huecos, avisos, cobertura, coherencias,
                     controles.completitud(fechas_validas, sensor), controles.calidad_por_variable(mediciones), vecinos)


def _revisar_fechas(fechas, originales, sensor, config, ahora, problemas, avisos):
    limite = ahora + pd.Timedelta(hours=config["general"]["tolerancia_futuro_horas"])
    for i in fechas.index[fechas.isna()]:
        texto = originales[i].strip(" -")
        if not texto and any(c == "ERROR_FORMATO" for c, _ in problemas[i]):
            continue    # mensaje truncado: la causa es el formato, no la fecha
        problemas[i].append(("ERROR_TIMESTAMP", f"marca temporal no interpretable: '{limpio(texto, 40)}'" if texto else "marca temporal ausente"))
    futuras = fechas > limite
    for i in fechas.index[futuras]:
        problemas[i].append(("ERROR_TIMESTAMP", f"marca temporal futura: {fechas[i]}"))

    # Orden: se respeta el sentido del archivo (hay descargas del más nuevo al más viejo).
    for nombre, grupo in fechas[fechas.notna() & ~futuras].groupby(sensor):
        cambios = grupo.diff().dt.total_seconds()
        suben, bajan = int((cambios > 0).sum()), int((cambios < 0).sum())
        if suben + bajan < 3 or min(suben, bajan) == 0:
            continue
        if max(suben, bajan) < 0.9 * (suben + bajan):
            avisos.append(f"Registros sin orden cronológico (sensor {nombre}): no se controló la secuencia.")
            continue
        al_reves = cambios < 0 if suben > bajan else cambios > 0
        sentido = "retrocede" if suben > bajan else "avanza en un archivo descendente"
        for i in grupo.index[al_reves]:
            problemas[i].append(("ERROR_TIMESTAMP",
                                 f"la marca temporal {grupo[i]} {sentido} respecto de la lectura anterior"))


def _buscar_huecos(fechas, sensor, config):
    """Períodos sin lecturas. No son filas, por eso van al reporte y no a una categoría."""
    huecos = []
    for nombre, grupo in fechas.dropna().groupby(sensor):
        orden = grupo.drop_duplicates().sort_values()
        pasos = orden.diff().dropna()
        if len(pasos) < 3:
            continue
        habitual = pasos.median()
        for i in pasos.index[pasos > habitual * config["general"]["hueco_factor"]]:
            faltan = max(1, round(pasos[i] / habitual) - 1)
            huecos.append((nombre, orden[i] - pasos[i], orden[i], faltan))
    return huecos


def _tabla_mediciones(datos, mapeo, config, sensor, fechas, avisos):
    """Pasa de una columna por variable a una fila por medición."""
    partes, cobertura = [], []

    def agregar(filas, variable, textos, regla, fija):
        faltante = es_faltante(textos, config)
        numeros = a_numero(textos, faltante)
        if faltante.all():
            avisos.append(f"La columna '{variable}' no contiene datos: no fue evaluada.")
            cobertura.append((variable, None, False))
            return
        if regla is not None and not fija:
            minimo = regla.get("min") if regla.get("min") is not None else float("-inf")
            maximo = regla.get("max") if regla.get("max") is not None else float("inf")
            validos = numeros.dropna()
            fuera = ((validos < minimo) | (validos > maximo)).mean() if len(validos) else 0
            if fuera > 0.5:
                avisos.append(
                    f"ATENCIÓN: {fuera:.0%} de '{variable}' excede el rango físico ({minimo} a {maximo}). "
                    "Posible diferencia de unidad o falla general del sensor. En el primer caso, reasignar la variable "
                    "en la configuración de columnas.")
        partes.append(pd.DataFrame({
            "fila": filas, "sensor": sensor.loc[filas].values, "fecha": fechas.loc[filas].values,
            "variable": variable, "valor_original": textos.values, "valor_numerico": numeros.values,
            "faltante": faltante.values, "con_regla": regla is not None,
            **{campo: (regla or {}).get(campo) for campo in CAMPOS_NUMERICOS},
        }))
        cobertura.append((variable, regla, regla is not None))

    for columna, (_, regla) in mapeo.variables.items():
        agregar(datos.index, columna, datos[columna], regla, columna in mapeo.fijas)
    if mapeo.valor:
        for tipo, grupo in datos.groupby(datos[mapeo.tipo].astype(str).str.strip()):
            _, regla = buscar_variable(tipo, mapeo.catalogo)
            agregar(grupo.index, tipo or "(sin especificar)", grupo[mapeo.valor], regla, False)

    columnas = ["fila", "sensor", "fecha", "variable", "valor_original", "valor_numerico",
                "faltante", "con_regla", *CAMPOS_NUMERICOS]
    if not partes:
        avisos.append("El archivo no contiene columnas numéricas evaluables.")
        return pd.DataFrame(columns=columnas + ["categoria", "motivo", "calidad"]), cobertura
    for parte in partes:
        for columna in CAMPOS_NUMERICOS:
            parte[columna] = pd.to_numeric(parte[columna], errors="coerce").astype(float)
    return pd.concat(partes, ignore_index=True), cobertura


def _revisar_valores(m, config):
    """Asigna categoría y motivo a cada medición (modifica la tabla m)."""
    if not len(m):
        return
    m["categoria"] = m["con_regla"].map({True: "OK", False: "NO_EVALUADO"}).astype(object)
    m["motivo"] = m["con_regla"].map({True: "conforme", False: "sin reglas aplicables"}).astype(object)

    def marcar(mascara, categoria, motivos):
        m.loc[mascara, "categoria"] = categoria
        m.loc[mascara, "motivo"] = motivos

    faltante = m["faltante"]
    marcar(faltante, "DATO_FALTANTE",
           [f"código de ausencia ('{limpio(t, 20)}')" if t.strip() else "valor ausente" for t in m.loc[faltante, "valor_original"].astype(str)])
    ilegible = m["valor_numerico"].isna() & ~faltante
    marcar(ilegible, "ERROR_FORMATO",
           [f"valor no numérico: '{limpio(t, 40)}'" for t in m.loc[ilegible, "valor_original"].astype(str)])

    bajo, alto = m["valor_numerico"] < m["min"], m["valor_numerico"] > m["max"]
    marcar(bajo, "FUERA_DE_RANGO",
           [f"{v:g} es inferior al límite físico {t:g}" for v, t in m.loc[bajo, ["valor_numerico", "min"]].values])
    marcar(alto, "FUERA_DE_RANGO",
           [f"{v:g} excede el límite físico {t:g}" for v, t in m.loc[alto, ["valor_numerico", "max"]].values])

    # Saltos: se comparan solo lecturas creíbles y seguidas del mismo sensor y variable.
    candidatas = m[(m["categoria"] == "OK") & m["salto_max"].notna()]
    if not len(candidatas):
        return
    candidatas = candidatas.sort_values("fecha", kind="stable", na_position="last")
    if m["fecha"].notna().any():
        candidatas = candidatas[candidatas["fecha"].notna()]
    grupos = candidatas.groupby(["sensor", "variable"], sort=False)
    anterior = grupos["valor_numerico"].shift()
    tiempo = grupos["fecha"].diff().dt.total_seconds()
    habitual = tiempo.where(tiempo > 0).groupby([candidatas["sensor"], candidatas["variable"]]).transform("median")
    # Después de un hueco grande, un cambio brusco es esperable.
    seguidas = ~(tiempo > habitual * config["general"]["salto_no_aplica_si_hueco_mayor_a"])
    salto = (candidatas["valor_numerico"] - anterior).abs()
    marcadas = candidatas.index[(salto > candidatas["salto_max"]) & seguidas]
    # Tras un pico aislado, volver al nivel previo es normal: se marca solo el pico.
    ultima, previa = grupos["motivo"].transform(lambda s: s.index.to_series().shift()), grupos["valor_numerico"].shift(2)
    saltos = set()
    for i in marcadas:
        if ultima[i] in saltos and abs(m.at[i, "valor_numerico"] - previa[i]) <= m.at[i, "salto_max"]:
            continue
        saltos.add(i)
        m.at[i, "categoria"] = "SALTO_ANOMALO"
        m.at[i, "motivo"] = (f"variación de {anterior[i]:g} a {m.at[i, 'valor_numerico']:g} "
                             f"(máximo admitido: {m.at[i, 'salto_max']:g})")


def _revisar_duplicados(m, mapeo, fechas, sensor, config, problemas, avisos):
    # Firma de cada fila para comparar lecturas (25.0 y 25 son iguales).
    valores = m["valor_numerico"].map(repr).where(m["valor_numerico"].notna(), m["valor_original"].astype(str))
    piezas = m["variable"].astype(str) + "=" + valores
    firma = piezas.groupby(m["fila"]).agg("|".join).reindex(fechas.index)
    tipo = (m.groupby("fila")["variable"].first().reindex(fechas.index).fillna("")
            if mapeo.valor and not mapeo.variables else pd.Series("", index=fechas.index))
    base = pd.DataFrame({"sensor": sensor, "fecha": fechas, "tipo": tipo, "firma": firma}).dropna()
    if not len(base):
        return

    # 1. Copia exacta: misma fecha, mismo sensor y mismos valores.
    exactas = base.duplicated(keep="first")
    primera = base.reset_index().groupby(["sensor", "fecha", "tipo", "firma"])["index"].transform("first").values
    primera = pd.Series(primera, index=base.index)
    for i in base.index[exactas]:
        problemas[i].append(("DUPLICADO_O_REPLAY", f"copia exacta de la lectura del {base.at[i, 'fecha']} "
                                                   f"(registro {primera[i] + 1} de los datos)"))

    # 2. Conflicto: mismo momento y sensor, pero valores distintos.
    unicas = base[~exactas]
    conflicto = unicas.duplicated(["sensor", "fecha", "tipo"], keep=False)
    if conflicto.mean() > 0.5:
        avisos.append("La mayoría de los registros comparte marca temporal: es probable que existan varios sensores "
                      "sin identificar. Se requiere indicar el identificador del sensor. No se controlaron conflictos.")
    else:
        for i in unicas.index[conflicto]:
            problemas[i].append(("DUPLICADO_O_REPLAY",
                                 f"valores distintos para un mismo instante ({base.at[i, 'fecha']})"))

    # 3. Replay: una secuencia de lecturas reaparece igual con otra fecha.
    general = config["general"]
    for (_, _), grupo in unicas.groupby(["sensor", "tipo"], sort=False):
        grupo = grupo.sort_values("fecha", kind="stable")
        firmas = grupo["firma"].tolist()
        por_fila = firmas[0].count("|") + 1
        if por_fila >= 4:    # muchas variables: coincidir por azar es muy difícil
            largo, minimo = general["replay_filas_bloque_multivariable"], general["replay_min_distintas_multivariable"]
        else:
            largo, minimo = general["replay_filas_bloque"], general["replay_min_distintas"]
        vistos, repetidas = {}, {}
        for inicio in range(len(firmas) - largo + 1):
            bloque = tuple(firmas[inicio:inicio + largo])
            if len(set(bloque)) < minimo:
                continue    # tramo casi constante: repetirse es normal
            previo = vistos.setdefault(bloque, inicio)
            if previo + largo <= inicio:
                for paso in range(largo):
                    repetidas[inicio + paso] = previo + paso
        for posicion, previa in repetidas.items():
            problemas[grupo.index[posicion]].append((
                "DUPLICADO_O_REPLAY",
                f"secuencia idéntica a la registrada desde {grupo['fecha'].iloc[previa]}: posible repetición"))
