"""Crea una copia de un dataset con errores conocidos y mide cuántos detecta la auditoría.

Uso: python pruebas/apoyo/sembrar_errores.py archivo [semilla]
"""

import csv
import random
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ))

from auditor import integridad                                     # noqa: E402
from auditor.ingesta import ErrorIngesta, leer_tablas              # noqa: E402
from auditor.perfiles import configuracion_completa                # noqa: E402
from auditor.proceso import auditar_archivo                        # noqa: E402
from auditor.reglas import ErrorConfig, detectar_mapeo            # noqa: E402

DESTINO = RAIZ / "datos" / "pruebas"
POR_TIPO = 5


def sembrar(tabla, mapeo, azar):
    """Devuelve (filas con errores, {posición: categoría esperada})."""
    columnas = list(tabla.datos.columns)
    filas = tabla.datos.values.tolist()
    con_regla = [c for c, (_, r) in mapeo.variables.items() if r and r.get("max") is not None]
    con_salto = [c for c in con_regla if mapeo.variables[c][1].get("salto_max")]
    if not con_regla or not mapeo.fecha or len(filas) < 200:
        raise SystemExit("Se necesitan al menos 200 filas, una fecha y una variable con reglas.")

    # Posiciones separadas entre sí para que un error no tape a otro.
    libres = list(range(20, len(filas) - 20, 6))
    azar.shuffle(libres)
    esperado, fecha = {}, [columnas.index(c) for c in mapeo.fecha.values()]

    def tomar():
        if not libres:
            raise SystemExit("El archivo es muy corto para sembrar todos los errores.")
        return libres.pop()

    for _ in range(POR_TIPO):
        i, c = tomar(), azar.choice(con_regla)
        filas[i][columnas.index(c)] = azar.choice(["", "-999"])
        esperado[i] = "DATO_INCOMPLETO" if len(mapeo.variables) > 1 else "DATO_FALTANTE"

        i, c = tomar(), azar.choice(con_regla)
        filas[i][columnas.index(c)] = "ERR#1"
        esperado[i] = "ERROR_FORMATO"

        i, c = tomar(), azar.choice(con_regla)
        filas[i][columnas.index(c)] = str(mapeo.variables[c][1]["max"] * 2 + 1)
        esperado[i] = "FUERA_DE_RANGO"

        i = tomar()
        filas[i][fecha[-1]] = "no-fecha"
        esperado[i] = "ERROR_TIMESTAMP"

        if con_salto:    # salto grande pero dentro del rango
            i, c = tomar(), azar.choice(con_salto)
            k, regla = columnas.index(c), mapeo.variables[c][1]
            actual = float(filas[i - 1][k].replace(",", "."))
            arriba = actual + regla["salto_max"] * 1.2
            nuevo = arriba if arriba <= regla["max"] else actual - regla["salto_max"] * 1.2
            if nuevo >= regla["min"]:
                filas[i][k] = f"{nuevo:.2f}"
                esperado[i] = "SALTO_ANOMALO"

    # Replay: 3 filas recuperan los valores de otro momento, con su propia fecha.
    if len(con_regla) >= 4:
        i = tomar()
        for paso in range(3):
            if i + paso not in esperado:
                for c in mapeo.variables:
                    filas[i + paso][columnas.index(c)] = tabla.datos.iloc[2 + paso][c]
                esperado[i + paso] = "DUPLICADO_O_REPLAY"

    # Copias exactas: se insertan de atrás para adelante y se corren las posiciones.
    origenes = sorted((tomar() for _ in range(POR_TIPO)), reverse=True)
    for origen in origenes:
        filas.insert(origen + 1, list(filas[origen]))
        esperado = {(p + 1 if p > origen else p): c for p, c in esperado.items()}
        esperado[origen + 1] = "DUPLICADO_O_REPLAY"
    return filas, esperado


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    origen, semilla = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 42
    try:
        config = configuracion_completa()
        tabla = leer_tablas(integridad.leer_original(origen), origen)[0]
        mapeo = detectar_mapeo(tabla.datos, config)
    except (OSError, ErrorIngesta, ErrorConfig) as error:
        print(f"No se pudo leer: {error}")
        return 1
    filas, esperado = sembrar(tabla, mapeo, random.Random(semilla))

    DESTINO.mkdir(exist_ok=True)
    marca = f"{origen.stem[:30]}_{datetime.now():%Y%m%d_%H%M%S}"
    copia, clave = DESTINO / f"{marca}_con_errores.csv", DESTINO / f"{marca}_respuestas.txt"
    with open(copia, "x", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([list(tabla.datos.columns)] + filas)
    with open(clave, "x", encoding="utf-8") as f:
        f.write("fila_del_archivo,categoria_esperada\n")
        f.writelines(f"{p + 2},{c}\n" for p, c in sorted(esperado.items()))

    hecha = auditar_archivo(copia, mapeo.perfil, fuente="copia de prueba con errores sembrados")[0]
    obtenido = hecha.resultado.filas["categoria"].tolist()

    print(f"Copia de prueba: {copia}\nRespuestas:      {clave}\nResultados:      {hecha.carpeta}\n")
    print(f"{'Error sembrado':<22}{'Cantidad':>9}{'Detectados':>12}{'Misma etiqueta':>16}")
    for categoria in sorted(set(esperado.values())):
        posiciones = [p for p, c in esperado.items() if c == categoria]
        detectados = sum(obtenido[p] not in ("OK", "NO_EVALUADO") for p in posiciones)
        exactos = sum(obtenido[p] == categoria for p in posiciones)
        print(f"{categoria:<22}{len(posiciones):>9}{detectados:>12}{exactos:>16}")
    extra = [i for i, c in enumerate(obtenido) if i not in esperado and c not in ("OK", "NO_EVALUADO")]
    print(f"\nFilas sin error sembrado que igual se marcaron: {len(extra)} de {len(obtenido) - len(esperado)}")
    for i in extra[:10]:
        print(f"  fila {i + 2}: {obtenido[i]} - {hecha.resultado.filas['motivo'][i]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
