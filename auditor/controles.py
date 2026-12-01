"""Controles con criterio biológico y agronómico."""

import math

import pandas as pd

from .reglas import buscar_variable, palabras

MIN_LECTURAS_CONGELADO = 6

MINIMA = {"min", "minima", "minimo", "minimum", "mn"}
MEDIA = {"med", "media", "medio", "mean", "avg", "prom", "promedio", "average"}
MAXIMA = {"max", "maxima", "maximo", "maximum", "mx"}


def marcar(m, prioridad, indice, categoria, motivo):
    """Anota el problema. Si la medición ya tenía uno más grave, suma el motivo sin cambiar la categoría."""
    if prioridad[categoria] < prioridad[m.at[indice, "categoria"]]:
        previo = "" if m.at[indice, "categoria"] in ("OK", "NO_EVALUADO") else "; " + m.at[indice, "motivo"]
        m.at[indice, "categoria"] = categoria
        m.at[indice, "motivo"] = motivo + previo
    else:
        m.at[indice, "motivo"] += "; " + motivo


def valor_congelado(m, prioridad):
    """El sensor repite exactamente el mismo valor durante más tiempo del aceptable."""
    c = m[m["horas_sin_cambio"].notna() & m["valor_numerico"].notna() & m["fecha"].notna()
          & ~m["categoria"].isin(["FUERA_DE_RANGO", "NO_EVALUADO"])]
    # En el tope de la escala (humedad 100 %, viento 0) repetirse es normal.
    c = c[(c["valor_numerico"] != c["min"]) & (c["valor_numerico"] != c["max"])]
    if not len(c):
        return
    c = c.sort_values(["sensor", "variable", "fecha"], kind="stable")
    mismo = ((c["valor_numerico"] == c["valor_numerico"].shift()) & (c["sensor"] == c["sensor"].shift())
             & (c["variable"] == c["variable"].shift()))
    racha = (~mismo).cumsum()
    grupos = c.groupby(racha)
    horas = (grupos["fecha"].transform("max") - grupos["fecha"].transform("min")).dt.total_seconds() / 3600
    lecturas = grupos["fecha"].transform("nunique")
    for i in c.index[(horas >= c["horas_sin_cambio"]) & (lecturas >= MIN_LECTURAS_CONGELADO)]:
        marcar(m, prioridad, i, "VALOR_CONGELADO",
               f"valor constante de {m.at[i, 'valor_numerico']:g} durante {horas[i]:.0f} horas ({lecturas[i]} lecturas)")


def valor_inusual(m, prioridad):
    """Fuera de lo esperado para el cultivo o la zona, pero físicamente posible."""
    creible = m["valor_numerico"].notna() & ~m["categoria"].isin(["FUERA_DE_RANGO", "NO_EVALUADO"])
    for lado, campo, texto in ((m["valor_numerico"] < m["min_esperado"], "min_esperado", "inferior al límite agronómico"),
                               (m["valor_numerico"] > m["max_esperado"], "max_esperado", "superior al límite agronómico")):
        for i in m.index[creible & lado]:
            marcar(m, prioridad, i, "VALOR_INUSUAL", f"{m.at[i, 'valor_numerico']:g} es {texto} ({m.at[i, campo]:g})")


MIN_LECTURAS_MES, MIN_LECTURAS_TOTAL = 60, 100


def fuera_de_lo_habitual(m, prioridad, desvios):
    """Compara cada valor con la historia del mismo sensor, en el mismo mes del año."""
    c = m[m["valor_numerico"].notna() & m["fecha"].notna() & m["salto_max"].notna()
          & ~m["categoria"].isin(["FUERA_DE_RANGO", "NO_EVALUADO"])]
    for _, g in c.groupby(["sensor", "variable"], sort=False):
        # Por mes solo si hay más de un año de datos; si no, "el mes" sería la serie misma.
        por_mes = g["fecha"].max() - g["fecha"].min() > pd.Timedelta(days=550)
        for mes, h in g.groupby(g["fecha"].dt.month) if por_mes else [(None, g)]:
            # En un mes con pocos datos se compara con toda la historia del sensor.
            base = h if mes is None or len(h) >= MIN_LECTURAS_MES else g
            if len(base) < MIN_LECTURAS_TOTAL and base is g:
                continue
            valores = base["valor_numerico"]
            centro = valores.median()
            escala = 1.4826 * (valores - centro).abs().median()
            if not escala > 0:
                continue
            lejos = (h["valor_numerico"] - centro).abs() > desvios * escala
            cuando = " para el mes" if base is h and mes else ""
            for i in h.index[lejos]:
                marcar(m, prioridad, i, "VALOR_INUSUAL",
                       f"{m.at[i, 'valor_numerico']:g} es atípico respecto del histórico del sensor{cuando} (mediana {centro:.4g})")


MIN_SENSORES = 3    # con dos no se puede saber cuál de los dos está mal


