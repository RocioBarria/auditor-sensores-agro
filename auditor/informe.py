"""Conversión del informe (Markdown) a HTML y PDF, sin conexión a internet."""

import html
import re

ESTILO = """body{font-family:'Segoe UI',Arial,sans-serif;color:#1a1a1a;background:#fff;max-width:1100px;margin:32px auto;padding:0 24px;line-height:1.45}
h1{font-size:22px;border-bottom:3px solid #000;padding-bottom:6px}h2{font-size:16px;margin-top:28px;border-bottom:1px solid #dcdcdc;padding-bottom:4px}
table{border-collapse:collapse;margin:10px 0;font-size:12px;width:100%}th,td{border:1px solid #dcdcdc;padding:4px 6px;text-align:left;vertical-align:top}
th{background:#f2f2f2}code{font-family:Consolas,monospace;font-size:11px;word-break:break-all}pre{background:#f7f7f7;padding:10px;font-size:11px;white-space:pre-wrap}
@media print{body{margin:0;max-width:none}h2{page-break-after:avoid}table{page-break-inside:auto}tr{page-break-inside:avoid}}"""


def _en_linea(texto):
    texto = html.escape(texto.replace("&lt;", "<"), quote=False)
    texto = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", texto)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", texto)


def _celdas(linea):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", linea.strip().strip("|"))]


def a_html(markdown, titulo="Informe de auditoría"):
    partes, lineas, i = [], markdown.splitlines(), 0
    while i < len(lineas):
        linea = lineas[i]
        if linea.startswith("```"):
            fin = next((j for j in range(i + 1, len(lineas)) if lineas[j].startswith("```")), len(lineas))
            partes.append("<pre>" + html.escape("\n".join(lineas[i + 1:fin])) + "</pre>")
            i = fin + 1
            continue
        if linea.startswith("|"):
            filas = []
            while i < len(lineas) and lineas[i].startswith("|"):
                if not re.fullmatch(r"\|[\s:|-]+\|?", lineas[i].strip()):
                    filas.append(_celdas(lineas[i]))
                i += 1
            cabeza, *cuerpo = filas
            partes.append("<table><tr>" + "".join(f"<th>{_en_linea(c)}</th>" for c in cabeza) + "</tr>"
                          + "".join("<tr>" + "".join(f"<td>{_en_linea(c)}</td>" for c in f) + "</tr>" for f in cuerpo) + "</table>")
            continue
        if linea.startswith("- "):
            items = []
            while i < len(lineas) and lineas[i].startswith("- "):
                items.append(f"<li>{_en_linea(lineas[i][2:])}</li>")
                i += 1
            partes.append("<ul>" + "".join(items) + "</ul>")
            continue
        if linea.startswith("#"):
            nivel = min(len(linea) - len(linea.lstrip("#")), 3)
            partes.append(f"<h{nivel}>{_en_linea(linea.lstrip('# '))}</h{nivel}>")
        elif linea.strip():
            partes.append(f"<p>{_en_linea(linea)}</p>")
        i += 1
    return (f"<!doctype html><html lang='es'><head><meta charset='utf-8'><title>{html.escape(titulo)}</title>"
            f"<style>{ESTILO}</style></head><body>{''.join(partes)}</body></html>")


# Caracteres que las fuentes estándar de PDF no incluyen.
REEMPLAZOS = {"≤": "<=", "≥": ">=", "→": "->", "—": "-", "–": "-", "…": "...", "“": '"', "”": '"', "’": "'", "‘": "'", "•": "-"}


def _latin(texto):
    for a, b in REEMPLAZOS.items():
        texto = texto.replace(a, b)
    return texto.encode("latin-1", "replace").decode("latin-1")


def a_pdf(markdown, ruta):
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    pdf = FPDF(orientation="L", format="A4")
    pdf.set_auto_page_break(True, margin=12)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()
    lineas, i = markdown.splitlines(), 0
    while i < len(lineas):
        linea = _latin(lineas[i])
        if linea.startswith("```"):
            fin = next((j for j in range(i + 1, len(lineas)) if lineas[j].startswith("```")), len(lineas))
            pdf.set_font("Courier", size=7)
            for texto in lineas[i + 1:fin]:
                pdf.multi_cell(0, 3.6, _latin(texto), new_x="LMARGIN", new_y="NEXT")
            i = fin + 1
            continue
        if linea.startswith("|"):
            filas = []
            while i < len(lineas) and lineas[i].startswith("|"):
                if not re.fullmatch(r"\|[\s:|-]+\|?", lineas[i].strip()):
                    filas.append([re.sub(r"[*`]", "", _latin(c)) for c in _celdas(lineas[i])])
                i += 1
            ancho = max(len(f) for f in filas)
            pdf.set_font("Helvetica", size=7 if ancho > 7 else 8)
            with pdf.table(headings_style=FontFace(emphasis="BOLD", fill_color=(242, 242, 242)), line_height=3.8,
                           borders_layout="SINGLE_TOP_LINE", padding=1) as tabla:
                for f in filas:
                    fila = tabla.row()
                    for c in f + [""] * (ancho - len(f)):
                        fila.cell(c[:300])
            pdf.ln(2)
            continue
        if linea.startswith("#"):
            nivel = len(linea) - len(linea.lstrip("#"))
            pdf.set_font("Helvetica", "B", 15 if nivel == 1 else 11)
            pdf.ln(3)
            pdf.multi_cell(0, 7 if nivel == 1 else 6, linea.lstrip("# "), new_x="LMARGIN", new_y="NEXT")
        elif linea.strip():
            pdf.set_font("Helvetica", size=9)
            pdf.multi_cell(0, 4.6, re.sub(r"[*`]", "", linea), new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.ln(1.5)
        i += 1
    pdf.output(str(ruta))
