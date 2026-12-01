"""Crea la versión portable de la aplicación con PyInstaller.

Uso: uv run --group empaquetar herramientas/crear_portable.py
"""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NOMBRE = "AuditorSensores"
SALIDA = RAIZ / "portable"

LEEME = """AUDITOR DE SENSORES IOT PARA EL AGRO

1. Copiar la carpeta completa en una ubicación con permiso de escritura.
   El programa requiere la carpeta _internal.
2. Ejecutar {ejecutable}. Admite archivos arrastrados sobre su ícono.
3. Los resultados se almacenan en resultados_auditoria, dentro de la misma carpeta.

Los umbrales se definen en la sección Reglas; los perfiles se almacenan en la carpeta perfiles.
No requiere conexión a internet.

El ejecutable no posee firma digital, por lo que Windows puede emitir una advertencia.
Se recomienda verificar el SHA-256 del paquete con el informado por su responsable.
"""


def main():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("Falta PyInstaller. Usá: uv run --group empaquetar herramientas/crear_portable.py")
        return 1

    ejecutable = NOMBRE + (".exe" if os.name == "nt" else "")
    etiqueta = f"{NOMBRE}_{platform.system().lower()}_{datetime.now():%Y%m%d_%H%M%S}"
    with tempfile.TemporaryDirectory() as trabajo:
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
            "--name", NOMBRE, "--paths", str(RAIZ), "--distpath", f"{trabajo}/dist",
            "--workpath", f"{trabajo}/build", "--specpath", trabajo, "--log-level", "WARN",
            str(RAIZ / "app.py"),
        ], check=True)
        armado = Path(trabajo) / "dist" / NOMBRE
        # Va al lado del programa, para que se pueda editar.
        shutil.copy2(RAIZ / "config_reglas.json", armado)
        (armado / "LEEME.txt").write_text(LEEME.format(ejecutable=ejecutable), encoding="utf-8-sig")

        # Comprobación: el programa empaquetado audita un archivo real.
        muestra = Path(trabajo) / "muestra.csv"
        muestra.write_text("fecha,temperatura\n2026-01-01,20\n2026-01-02,99\n", encoding="utf-8")
        prueba = subprocess.run([str(armado / ejecutable), "--autoprueba", str(muestra)], timeout=180)
        generados = list((armado / "resultados_auditoria").glob("*/muestra_auditado.csv"))
        generados = generados if list((armado / "resultados_auditoria").glob("*/autoprueba_informe.pdf")) else []
        if prueba.returncode != 0 or not generados or "FUERA_DE_RANGO" not in generados[0].read_text(encoding="utf-8-sig"):
            print("El programa se armó, pero falló la comprobación. No se publica.")
            return 1
        shutil.rmtree(armado / "resultados_auditoria")    # resultados de la comprobación

        SALIDA.mkdir(exist_ok=True)
        # El .zip en Windows; en Linux .tar.gz, que conserva el permiso de ejecución.
        formato = "zip" if os.name == "nt" else "gztar"
        paquete = Path(shutil.make_archive(str(SALIDA / etiqueta), formato, root_dir=armado.parent, base_dir=NOMBRE))

    huella = hashlib.sha256(paquete.read_bytes()).hexdigest()
    (SALIDA / f"{etiqueta}.sha256.txt").write_text(f"{huella}  {paquete.name}\n", encoding="utf-8")
    print(f"Portable: {paquete} ({paquete.stat().st_size / 1e6:.0f} MB)\nSHA-256:  {huella}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
