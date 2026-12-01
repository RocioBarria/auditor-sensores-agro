"""Captura lecturas del simulador IoT (WebSocket) en un archivo de log.

Uso: python pruebas/apoyo/capturar_simulador.py [segundos] [carpeta del simulador]
El simulador no forma parte de este repositorio: por defecto se busca en docs/iot_repo.
"""

import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
REPO = RAIZ / "docs" / "iot_repo"
DESTINO = RAIZ / "datos" / "demo"
PUERTO = 8000    # es el que usa ws_client.py


def puerto_abierto():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PUERTO)) == 0


def terminar(proceso):
    if proceso and proceso.poll() is None:
        proceso.terminate()
        try:
            proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proceso.kill()


def main():
    global REPO
    segundos = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    if len(sys.argv) > 2:
        REPO = Path(sys.argv[2]).resolve()
    carpeta_bin = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    python = REPO / ".venv" / carpeta_bin
    if not python.exists():
        print(f"Falta el entorno del simulador. Seguí las instrucciones de {REPO / 'README.md'}")
        return 1
    if puerto_abierto():
        print(f"El puerto {PUERTO} está ocupado: cerrá el programa que lo usa y volvé a intentar.")
        return 1

    # DONTWRITEBYTECODE evita escribir archivos dentro del repositorio del simulador.
    entorno = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    DESTINO.mkdir(exist_ok=True)
    ruta = DESTINO / f"simulador_ws_{datetime.now():%Y%m%d_%H%M%S}.log"
    servidor = cliente = None
    try:
        servidor = subprocess.Popen(
            [str(python), "-m", "uvicorn", "ws_server:app", "--host", "127.0.0.1", "--port", str(PUERTO)],
            cwd=REPO, env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if puerto_abierto():
                break
            time.sleep(0.5)
        else:
            print("El servidor del simulador no arrancó.")
            return 1
        with open(ruta, "x", encoding="utf-8") as salida:    # "x": nunca pisa un archivo existente
            cliente = subprocess.Popen([str(python), "ws_client.py"], cwd=REPO, env=entorno,
                                       stdout=salida, stderr=subprocess.STDOUT)
            print(f"Capturando {segundos} segundos...")
            time.sleep(segundos)
            terminar(cliente)
    finally:
        terminar(cliente)
        terminar(servidor)
    print(f"Captura guardada en {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
