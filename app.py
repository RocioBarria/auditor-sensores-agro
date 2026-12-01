"""Punto de entrada de la ventana. Es lo que se empaqueta como aplicación portable."""

import sys

from auditor.interfaz import iniciar


def autoprueba(ruta):
    """Audita un archivo sin abrir la ventana: sirve para comprobar el portable."""
    from auditor import exportar, informe
    from auditor.proceso import auditar_archivo
    try:
        hechas = auditar_archivo(ruta, fuente="autoprueba")
        # Se prueban también la exportación y el PDF.
        for h in hechas:
            exportar.exportar(h.id_ejecucion, "modelo", h.carpeta / "autoprueba_modelo.xlsx", "xlsx", imputar=True)
            informe.a_pdf((h.carpeta / "reporte.md").read_text(encoding="utf-8"), h.carpeta / "autoprueba_informe.pdf")
        return 0 if all(h.integridad_ok for h in hechas) else 1
    except Exception:
        return 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--autoprueba":
        sys.exit(autoprueba(sys.argv[2]))
    sys.exit(iniciar(sys.argv[1:]))