def comparar_sensores(m, prioridad):
    """Compara cada sensor con los demás sensores de la misma variable, en el mismo instante."""
    resumen = []
    # Un sensor fuera de rango o congelado no sirve de referencia: desplazaría la mediana.
    sirve = m[m["valor_numerico"].notna() & m["fecha"].notna() & ~m["categoria"].isin(["FUERA_DE_RANGO", "VALOR_CONGELADO"])]
    for variable, g in sirve.groupby("variable", sort=False):
        cantidad = g["sensor"].nunique()
        if cantidad < 2:
            continue
        # Los relojes no coinciden al segundo: se agrupa según la frecuencia habitual.
        pasos = g.sort_values("fecha").groupby("sensor")["fecha"].diff().dt.total_seconds()
        paso = pasos[pasos > 0].median()
        if not paso > 0:
            continue
        momento = ((g["fecha"] - g["fecha"].min()).dt.total_seconds() / paso).round()
        minimo = 2 if cantidad == 2 else MIN_SENSORES
        presentes = g.groupby(momento)["sensor"].transform("nunique")
        g, momento = g[presentes >= minimo], momento[presentes >= minimo]
        if not len(g):
            continue
        limite = g["diferencia_vecinos"].iloc[0]
        if cantidad == 2:
            # Par de sensores: la referencia de cada uno es el otro.
            total = g.groupby(momento)["valor_numerico"].transform("sum")
            otro = total - g["valor_numerico"]
            desvio = g["valor_numerico"] - otro
            nombres = list(g["sensor"].unique())
            referencias = {s: f"diferencia con {nombres[1 - nombres.index(s)]}" for s in nombres}
            limite = float("nan")    # informativo: no se clasifica
        else:
            mediana = g.groupby(momento)["valor_numerico"].transform("median")
            desvio = g["valor_numerico"] - mediana
            referencias = {s: f"mediana de {cantidad} sensores" for s in g["sensor"].unique()}
            for i in g.index[desvio.abs() > limite] if limite == limite else ():
                marcar(m, prioridad, i, "DISCREPANTE",
                       f"{m.at[i, 'valor_numerico']:g} difiere {abs(desvio[i]):.4g} de la mediana de los sensores ({mediana[i]:g})")

        for sensor, d in desvio.groupby(g["sensor"], sort=False):
            d = d[g.loc[d.index, "fecha"].sort_values(kind="stable").index]
            cuarto = len(d) // 4
            deriva = float(d.iloc[-cuarto:].median() - d.iloc[:cuarto].median()) if cuarto >= 5 else None
            resumen.append({
                "id_sensor": sensor, "variable": variable, "comparaciones": len(d), "desvio": round(float(d.median()), 4),
                "deriva": None if deriva is None else round(deriva, 4),
                "limite": float(limite) if limite == limite else None,
                # Se avisa antes de superar el límite: a la mitad ya conviene revisar el equipo.
                "posible_deriva": int(deriva is not None and limite == limite and abs(deriva) > limite / 2),
                "referencia": referencias[sensor]})
    return resumen


def distancias(fichas, sensores, maximo_km):
    """Distancia entre cada par de sensores con coordenadas en su ficha (fórmula del haversine)."""
    from .exportar import normalizar_ficha

    ubicaciones = {}
    for sensor in sensores:
        ficha = normalizar_ficha(fichas.get(sensor, {}))
        if isinstance(ficha.get("latitud"), float) and isinstance(ficha.get("longitud"), float):
            ubicaciones[sensor] = (ficha["latitud"], ficha["longitud"])
    resultado, avisos = [], []
    nombres = list(ubicaciones)
    for i, a in enumerate(nombres):
        for b in nombres[i + 1:]:
            (la1, lo1), (la2, lo2) = (tuple(math.radians(x) for x in ubicaciones[s]) for s in (a, b))
            h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
            km = round(2 * 6371.0 * math.asin(math.sqrt(h)), 1)
            resultado.append({"sensor_a": a, "sensor_b": b, "km": km, "comparable": int(km <= maximo_km)})
    lejanas = [d for d in resultado if not d["comparable"]]
    if lejanas:
        avisos.append(f"COMPARACIÓN ENTRE SENSORES: {len(lejanas)} par(es) de estaciones superan {maximo_km:g} km de distancia "
                      f"(máximo {max(d['km'] for d in lejanas):g} km). Las diferencias pueden ser climáticas y no deberse a fallas.")
    if len(sensores) > 1 and len(ubicaciones) < len(sensores):
        avisos.append("Sin coordenadas para todos los sensores: la comparabilidad de sus ubicaciones debe verificarse manualmente.")
    return resultado, avisos


def familia(columna):
    """'Temp_Suelo_Max' -> (('temp', 'suelo'), 'max'). Sin marca se toma como valor medio o instantáneo."""
    base, estadistico = [], "media"
    for palabra in palabras(columna):
        if palabra in ("tmin", "tmax", "tmed", "tmean"):
            base.append("t")
            palabra = palabra[1:]
        if palabra in MINIMA:
            estadistico = "min"
        elif palabra in MAXIMA:
            estadistico = "max"
        elif palabra in MEDIA:
            estadistico = "media"
        else:
            base.append(palabra)
    return tuple(base), estadistico


