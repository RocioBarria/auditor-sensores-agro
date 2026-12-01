"""Pestaña "Resultados": resumen, filas, calidad por variable y gráfico en el tiempo."""

import tkinter as tk
import tkinter.font
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import campos, consultas, estilo, exportar, informe
from .clasificador import CALIDAD, CALIDADES, EXPLICACIONES, PRIORIDAD, SIN_ALERTA
from .rutas import RUTA_RESULTADOS
from .seguridad import limpio, subcarpeta_segura

MAX_FILAS, MAX_PUNTOS = 500, 1500


class VistaResultados(ttk.Frame):
    def __init__(self, padre, app):
        super().__init__(padre)
        self.app, self.ejecucion, self.resumen, self.calidades, self.filtro = app, None, [], {}, None

        textos = ttk.Frame(self)
        textos.pack(fill="x")
        arriba = ttk.Frame(self)
        arriba.pack(fill="x", pady=(8, 0))
        self.botones = [estilo.boton(arriba, texto, accion, side="right", padx=(8, 0)) for texto, accion in (
            ("Abrir carpeta", self.abrir_carpeta), ("Verificar integridad", self.verificar), ("Ver informe", self.ver_reporte))]
        self.b_exportar_datos = ttk.Button(arriba, text="Exportar datos", style="Principal.TButton", command=self.exportar_datos)
        self.b_exportar_datos.pack(side="right", padx=(8, 0))
        self.botones.append(self.b_exportar_datos)
        for b in self.botones:
            b.state(["disabled"])
        self.ayuda_verificar = campos.boton_ayuda(arriba, "verificar", side="right")
        self.titulo = tk.StringVar(value="Sin resultados")
        self.detalle = tk.StringVar(value="Se requiere ejecutar una auditoría desde la sección Cargar.")
        ttk.Label(textos, textvariable=self.titulo, style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(textos, textvariable=self.detalle, style="Suave.TLabel").pack(anchor="w")
        self.estado_dictamen = tk.StringVar()
        ttk.Label(textos, textvariable=self.estado_dictamen, style="Suave.TLabel").pack(anchor="w")

        self.b_ir = ttk.Button(self, text="Ir a Cargar", style="Principal.TButton", command=lambda: app.pestanas.elegir("Cargar"))
        self.b_ir.pack(anchor="w", pady=14)
        self.franja = franja = ttk.Frame(self)
        self.ayuda_calidad = campos.boton_ayuda(franja, "calidad", side="right", padx=(10, 0))
        self.barra = tk.Canvas(franja, height=app.px(56), bg=estilo.BLANCO, highlightthickness=0)
        self.barra.pack(side="left", fill="x", expand=True)
        self.barra.bind("<Configure>", lambda _: self._dibujar_barra())

        self.hojas = estilo.Pestanas(self, chica=True)
        self._hoja_filas(self.hojas.agregar("Hallazgos", (0, 8, 0, 0)))
        self._hoja_variables(self.hojas.agregar("Calidad por variable", (0, 8, 0, 0)))
        self._hoja_vecinos(self.hojas.agregar("Comparación entre sensores", (0, 8, 0, 0)))
        self._hoja_grafico(self.hojas.agregar("Serie temporal", (0, 8, 0, 0)))


    def _hoja_filas(self, hoja):
        izquierda = ttk.Frame(hoja)
        izquierda.pack(side="left", fill="y", padx=(0, 16))
        marco, self.categorias = estilo.tabla(izquierda, {"categoria": ("Categoría", 190), "filas": ("Registros", 75), "pct": ("%", 60)},
                                              self.app.escala, alto=13)
        marco.pack(fill="y", expand=True)
        self.categorias.bind("<<TreeviewSelect>>", self._eligio_categoria)
        derecha = ttk.Frame(hoja)
        derecha.pack(side="left", fill="both", expand=True)
        self.explicacion = tk.StringVar()
        e = ttk.Label(derecha, textvariable=self.explicacion, justify="left")
        e.pack(fill="x")
        e.bind("<Configure>", lambda ev: e.configure(wraplength=max(200, ev.width - 8)))
        pie = ttk.Frame(derecha)
        pie.pack(side="bottom", fill="x", pady=(8, 0))
        self.b_decidir = estilo.boton(pie, "Emitir dictamen", self.revisar_fila)
        self.b_exportar = estilo.boton(pie, "Exportar dictámenes", self.exportar)
        self.b_todas = estilo.boton(pie, "Mostrar todos", lambda: self.filtrar(None))
        self.conteo = tk.StringVar()
        ttk.Label(derecha, textvariable=self.conteo, style="Suave.TLabel").pack(anchor="w", pady=(6, 4))
        marco, self.filas = estilo.tabla(derecha, {
            "fila": ("Fila", 55), "fecha": ("Marca temporal", 125), "sensor": ("Sensor", 75), "categoria": ("Categoría", 165),
            "decision": ("Dictamen", 80), "motivo": ("Observación", 200)}, self.app.escala, alto=5)
        marco.pack(fill="both", expand=True)
        self.filas.bind("<Double-1>", lambda _: self.revisar_fila())

    def _hoja_variables(self, hoja):
        marco, self.variables = estilo.tabla(hoja, {
            "sensor": ("Sensor", 110), "variable": ("Variable", 215), "pct": ("% apto", 75), "apto": ("Apto", 70),
            "revisar": ("Revisión", 75), "no": ("No apto", 75), "falta": ("Sin datos", 75), "sin": ("No evaluado", 95), "minimo": ("Mínimo", 80),
            "media": ("Media", 80), "maximo": ("Máximo", 80)}, self.app.escala, alto=4)
        marco.pack(fill="both", expand=True)
        ttk.Label(hoja, style="Suave.TLabel", text="Los estadísticos se calculan exclusivamente con datos aptos.").pack(anchor="w", pady=4)
        ttk.Label(hoja, text="Completitud de la serie", style="Seccion.TLabel").pack(anchor="w", pady=(6, 4))
        marco, self.completitud = estilo.tabla(hoja, {
            "sensor": ("Sensor", 110), "desde": ("Desde", 160), "hasta": ("Hasta", 160), "cada": ("Frecuencia", 100),
            "esperadas": ("Esperadas", 90), "recibidas": ("Recibidas", 90), "pct": ("%", 80)}, self.app.escala, alto=2)
        marco.pack(fill="x")

    def _hoja_vecinos(self, hoja):
        cabeza = ttk.Frame(hoja)
        cabeza.pack(fill="x", pady=(0, 6))
        ttk.Label(cabeza, text="Comparación entre sensores vecinos", style="Seccion.TLabel").pack(side="left")
        campos.boton_ayuda(cabeza, "comparacion")
        self.aviso_vecinos = tk.StringVar()
        aviso = ttk.Label(hoja, textvariable=self.aviso_vecinos, justify="left", foreground=estilo.COLOR_CALIDAD["REVISAR"])
        aviso.pack(fill="x")
        aviso.bind("<Configure>", lambda e: aviso.configure(wraplength=max(200, e.width - 8)))

        # Estado vacío: cómo activar la comparación.
        self.vecinos_vacio = ttk.Label(hoja, justify="left", style="Suave.TLabel", text=(
            "Sin comparación disponible. Para comparar estaciones vecinas:\n"
            "1. Cargar un archivo por estación, del mismo período.\n"
            "2. Marcar «Auditoría conjunta de todos los archivos» en la sección Cargar.\n"
            "3. Con tres o más estaciones, definir «Discrepancia máxima entre sensores» en el perfil para clasificar registros.\n"
            "Con dos estaciones, la comparación es informativa. El botón «?» describe el procedimiento completo."))

        self.vecinos_cuerpo = cuerpo = ttk.Frame(hoja)
        izquierda = ttk.Frame(cuerpo)
        izquierda.pack(side="left", fill="y", padx=(0, 14))
        self.marco_distancias, self.distancias = estilo.tabla(izquierda, {
            "a": ("Estación A", 110), "b": ("Estación B", 110), "km": ("Distancia (km)", 110), "ok": ("Comparables", 100)}, self.app.escala, alto=2)
        self.izquierda_vecinos = izquierda
        marco, self.vecinos = estilo.tabla(izquierda, {
            "sensor": ("Sensor", 80), "variable": ("Variable", 150), "referencia": ("Referencia", 150), "desvio": ("Desvío", 60),
            "deriva": ("Deriva", 60), "aviso": ("Resultado", 105)}, self.app.escala, alto=6)
        marco.pack(side="bottom", fill="both", expand=True, pady=(8, 0))
        self.tabla_vecinos = marco
        derecha = ttk.Frame(cuerpo)
        derecha.pack(side="left", fill="both", expand=True)
        fila = ttk.Frame(derecha)
        fila.pack(fill="x")
        ttk.Label(fila, text="Variable").pack(side="left", padx=(0, 8))
        self.variable_vecinos = ttk.Combobox(fila, state="readonly", width=30)
        self.variable_vecinos.pack(side="left")
        self.variable_vecinos.bind("<<ComboboxSelected>>", lambda _: self._cargar_superpuesta())
        self.leyenda_vecinos = ttk.Label(derecha, style="Chico.TLabel")
        self.leyenda_vecinos.pack(anchor="w", pady=(4, 0))
        self.lienzo_vecinos = tk.Canvas(derecha, bg=estilo.BLANCO, highlightthickness=1, highlightbackground=estilo.LINEA)
        self.lienzo_vecinos.pack(fill="both", expand=True, pady=(6, 0))
        self.lienzo_vecinos.bind("<Configure>", lambda _: self._dibujar_superpuesta())
        self.superpuestas = {}

    # Trazos distinguibles sin depender del color.
    TRAZOS = (("#000000", ()), ("#8a8a8a", ()), ("#000000", (6, 3)), ("#8a8a8a", (6, 3)), ("#000000", (2, 3)), ("#8a8a8a", (2, 3)))
    NOMBRES_TRAZO = ("línea negra", "línea gris", "trazos negros", "trazos grises", "puntos negros", "puntos grises")

    def _cargar_superpuesta(self):
        variable = self.variable_vecinos.get()
        sensores = [s for s, v in self.series if v == variable]
        self.superpuestas = {}
        for sensor in sensores[:len(self.TRAZOS)]:
            datos = consultas.serie_de(self.ejecucion["id_ejecucion"], sensor, variable)
            self.superpuestas[sensor] = [(datetime.fromisoformat(d["timestamp"]).timestamp(), d["valor_numerico"]) for d in datos
                                         if d["calidad"] == "APTO" and 1970 < int(d["timestamp"][:4]) < 2200]
        self.leyenda_vecinos.configure(text="   ".join(f"{estilo.nombre_sensor(s)}: {nombre}" for s, nombre in zip(self.superpuestas, self.NOMBRES_TRAZO))
                                       + ".   Solo datos aptos.")
        self._dibujar_superpuesta()

    def _dibujar_superpuesta(self):
        c, px = self.lienzo_vecinos, self.app.px
        c.delete("all")
        puntos = [p for serie in self.superpuestas.values() for p in serie]
        ancho, alto = c.winfo_width(), c.winfo_height()
        if len(self.superpuestas) < 2 or not puntos or ancho < px(150) or alto < px(80):
            c.create_text(ancho / 2, alto / 2, fill=estilo.SUAVE, font=(estilo.FUENTE, 10), text="Se requieren al menos dos sensores con la variable.")
            return
        bajo, sube = min(p[1] for p in puntos), max(p[1] for p in puntos)
        margen = (sube - bajo) * 0.1 or 1
        bajo, sube = bajo - margen, sube + margen
        t0, t1 = min(p[0] for p in puntos), max(p[0] for p in puntos)
        izq, der, arr, aba = px(50), ancho - px(12), px(10), alto - px(26)

        def x(t):
            return izq + (der - izq) * ((t - t0) / (t1 - t0) if t1 > t0 else 0.5)

        def y(v):
            return aba - (aba - arr) * (v - bajo) / (sube - bajo)

        for i in range(5):
            v = bajo + (sube - bajo) * i / 4
            c.create_line(izq, y(v), der, y(v), fill="#efefef")
            c.create_text(izq - 6, y(v), anchor="e", text=f"{v:.4g}", fill=estilo.SUAVE, font=(estilo.FUENTE, 8))
        for i, ancla in enumerate(("w", "e")):
            t = t0 + (t1 - t0) * i
            c.create_text(x(t), aba + px(12), anchor=ancla, fill=estilo.SUAVE, font=(estilo.FUENTE, 8), text=datetime.fromtimestamp(t).strftime("%d/%m/%Y"))
        for (sensor, serie), (color, trazo) in zip(self.superpuestas.items(), self.TRAZOS):
            serie = sorted(serie)
            pasos = sorted(b[0] - a[0] for a, b in zip(serie, serie[1:]) if b[0] > a[0])
            corte = 3 * pasos[len(pasos) // 2] if pasos else float("inf")
            tramos, anterior = [], None
            for t, v in serie:
                if anterior is None or t - anterior > corte:
                    tramos.append({})
                anterior, cajas, k = t, tramos[-1], int(x(t))
                a = cajas.get(k)
                cajas[k] = (min(a[0], v), max(a[1], v)) if a else (v, v)
            for cajas in tramos:
                linea = [coord for k in sorted(cajas) for v in dict.fromkeys(cajas[k]) for coord in (k, y(v))]
                if len(linea) >= 4:
                    c.create_line(*linea, fill=color, width=max(1, px(1.1)), dash=trazo)

    def _hoja_grafico(self, hoja):
        arriba = ttk.Frame(hoja)
        arriba.pack(fill="x")
        ttk.Label(arriba, text="Serie").pack(side="left", padx=(0, 8))
        self.serie = ttk.Combobox(arriba, state="readonly", width=36)
        self.serie.pack(side="left")
        campos.boton_ayuda(arriba, "serie")
        self.serie.bind("<<ComboboxSelected>>", lambda _: self._cargar_serie())
        ttk.Label(arriba, style="Suave.TLabel", text="Línea: apto.  Círculo: requiere revisión.  Cuadrado: no apto.  Triángulo: fuera de escala.").pack(
            side="left", padx=14)
        self.lienzo = tk.Canvas(hoja, bg=estilo.BLANCO, highlightthickness=1, highlightbackground=estilo.LINEA)
        self.lienzo.pack(fill="both", expand=True, pady=(8, 0))
        self.lienzo.bind("<Configure>", lambda _: self._dibujar_serie())
        self.puntos, self.series = [], []


    def mostrar(self, id_ejecucion):
        try:
            ejecucion = consultas.ejecucion_de(id_ejecucion)
            if not ejecucion:
                return
            self.ejecucion = ejecucion
            self.resumen, self.calidades = consultas.resumen_de(id_ejecucion), consultas.calidades_de(id_ejecucion)
            variables, completitud = consultas.variables_de(id_ejecucion), consultas.completitud_de(id_ejecucion)
            vecinos, distancias = consultas.vecinos_de(id_ejecucion), consultas.distancias_de(id_ejecucion)
        except Exception as error:
            messagebox.showerror("Base de datos no disponible", str(error))
            return
        self.titulo.set(f"{limpio(ejecucion['tabla'], 70)}  ({ejecucion['total_filas']} registros)")
        integro = "Integridad verificada" if ejecucion["integridad_ok"] else "ALERTA: ARCHIVO ALTERADO"
        self.detalle.set(f"Auditoría n.º {id_ejecucion}, {ejecucion['fecha_hora'][:16].replace('T', ' ')}. Perfil: {estilo.nombre_perfil(ejecucion['perfil'])}. {integro}.")
        for b in self.botones:
            b.state(["!disabled"])
        self.actualizar_dictamenes()
        self.b_ir.pack_forget()
        self.franja.pack(fill="x", pady=(10, 4))
        self.hojas.pack(fill="both", expand=True)

        self.categorias.delete(*self.categorias.get_children())
        for r in reversed(self.resumen):
            self.categorias.insert("", "end", iid=r["categoria"], values=(estilo.NOMBRE_CATEGORIA.get(r["categoria"], r["categoria"]), r["cantidad"], f"{r['porcentaje']:.2f}"),
                                   tags=(CALIDAD.get(r["categoria"], ""),) if r["cantidad"] else ())

        def n(v):
            return "-" if v is None else f"{v:g}"

        anterior = "SIN_DATOS" not in self.calidades and any(r["categoria"] == "DATO_FALTANTE" and r["cantidad"] for r in self.resumen)
        self.variables.delete(*self.variables.get_children())
        for v in variables:
            self.variables.insert("", "end", values=(
                estilo.nombre_sensor(v["id_sensor"]), limpio(v["variable"], 60), f"{v['porcentaje_apto']:.2f}", v["apto"], v["revisar"],
                # Auditorías anteriores a "Sin datos": el no apto incluía a los faltantes.
                v["no_apto"] - (v["faltante"] or 0) if anterior else v["no_apto"], v["faltante"] or 0,
                v["sin_evaluar"], n(v["minimo"]), n(v["media"]), n(v["maximo"])))
        self.completitud.delete(*self.completitud.get_children())
        for c in completitud:
            self.completitud.insert("", "end", values=(
                estilo.nombre_sensor(c["id_sensor"]), c["desde"].replace("T", " "), c["hasta"].replace("T", " "), en_palabras(c["frecuencia_minutos"]),
                c["esperadas"], c["recibidas"], f"{c['porcentaje']:.2f}"))

        self.vecinos.delete(*self.vecinos.get_children())
        for v in vecinos:
            if v.get("referencia", "").startswith("diferencia"):
                texto = "Informativo"
            else:
                texto = "Posible deriva" if v["posible_deriva"] else "Sin límite" if v["limite"] is None else "Sin deriva"
            self.vecinos.insert("", "end", tags=("REVISAR",) if v["posible_deriva"] else (), values=(
                estilo.nombre_sensor(v["id_sensor"]), limpio(v["variable"], 60), v.get("referencia") or "mediana del conjunto",
                n(v["desvio"]), n(v["deriva"]), texto))
        self.distancias.delete(*self.distancias.get_children())
        for d in distancias:
            self.distancias.insert("", "end", tags=() if d["comparable"] else ("REVISAR",), values=(
                d["sensor_a"], d["sensor_b"], f"{d['km']:g}", "Sí" if d["comparable"] else "No"))
        if distancias:
            self.marco_distancias.pack(side="top", fill="x", before=self.tabla_vecinos)
        else:
            self.marco_distancias.pack_forget()
        lejanas = [d for d in distancias if not d["comparable"]]
        avisos = []
        if lejanas:
            avisos.append(f"Hay estaciones a más de 50 km (máximo {max(d['km'] for d in lejanas):g} km): las diferencias pueden ser climáticas y no "
                          "deberse a fallas de los sensores.")
        if vecinos and all((v.get("referencia") or "").startswith("diferencia") for v in vecinos):
            avisos.append("Con dos sensores la comparación es informativa: no es posible determinar cuál es incorrecto.")
        if vecinos and not distancias:
            avisos.append("Sin coordenadas: la comparabilidad de las ubicaciones debe verificarse manualmente.")
        self.aviso_vecinos.set(" ".join(avisos))
        if vecinos:
            self.vecinos_vacio.pack_forget()
            self.vecinos_cuerpo.pack(fill="both", expand=True, pady=(6, 0))
        else:
            self.vecinos_cuerpo.pack_forget()
            self.vecinos_vacio.pack(anchor="w", pady=(6, 0))
        comparables = list(dict.fromkeys(v["variable"] for v in vecinos))
        self.variable_vecinos.configure(values=comparables)
        self.variable_vecinos.set(comparables[0] if comparables else "")

        self.series = [(v["id_sensor"], v["variable"]) for v in variables]
        self.serie.configure(values=[f"{limpio(v, 40)}  ({estilo.nombre_sensor(s)})" for s, v in self.series])
        self.serie.set("")
        self.puntos = []
        if self.series:
            self.serie.current(0)
            self._cargar_serie()
        self.superpuestas = {}
        if self.variable_vecinos.get():
            self._cargar_superpuesta()
        else:
            self._dibujar_superpuesta()
        self._dibujar_barra()
        self.filtrar(None)

    def _dibujar_barra(self):
        """Una sola barra: qué parte del archivo se puede usar."""
        c, px = self.barra, self.app.px
        c.delete("all")
        total = sum(self.calidades.values())
        if not total:
            return
        ancho, x = c.winfo_width(), 0
        for calidad in CALIDADES:
            parte = ancho * self.calidades.get(calidad, 0) / total
            if parte:
                c.create_rectangle(x, 0, x + max(3, parte), px(14), fill=estilo.COLOR_CALIDAD[calidad], outline=estilo.BLANCO)
                x += max(3, parte)
        # Cada referencia ocupa lo que necesita su texto: así no se superponen.
        letra = tkinter.font.Font(font=(estilo.FUENTE, 9, "bold"))
        textos = [f"{estilo.NOMBRE_CALIDAD[q]}  {self.calidades.get(q, 0)}  ({self.calidades.get(q, 0) / total * 100:.1f} %)" for q in CALIDADES]
        libre = ancho - sum(letra.measure(t) + px(17) for t in textos)
        separacion, x = max(px(8), libre / (len(textos) - 1)), 0
        for calidad, texto in zip(CALIDADES, textos):
            cantidad = self.calidades.get(calidad, 0)
            color = estilo.COLOR_CALIDAD[calidad] if cantidad else estilo.APAGADO
            c.create_rectangle(x, px(28), x + px(10), px(38), fill=color, outline="")
            c.create_text(x + px(17), px(33), anchor="w", font=(estilo.FUENTE, 9, "bold"),
                          fill=estilo.TEXTO_CALIDAD.get(calidad, color) if cantidad else estilo.APAGADO,
                          text=texto)
            x += letra.measure(texto) + px(17) + min(separacion, px(60))


    def _eligio_categoria(self, _):
        seleccion = self.categorias.selection()
        if seleccion and seleccion[0] != self.filtro:
            self.filtrar(seleccion[0])

    def filtrar(self, categoria):
        self.filtro = categoria
        nombre = estilo.NOMBRE_CATEGORIA.get(categoria, "")
        if categoria is None:
            self.categorias.selection_set(())
            self.explicacion.set("Al seleccionar una categoría se presentan su descripción y sus registros. El doble clic sobre un registro permite emitir dictamen.")
        else:
            que, causas, hacer = EXPLICACIONES[categoria]
            self.explicacion.set(f"{nombre}. {que}\nConsideraciones: {causas}\nAcción recomendada: {hacer}")
        try:
            lecturas = consultas.lecturas_de(self.ejecucion["id_ejecucion"], categoria, MAX_FILAS) if self.ejecucion else []
        except Exception as error:
            messagebox.showerror("Base de datos no disponible", str(error))
            return
        # Al filtrar por categoría se oculta esa columna.
        self.filas.configure(displaycolumns=[c for c in self.filas["columns"] if not (categoria and c == "categoria")])
        self.filas.delete(*self.filas.get_children())
        for f in lecturas:
            self.filas.insert("", "end", iid=str(f["id_lectura"]), values=(
                f["numero_fila"], (f["timestamp"] or "-").replace("T", " ").removesuffix(" 00:00:00"), estilo.nombre_sensor(f["id_sensor"]),
                estilo.NOMBRE_CATEGORIA.get(f["categoria"], f["categoria"]),
                NOMBRE_DECISION.get(f["decision"], ""), f["motivo"]), tags=(f["calidad"] or "",))
        total = sum(r["cantidad"] for r in self.resumen
                    if (r["categoria"] == categoria if categoria else r["categoria"] not in SIN_ALERTA))
        extra = f" Se presentan los primeros {MAX_FILAS}; el detalle completo consta en el CSV." if total > MAX_FILAS else ""
        self.conteo.set(f"{nombre or 'Registros observados'}: {total}.{extra}")

    def revisar_fila(self):
        seleccion = self.filas.selection()
        if not seleccion:
            messagebox.showinfo("Selección requerida", "Debe seleccionarse un registro de la tabla.")
            return
        id_lectura, valores = int(seleccion[0]), self.filas.item(seleccion[0], "values")
        v = estilo.ventana(self.app, f"Dictamen: fila {valores[0]}", 820, 700, self.app.escala)
        pie = ttk.Frame(v, padding=16)
        pie.pack(side="bottom", fill="x")
        cuerpo = ttk.Frame(v, padding=(16, 14, 16, 0))
        cuerpo.pack(fill="both", expand=True)
        ttk.Label(cuerpo, text=f"{valores[3]}   {valores[1]}   Sensor: {valores[2]}", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(cuerpo, text=limpio(valores[5], 600), wraplength=self.app.px(710), justify="left").pack(anchor="w", pady=(4, 8))
        marco, tabla = estilo.tabla(cuerpo, {"variable": ("Variable", 250), "valor": ("Valor original", 110),
                                             "categoria": ("Categoría", 190), "motivo": ("Observación", 280)}, self.app.escala, alto=5)
        marco.pack(fill="both", expand=True)
        # Las variables con problemas van primero.
        for m in sorted(consultas.mediciones_de(id_lectura), key=lambda m: PRIORIDAD.get(m["categoria"], 99)):
            tabla.insert("", "end", values=(limpio(m["variable"], 60), limpio(m["valor_original"], 60),
                                          estilo.NOMBRE_CATEGORIA.get(m["categoria"], m["categoria"]), m["motivo"]),
                         tags=(m["calidad"] or "",))

        titulo = ttk.Frame(cuerpo)
        titulo.pack(fill="x", pady=(10, 2))
        ttk.Label(titulo, text="Dictamen", style="Seccion.TLabel").pack(side="left")
        campos.boton_ayuda(titulo, "decision")
        previas = consultas.decisiones_de(id_lectura)
        decision = tk.StringVar(value=previas[0]["decision"] if previas else "PENDIENTE")
        for clave, (texto, _) in consultas.DECISIONES.items():
            ttk.Radiobutton(cuerpo, text=texto, value=clave, variable=decision).pack(anchor="w")
        rejilla = ttk.Frame(cuerpo)
        rejilla.pack(fill="x", pady=(6, 0))
        for c in (0, 1):
            rejilla.columnconfigure(c, weight=1, uniform="campos")
        c_motivo = campos.Campo(rejilla, "motivo", "sugerencias", "obligatorio al dictaminar")
        c_motivo.grid(row=0, column=0, sticky="new", padx=(0, 12))
        comentario = c_motivo.control
        campos.Campo(rejilla, "analista", "sugerencias", "obligatorio", variable=self.app.analista,
                     opciones=consultas.valores_previos("analista")).grid(row=0, column=1, sticky="new", padx=(12, 0))
        for d in previas[:3]:
            ttk.Label(cuerpo, style="Suave.TLabel", text=limpio(
                f"{d['fecha_hora'][:16].replace('T', ' ')}  {d['analista']}: {NOMBRE_DECISION[d['decision']]}. {d['comentario'] or ''}", 120)).pack(anchor="w")
        aviso = tk.StringVar()
        ttk.Label(pie, textvariable=aviso, style="Alerta.TLabel").pack(side="left")

        def guardar():
            try:
                consultas.decidir(id_lectura, decision.get(), self.app.analista.get(), comentario.get())
            except Exception as error:
                aviso.set(str(error))
                return
            self.filas.set(str(id_lectura), "decision", NOMBRE_DECISION[decision.get()])
            self.actualizar_dictamenes()
            v.destroy()

        v.guardar, v.decision, v.comentario, v.aviso = guardar, decision, comentario, aviso
        estilo.boton(pie, "Registrar dictamen", guardar, principal=True, side="right")
        estilo.boton(pie, "Cerrar", v.destroy, side="right", padx=8)
        v.grab_set()

    def actualizar_dictamenes(self):
        try:
            cantidad, ultimo = consultas.estado_dictamenes(self.ejecucion["id_ejecucion"])
        except Exception:
            cantidad, ultimo = 0, None
        if not cantidad:
            self.estado_dictamen.set("Dictámenes: sin registros.")
        else:
            fecha = ultimo["fecha_hora"][:16].replace("T", " ")
            self.estado_dictamen.set(f"Dictámenes: {cantidad} registro(s) con dictamen. Último: {NOMBRE_DECISION[ultimo['decision']]}, "
                                     f"{limpio(ultimo['analista'], 60)}, {fecha}.")


    def exportar_datos(self, tipo_inicial="completo"):
        if not self.ejecucion:
            return
        v = estilo.ventana(self.app, "Exportar datos", 680, 470, self.app.escala)
        pie = ttk.Frame(v, padding=16)
        pie.pack(side="bottom", fill="x")
        cuerpo = ttk.Frame(v, padding=(18, 14, 18, 0))
        cuerpo.pack(fill="both", expand=True)
        titulo = ttk.Frame(cuerpo)
        titulo.pack(fill="x")
        ttk.Label(titulo, text="Tipo de exportación", style="Seccion.TLabel").pack(side="left")
        campos.boton_ayuda(titulo, "exportacion")
        tipo = tk.StringVar(value=tipo_inicial)
        for clave, texto, detalle in (
                ("completo", "Dataset completo etiquetado", "Todas las filas originales con aptitud, categoría, motivo, dictamen y hash de origen."),
                ("depurado", "Dataset depurado", "Solo registros Apto y Apto parcial, con valores numéricos normalizados."),
                ("modelo", "Modelo para Power BI", "Tabla de hechos y dimensiones de sensores, variables y categorías, con diccionario de datos.")):
            ttk.Radiobutton(cuerpo, text=texto, value=clave, variable=tipo).pack(anchor="w", pady=(8, 0))
            ttk.Label(cuerpo, text=detalle, style="Chico.TLabel").pack(anchor="w", padx=(24, 0))
        ttk.Label(cuerpo, text="Formato", style="Seccion.TLabel").pack(anchor="w", pady=(14, 0))
        formato = tk.StringVar(value="csv")
        fila = ttk.Frame(cuerpo)
        fila.pack(anchor="w")
        ttk.Radiobutton(fila, text="CSV (UTF-8)", value="csv", variable=formato).pack(side="left", padx=(0, 20))
        ttk.Radiobutton(fila, text="Excel (.xlsx)", value="xlsx", variable=formato).pack(side="left")
        maximo = 3
        imputar = tk.BooleanVar(value=False)
        fila = ttk.Frame(cuerpo)
        fila.pack(anchor="w", pady=(14, 0))
        ttk.Checkbutton(fila, text=f"Incluir imputación controlada (huecos de hasta {maximo} lecturas, variables continuas)",
                        variable=imputar).pack(side="left")
        campos.boton_ayuda(fila, "imputacion")

        def ejecutar():
            # Se leen antes de iniciar el hilo: tkinter no admite accesos desde otro hilo.
            numero, eleccion, extension, con_imputacion = self.ejecucion["id_ejecucion"], tipo.get(), formato.get(), imputar.get()
            carpeta = self.carpeta() or RUTA_RESULTADOS
            base = f"auditoria_{numero}_{eleccion}"
            if eleccion == "modelo" and extension == "csv":
                destino = filedialog.askdirectory(parent=v, title="Seleccionar carpeta de destino", initialdir=carpeta)
                if not destino:
                    return
                destino = Path(destino) / f"{base}_{datetime.now():%Y%m%d_%H%M%S}"
            else:
                destino = filedialog.asksaveasfilename(parent=v, title="Guardar exportación", initialdir=carpeta, initialfile=f"{base}.{extension}",
                                                       defaultextension=f".{extension}", filetypes=[("Excel" if extension == "xlsx" else "CSV", f"*.{extension}")])
                if not destino:
                    return
            v.destroy()
            self.app.en_segundo_plano(lambda: exportar.exportar(numero, eleccion, destino, extension, con_imputacion, maximo),
                                      self._exportado, "Exportando datos...")

        v.tipo, v.formato, v.imputar, v.ejecutar = tipo, formato, imputar, ejecutar
        estilo.boton(pie, "Exportar", ejecutar, principal=True, side="right")
        estilo.boton(pie, "Cancelar", v.destroy, side="right", padx=8)
        v.grab_set()
        return v

    def _exportado(self, ruta):
        ruta = Path(ruta)
        self.ultima_exportacion = ruta
        if messagebox.askyesno("Exportación completada", f"{ruta}\n\n¿Abrir la carpeta de destino?"):
            self.app.abrir_en_sistema(ruta if ruta.is_dir() else ruta.parent)

    def exportar(self):
        if not self.ejecucion:
            return
        try:
            ruta = consultas.exportar_decisiones(self.ejecucion["id_ejecucion"])
        except Exception as error:
            messagebox.showerror("Exportación no completada", str(error))
            return
        messagebox.showinfo("Dictámenes exportados", f"{ruta.name}\n\nIncluye todos los registros y la columna calidad_final, "
                            "que incorpora los dictámenes. Se vincula con el CSV auditado mediante el número de fila.")


    def _cargar_serie(self):
        i = self.serie.current()
        if i < 0:
            return
        try:
            datos = consultas.serie_de(self.ejecucion["id_ejecucion"], *self.series[i])
        except Exception as error:
            messagebox.showerror("Base de datos no disponible", str(error))
            return
        self.puntos = [(datetime.fromisoformat(d["timestamp"]).timestamp(), d["valor_numerico"], d["calidad"] or "SIN_EVALUAR",
                        d["numero_fila"], d["categoria"]) for d in datos
                       if 1970 < int(d["timestamp"][:4]) < 2200]
        self._dibujar_serie()

    def _dibujar_serie(self):
        c, px = self.lienzo, self.app.px
        c.delete("all")
        ancho, alto = c.winfo_width(), c.winfo_height()
        if not self.puntos or ancho < px(150) or alto < px(80):
            c.create_text(ancho / 2, alto / 2, fill=estilo.SUAVE, font=(estilo.FUENTE, 10), text="Sin datos para representar.")
            return
        buenos = [p for p in self.puntos if p[2] in ("APTO", "SIN_EVALUAR")] or self.puntos
        # La escala la definen los datos aptos: un valor absurdo no aplasta el gráfico.
        bajo, sube = min(p[1] for p in buenos), max(p[1] for p in buenos)
        margen = (sube - bajo) * 0.25 or 1
        bajo, sube = bajo - margen, sube + margen
        t0, t1 = self.puntos[0][0], self.puntos[-1][0]
        izq, der, arr, aba = px(58), ancho - px(16), px(14), alto - px(30)

        def x(t):
            return izq + (der - izq) * ((t - t0) / (t1 - t0) if t1 > t0 else 0.5)

        def y(v):
            return aba - (aba - arr) * (v - bajo) / (sube - bajo)

        for i in range(5):
            v = bajo + (sube - bajo) * i / 4
            c.create_line(izq, y(v), der, y(v), fill="#efefef")
            c.create_text(izq - 6, y(v), anchor="e", text=f"{v:.4g}", fill=estilo.SUAVE, font=(estilo.FUENTE, 8))
        for i, ancla in enumerate(("w", "center", "center", "e")):
            t = t0 + (t1 - t0) * i / 3
            c.create_text(x(t), aba + px(14), anchor=ancla, fill=estilo.SUAVE, font=(estilo.FUENTE, 8),
                          text=datetime.fromtimestamp(t).strftime("%d/%m/%Y %H:%M"))

        # La línea se corta donde faltan lecturas.
        pasos = sorted(b[0] - a[0] for a, b in zip(self.puntos, self.puntos[1:]) if b[0] > a[0])
        corte = 3 * pasos[len(pasos) // 2] if pasos else float("inf")
        tramos, anterior = [], None
        for t, v, *_ in buenos:
            if anterior is None or t - anterior > corte:
                tramos.append({})
            anterior, cajas, k = t, tramos[-1], int(x(t))
            a = cajas.get(k)
            cajas[k] = (min(a[0], v), max(a[1], v)) if a else (v, v)
        for cajas in tramos:
            linea = [coord for k in sorted(cajas) for v in dict.fromkeys(cajas[k]) for coord in (k, y(v))]
            if len(linea) == 2:    # una lectura aislada
                linea = [linea[0] - 1, linea[1], linea[0] + 1, linea[1]]
            c.create_line(*linea, fill=estilo.ACENTO, width=max(1, px(1.2)))
        r = px(4)
        for t, v, calidad, numero, categoria in [p for p in self.puntos if p[2] in ("REVISAR", "NO_APTO")][:MAX_PUNTOS]:
            px_, color = x(t), estilo.COLOR_CALIDAD[calidad]
            if v > sube:
                forma = c.create_polygon(px_, arr, px_ - r, arr + 2 * r, px_ + r, arr + 2 * r, fill=color)
            elif v < bajo:
                forma = c.create_polygon(px_, aba, px_ - r, aba - 2 * r, px_ + r, aba - 2 * r, fill=color)
            elif calidad == "REVISAR":
                forma = c.create_oval(px_ - r, y(v) - r, px_ + r, y(v) + r, outline=color, fill=estilo.BLANCO, width=2)
            else:
                forma = c.create_rectangle(px_ - r, y(v) - r, px_ + r, y(v) + r, fill=color, outline=estilo.BLANCO)
            texto = f"Fila {numero}: {v:g}  {estilo.NOMBRE_CATEGORIA.get(categoria, categoria) if categoria != 'OK' else 'registro observado'}"
            c.tag_bind(forma, "<Enter>", lambda _, s=texto: self.app.estado.set(s))
            c.tag_bind(forma, "<Leave>", lambda _: self.app.estado.set("Disponible"))


    def carpeta(self):
        # Se valida: el nombre viene de la base, que alguien podría haber alterado.
        return subcarpeta_segura(RUTA_RESULTADOS, self.ejecucion.get("carpeta")) if self.ejecucion else None

    def abrir_carpeta(self):
        self.app.abrir_en_sistema(self.carpeta() or RUTA_RESULTADOS)

    def verificar(self):
        numero = self.ejecucion["id_ejecucion"]
        self.app.en_segundo_plano(lambda: consultas.verificar_resultados(numero), self._mostrar_verificacion, "Verificando integridad...")

    def _mostrar_verificacion(self, problemas):
        if problemas:
            messagebox.showwarning("Verificación", "\n".join(problemas))
        else:
            messagebox.showinfo("Verificación", "Los archivos coinciden con los generados y la base de datos es consistente con el resumen.\n\n"
                                "Los dictámenes posteriores no integran el manifiesto.")

    def guardar_informe(self, contenido, extension, padre=None):
        destino = filedialog.asksaveasfilename(parent=padre, title="Guardar informe", initialdir=self.carpeta() or RUTA_RESULTADOS,
                                               initialfile=_nombre_informe(self.ejecucion, extension), defaultextension=f".{extension}",
                                               filetypes=[(extension.upper(), f"*.{extension}")])
        if not destino:
            return None
        try:
            if extension == "pdf":
                informe.a_pdf(contenido, destino)
            elif extension == "html":
                Path(destino).write_text(informe.a_html(contenido, f"Informe de auditoría n.º {self.ejecucion['id_ejecucion']}"), encoding="utf-8")
            else:
                Path(destino).write_text(contenido, encoding="utf-8")
        except Exception as error:
            messagebox.showerror("Operación no completada", limpio(error, 300), parent=padre)
            return None
        messagebox.showinfo("Informe guardado", str(destino), parent=padre)
        return destino

    def ver_reporte(self):
        carpeta = self.carpeta()
        try:
            if not carpeta:
                raise OSError("La carpeta de la auditoría no está disponible.")
            contenido = (carpeta / "reporte.md").read_text(encoding="utf-8")
        except OSError as error:
            messagebox.showinfo("Informe", str(error))
            return
        v = estilo.ventana(self.app, "Informe", 900, 660, self.app.escala)
        barra = ttk.Frame(v, padding=(12, 10, 12, 6))
        barra.pack(fill="x")
        for etiqueta, extension in (("Guardar como PDF", "pdf"), ("Guardar como HTML", "html"), ("Guardar como Markdown", "md")):
            estilo.boton(barra, etiqueta, lambda e=extension: self.guardar_informe(contenido, e, v))
        estilo.boton(barra, "Exportar datos", lambda: (v.destroy(), self.exportar_datos("depurado")), side="right")
        texto = estilo.texto_largo(v)
        texto.tag_configure("tabla", font=("Consolas", 9))
        texto.tag_configure("cabecera", font=("Consolas", 9, "bold"))
        filas = []

        def volcar_tabla():
            # Columnas alineadas, con un ancho máximo para que la tabla no se desborde.
            columnas = max(len(f) for f in filas)
            anchos = [min(48, max(len(f[c]) if c < len(f) else 0 for f in filas)) for c in range(columnas)]
            for n, f in enumerate(filas):
                linea = "  ".join((f[c] if c < len(f) else "")[:anchos[c]].ljust(anchos[c]) for c in range(columnas))
                texto.insert("end", linea.rstrip() + "\n", "cabecera" if n == 0 else "tabla")
            texto.insert("end", "\n")
            filas.clear()

        for linea in contenido.splitlines():
            if linea.startswith("|"):
                if not linea.startswith("|---"):
                    filas.append([c.strip().replace("**", "").replace("`", "") for c in linea.strip().strip("|").split(" | ")])
                continue
            if filas:
                volcar_tabla()
            if linea.startswith("#"):
                texto.insert("end", linea.lstrip("# ") + "\n", "titulo")
            else:
                texto.insert("end", linea.replace("**", "").replace("`", "") + "\n")
        if filas:
            volcar_tabla()
        texto.configure(state="disabled")


def _nombre_informe(ejecucion, extension):
    return f"informe_auditoria_{ejecucion['id_ejecucion']}.{extension}"


NOMBRE_DECISION = {"EVENTO_REAL": "Evento real", "PROBLEMA_CONFIRMADO": "Anomalía", "PENDIENTE": "Pendiente"}


def en_palabras(minutos):
    if minutos >= 1440:
        return f"{minutos / 1440:g} día(s)"
    if minutos >= 60:
        return f"{minutos / 60:g} hora(s)"
    return f"{minutos:g} min"
