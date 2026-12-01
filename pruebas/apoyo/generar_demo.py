"""Genera telemetría de prueba con fallas y ataques conocidos.

Uso: uv run pruebas/apoyo/generar_demo.py
"""

import json
import math
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
DESTINO = RAIZ / "datos" / "demo"
INICIO = datetime(2026, 11, 20, 0, 0, 0)
PASO = timedelta(minutes=10)
LECTURAS = 3 * 24 * 6          # tres días cada diez minutos
SENSORES = ("NODO-01", "NODO-02", "NODO-03")


def mensaje(sensor, tipo, valor, momento, unidad):
    cuerpo = {"sensor_id": sensor, "tipo": tipo, "valor": valor, "unidad": unidad,
                "timestamp": momento if isinstance(momento, str) else momento.isoformat(timespec="seconds")}
    return json.dumps(cuerpo, ensure_ascii=False)


def main():
    azar = random.Random(7)
    lineas = ["Conectado al broker MQTT: localhost", "Suscrito al tópico: lote7/telemetria"]
    clave = ["Manipulaciones introducidas (categoría esperada en la auditoría):"]
    eventos = []
    for k in range(LECTURAS):
        momento = INICIO + PASO * k
        hora = k / 6
        for n, sensor in enumerate(SENSORES):
            temperatura = 21 + 7 * math.sin((hora - 9) / 24 * 2 * math.pi) + azar.gauss(0, 0.25) + n * 0.2
            humedad = 65 - 18 * math.sin((hora - 9) / 24 * 2 * math.pi) + azar.gauss(0, 1.2)
            if sensor == "NODO-03":                        # deriva de calibración: +5 °C en tres días
                temperatura += 5 * k / LECTURAS
            if sensor == "NODO-02" and 150 <= k < 150 + 6 * 30:   # señal congelada durante 30 horas
                temperatura = 18.4
            eventos.append((momento, sensor, "temperatura", round(temperatura, 2), "°C"))
            eventos.append((momento, sensor, "humedad", round(min(100, max(0, humedad)), 1), "%"))

    def linea(i, prefijo="[LOCAL] Recibido en lote7/telemetria"):
        momento, sensor, tipo, valor, unidad = eventos[i]
        return f"{prefijo}: {mensaje(sensor, tipo, valor, momento, unidad)}"

    replay_desde, replay_largo = 200 * 6, 24          # se retransmite un tramo de NODO-01 con marcas nuevas
    tramo = [e for e in eventos[replay_desde:replay_desde + 200] if e[1] == "NODO-01" and e[2] == "temperatura"][:replay_largo]
    for i in range(len(eventos)):
        momento, sensor, tipo, valor, unidad = eventos[i]
        if i == 900:
            lineas.append(f"[LOCAL] Recibido en lote7/telemetria: {mensaje(sensor, tipo, 85.0, momento, unidad)}")
            clave.append(f"- {sensor} {momento:%d/%m %H:%M}: temperatura 85 °C (FUERA_DE_RANGO)")
            continue
        if i == 1500:
            lineas.append(f"[LOCAL] Recibido en lote7/telemetria: {mensaje(sensor, tipo, valor, '2031-01-01T00:00:00', unidad)}")
            clave.append(f"- {sensor}: marca temporal 2031-01-01 (ERROR_TIMESTAMP, fecha futura)")
            continue
        if i == 1800:
            lineas.append(f"[LOCAL] Recibido en lote7/telemetria: {mensaje(sensor, tipo, valor, '2026-13-45T25:00:00', unidad)}")
            clave.append(f"- {sensor}: marca temporal 2026-13-45 (ERROR_TIMESTAMP, no interpretable)")
            continue
        if i == 2100:
            texto = mensaje(sensor, tipo, valor, momento, unidad)
            lineas.append(f"[LOCAL] Recibido en lote7/telemetria: {texto[:len(texto) // 2]}")
            clave.append(f"- {sensor} {momento:%d/%m %H:%M}: mensaje truncado en la transmisión (ERROR_FORMATO)")
            continue
        lineas.append(linea(i))
        if i in (600, 601, 602, 2400):
            # Suscripción al broker local y al remoto: el mismo mensaje llega dos veces.
            lineas.append(linea(i, "[REMOTO] Recibido en lote7/telemetria"))
            clave.append(f"- {sensor} {momento:%d/%m %H:%M}: mensaje recibido dos veces (DUPLICADO_O_REPLAY, copia exacta)")
        if i == 2300:
            atras = momento - timedelta(hours=6)
            lineas.append(f"[LOCAL] Recibido en lote7/telemetria: {mensaje(sensor, tipo, valor, atras, unidad)}")
            clave.append(f"- {sensor}: lectura con marca {atras:%d/%m %H:%M} insertada fuera de orden (ERROR_TIMESTAMP o duplicado)")
    # Ataque de repetición: el tramo grabado se reenvía al final con marcas temporales nuevas.
    ultimo = INICIO + PASO * LECTURAS
    for j, (_, sensor, tipo, valor, unidad) in enumerate(tramo):
        lineas.append(f"[LOCAL] Recibido en lote7/telemetria: {mensaje(sensor, tipo, valor, ultimo + PASO * j, unidad)}")
    clave.append(f"- NODO-01: {len(tramo)} lecturas de temperatura retransmitidas con marcas nuevas desde {ultimo:%d/%m %H:%M} "
                    "(DUPLICADO_O_REPLAY, secuencia idéntica)")
    clave.append("- NODO-02: temperatura constante 18.4 °C durante 30 horas (VALOR_CONGELADO)")
    clave.append("- NODO-03: deriva de +5 °C en tres días respecto de los demás nodos (DISCREPANTE y aviso de posible deriva,")
    clave.append("  con el perfil de demostración que define una discrepancia máxima de 3 °C)")
    lineas.append("Desconectado del broker")

    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "telemetria_simulador_manipulada.log").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    (DESTINO / "clave_manipulaciones.txt").write_text("\n".join(clave) + "\n", encoding="utf-8")
    perfil = {"nombre": "Demostración telemetría IoT", "autor": "Prueba de la aplicación",
                "descripcion": "Nodos de un mismo lote. Habilita la comparación entre sensores con una discrepancia máxima de 3 °C.",
                "catalogo": {"temperatura_aire": {"unidad": "°C", "min": -30, "max": 55, "salto_max": 20, "horas_sin_cambio": 6,
                                                "diferencia_vecinos": 3, "fuente": "Valores de demostración",
                                                "buscar": ["temp", "temperatur*"], "excluir": ["f", "fahrenheit", "k", "kelvin"]}}}
    (DESTINO / "perfil_demostracion.json").write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generado en {DESTINO}: {len(lineas)} líneas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