def reglas_de_coherencia(mapeo, config, presentes):
    """Lista de (columna menor, columna mayor, tolerancia, explicación)."""
    reglas, familias, repetidas = [], {}, set()
    for columna in (c for c in mapeo.variables if c in presentes):
        base, estadistico = familia(columna)
        if estadistico in familias.setdefault(base, {}):
            repetidas.add((base, estadistico))    # ambiguo: no se compara
        familias[base][estadistico] = columna
    for base, partes in familias.items():
        for menor, mayor in (("min", "media"), ("media", "max"), ("min", "max")):
            if menor in partes and mayor in partes and not {(base, menor), (base, mayor)} & repetidas:
                reglas.append((partes[menor], partes[mayor], 0.0, "debe cumplirse mínima ≤ media ≤ máxima"))

    for pedido in config.get("coherencias", []):
        menor, mayor = (_resolver(pedido[k], mapeo, presentes) for k in ("menor", "mayor"))
        if menor and mayor and menor != mayor:
            reglas.append((menor, mayor, float(pedido.get("tolerancia", 0)), pedido.get("explicacion", "")))
    return reglas


def _resolver(nombre, mapeo, presentes):
    """El nombre puede ser una columna exacta o una variable del catálogo (si hay una sola)."""
    if nombre in presentes:
        return nombre
    candidatas = []
    for columna, (variable, _) in mapeo.variables.items():
        if columna not in presentes:    # una columna vacía no sirve para comparar
            continue
        if variable not in mapeo.catalogo:
            variable, _ = buscar_variable(columna, mapeo.catalogo)
        if variable == nombre and familia(columna)[1] == "media":
            candidatas.append(columna)
    return candidatas[0] if len(candidatas) == 1 else None


def incoherencias(m, mapeo, config, prioridad):
    """Compara variables de un mismo registro. Devuelve las reglas que se pudieron aplicar."""
    reglas = reglas_de_coherencia(mapeo, config, set(m["variable"]))
    sirve = m[m["valor_numerico"].notna() & ~m["categoria"].isin(["DATO_FALTANTE", "ERROR_FORMATO"])]
    for menor, mayor, tolerancia, explicacion in reglas:
        a = sirve[sirve["variable"] == menor].set_index("fila")["valor_numerico"]
        b = sirve[sirve["variable"] == mayor].set_index("fila")["valor_numerico"]
        a, b = a.align(b, join="inner")
        filas = set(a.index[a > b + tolerancia])
        if not filas:
            continue
        for i in m.index[m["fila"].isin(filas) & m["variable"].isin([menor, mayor])]:
            f = m.at[i, "fila"]
            marcar(m, prioridad, i, "INCOHERENTE",
                   f"{menor} ({a[f]:g}) es mayor que {mayor} ({b[f]:g})" + (f": {explicacion}" if explicacion else ""))
    return reglas


def completitud(fechas, sensor):
    """Por sensor: cuántas lecturas se esperaban según su frecuencia y cuántas llegaron."""
    resultado = []
    for nombre, grupo in fechas.dropna().groupby(sensor):
        orden = grupo.drop_duplicates().sort_values()
        pasos = orden.diff().dropna()
        if len(pasos) < 3:
            continue
        paso = pasos.median()
        esperadas = round((orden.iloc[-1] - orden.iloc[0]) / paso) + 1
        resultado.append({
            "id_sensor": nombre, "desde": orden.iloc[0].isoformat(), "hasta": orden.iloc[-1].isoformat(),
            "frecuencia_minutos": round(paso.total_seconds() / 60, 2), "esperadas": int(esperadas),
            "recibidas": len(orden), "porcentaje": round(min(100.0, len(orden) / esperadas * 100), 2)})
    return resultado


def calidad_por_variable(m):
    """Por sensor y variable: qué parte es utilizable y qué valores toma."""
    filas = []
    for (sensor, variable), g in m.groupby(["sensor", "variable"], sort=False):
        cuenta = g["calidad"].value_counts()
        aptos = g.loc[g["calidad"] == "APTO", "valor_numerico"]
        filas.append({
            "id_sensor": sensor, "variable": variable, "total": len(g),
            "apto": int(cuenta.get("APTO", 0)), "revisar": int(cuenta.get("REVISAR", 0)),
            "no_apto": int(cuenta.get("NO_APTO", 0)), "faltante": int(cuenta.get("SIN_DATOS", 0)),
            "sin_evaluar": int(cuenta.get("SIN_EVALUAR", 0)),
            "porcentaje_apto": round(cuenta.get("APTO", 0) / len(g) * 100, 2),
            "minimo": None if aptos.empty else float(aptos.min()),
            "media": None if aptos.empty else float(round(aptos.mean(), 4)),
            "maximo": None if aptos.empty else float(aptos.max())})
    return pd.DataFrame(filas, columns=["id_sensor", "variable", "total", "apto", "revisar", "no_apto", "faltante", "sin_evaluar",
                                        "porcentaje_apto", "minimo", "media", "maximo"])
