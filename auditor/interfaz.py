"""Ventana principal (tkinter, incluido en Python)."""

import gc
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import campos, consultas, estilo, ventana_columnas
from .clasificador import CATEGORIAS, EXPLICACIONES, SIN_ALERTA
from .ingesta import EXTENSIONES, ErrorIngesta, leer_tablas
from .perfiles import configuracion_completa
from .proceso import auditar_archivo, auditar_conjunto, leer_protegido
from .reglas import ErrorConfig, detectar_mapeo
from .rutas import RUTA_CONFIG, RUTA_RESULTADOS
from .seguridad import limpio
from .vista_reglas import VistaReglas
from .vista_resultados import VistaResultados

AUTOMATICO = "Selección automática"


def mensaje_de_error(error):
    """Traduce los errores a mensajes para el usuario."""
    if isinstance(error, (ErrorIngesta, ErrorConfig)):
        return str(error)
    if isinstance(error, PermissionError):
        return "Acceso denegado. Verificar que el archivo no esté abierto en otro programa y que " \
               "la aplicación se encuentre en una carpeta con permiso de escritura."
    if isinstance(error, MemoryError):
        return "El tamaño del archivo excede la memoria disponible."
    return limpio(f"{type(error).__name__}: {error}", 300)


class Aplicacion(tk.Tk):
    def __init__(self, rutas=()):
        super().__init__()
        self.title("Auditor de sensores IoT para el agro")
        self.escala = estilo.preparar(self)
        ancho = min(self.px(1120), self.winfo_screenwidth() - 40)
        alto = min(self.px(760), self.winfo_screenheight() - 100)
        self.geometry(f"{ancho}x{alto}")
        self.minsize(min(self.px(1000), ancho), min(self.px(640), alto))
        self.archivos = {}          # id en la lista -> {"ruta", "ajustes", "pendiente"}
        self.cola = queue.Queue()   # mensajes del hilo de trabajo hacia la ventana
        self.ocupada = False
        self.analista = tk.StringVar()
        self.cargando_campos = False    # para no confundir "mostrar" con "el usuario escribió"
        consultas.actualizar_base()
        self._armar()
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self._atender_cola()
        self.agregar(rutas)
        self.cargar_historial()

    def px(self, medida):
        return int(medida * self.escala)

    def _armar(self):
        tk.Frame(self, bg=estilo.ACENTO, height=self.px(4)).pack(fill="x")
        cabecera = ttk.Frame(self, padding=(24, 14, 24, 10))
        cabecera.pack(fill="x")
        ttk.Label(cabecera, text="Auditor de sensores IoT", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(cabecera, style="Suave.TLabel",
                  text="Control de calidad e integridad de datos agroclimáticos. Procesamiento local, sin modificación de los archivos originales.").pack(anchor="w")
        pie = ttk.Frame(self, padding=(24, 4, 24, 12))
        pie.pack(side="bottom", fill="x")
        self.estado = tk.StringVar(value="Disponible")
        ttk.Label(pie, textvariable=self.estado, style="Suave.TLabel").pack(side="left")
        self.progreso = ttk.Progressbar(pie, mode="indeterminate", length=self.px(260))

        self.pestanas = estilo.Pestanas(self)
        self.pestanas.pack(fill="both", expand=True, padx=24)
        self._hoja_cargar(self.pestanas.agregar("Cargar"))
        self.resultados = VistaResultados(self.pestanas.agregar("Resultados"), self)
        self.resultados.pack(fill="both", expand=True)
        self.reglas = VistaReglas(self.pestanas.agregar("Reglas"), self)
        self.reglas.pack(fill="both", expand=True)
        self._hoja_historial(self.pestanas.agregar("Historial"))
        self._hoja_ayuda(self.pestanas.agregar("Ayuda"))


    def _hoja_cargar(self, hoja):
        # Lo de abajo se ubica primero para que siempre quede visible.
        abajo = ttk.Frame(hoja)
        abajo.pack(side="bottom", fill="x", pady=(8, 0))
        paso3 = ttk.Frame(abajo)
        paso3.pack(side="bottom", fill="x", pady=(8, 0))
        self.b_auditar = ttk.Button(paso3, text="Auditar", style="Principal.TButton", command=self.auditar)
        self.b_auditar.pack(side="right")
        self.nota_auditar = tk.StringVar()
        ttk.Label(paso3, textvariable=self.nota_auditar, style="Suave.TLabel").pack(side="right", padx=14)

        rejilla = ttk.Frame(abajo)
        rejilla.pack(fill="x")
        for c in (0, 1):
            rejilla.columnconfigure(c, weight=1, uniform="campos")
        self.titulo_origen = tk.StringVar()
        ttk.Label(rejilla, textvariable=self.titulo_origen, style="Seccion.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        self.perfil, self.fuente_dato, self.licencia = tk.StringVar(value=AUTOMATICO), tk.StringVar(), tk.StringVar()
        self.c_fuente = campos.Campo(rejilla, "fuente", "sugerencias", "opcional", ("Pegar enlace", self._pegar_fuente), self.fuente_dato)
        self.c_licencia = campos.Campo(rejilla, "licencia", "sugerencias", "opcional", ("Aplicar a todos", self._copiar_a_todos), self.licencia)
        ttk.Label(rejilla, text="3. Parámetros de auditoría", style="Seccion.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        c_perfil = campos.Campo(rejilla, "perfil", "lista", extra=("Ver reglas", self._ir_a_reglas), variable=self.perfil)
        self.lista_perfiles = c_perfil.control
        self.c_analista = campos.Campo(rejilla, "analista", "sugerencias", "opcional", variable=self.analista)
        self.conjunta = tk.BooleanVar(value=False)
        fila_conjunta = ttk.Frame(rejilla)
        fila_conjunta.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.c_conjunta = ttk.Checkbutton(fila_conjunta, text="Auditoría conjunta de todos los archivos (habilita la comparación entre sensores)",
                                          variable=self.conjunta, command=self._actualizar_botones)
        self.c_conjunta.pack(side="left")
        campos.boton_ayuda(fila_conjunta, "conjunto")
        for campo, fila, columna in ((self.c_fuente, 1, 0), (self.c_licencia, 1, 1), (c_perfil, 3, 0), (self.c_analista, 3, 1)):
            campo.grid(row=fila, column=columna, sticky="new", pady=2, padx=(0, 14) if columna == 0 else (14, 0))
        for variable in (self.fuente_dato, self.licencia):
            variable.trace_add("write", lambda *_: self._guardar_origen())

        botones = ttk.Frame(hoja)
        botones.pack(fill="x", pady=(0, 8))
        ttk.Label(botones, text="1. Archivos de datos", style="Seccion.TLabel").pack(side="left", padx=(0, 16))
        self.b_agregar = estilo.boton(botones, "Agregar archivos", self._elegir_archivos)
        self.b_carpeta = estilo.boton(botones, "Agregar carpeta", self._elegir_carpeta)
        self.b_quitar = estilo.boton(botones, "Quitar", self._quitar)
        campos.boton_ayuda(botones, "col_variable", side="right")
        self.b_revisar = estilo.boton(botones, "Configurar columnas", self.revisar, side="right", padx=(0, 6))

        marco, self.lista = estilo.tabla(hoja, {"archivo": ("Archivo", 360), "estado": ("Estado", 220), "fuente": ("Origen", 200),
                                                "licencia": ("Licencia de uso", 200)}, self.escala, alto=4, seleccion="extended")
        marco.pack(fill="both", expand=True)
        self.lista.bind("<Double-1>", lambda _: self.revisar())
        self.lista.bind("<<TreeviewSelect>>", lambda _: self._mostrar_origen())
        self.vacio = ttk.Frame(marco)
        ttk.Label(self.vacio, text="Sin archivos cargados", style="Seccion.TLabel").pack()
        ttk.Label(self.vacio, style="Suave.TLabel", text="Formatos admitidos: XLS, XLSX, CSV, JSON, TXT y LOG.").pack(pady=(2, 8))
        estilo.boton(self.vacio, "Agregar archivos", self._elegir_archivos, side="top")

    # --- origen y permiso: cada archivo tiene los suyos

    def _elegidos(self):
        return [i for i in self.lista.selection() if i in self.archivos]

    def _mostrar_origen(self):
        elegidos = self._elegidos()
        self.cargando_campos = True
        for variable, clave in ((self.fuente_dato, "fuente"), (self.licencia, "licencia")):
            valores = {self.archivos[i][clave] for i in elegidos}
            variable.set(valores.pop() if len(valores) == 1 else "")
        self.cargando_campos = False
        for campo in (self.c_fuente, self.c_licencia):
            for w in (campo.control, campo.extra):
                w.state(["!disabled"] if elegidos else ["disabled"])
        if not elegidos:
            self.titulo_origen.set("2. Procedencia (requiere seleccionar un archivo)")
        elif len(elegidos) == 1:
            self.titulo_origen.set(f"2. Procedencia: {limpio(self.archivos[elegidos[0]]['ruta'].name, 60)}")
        else:
            self.titulo_origen.set(f"2. Procedencia: {len(elegidos)} archivos seleccionados")

    def _guardar_origen(self):
        if self.cargando_campos:
            return
        fuente, licencia = self.fuente_dato.get().strip()[:500], self.licencia.get().strip()[:500]
        elegidos = self._elegidos()
        for i in elegidos:
            # Con varios archivos elegidos, un campo vacío no borra los valores existentes.
            self._poner_origen(i, fuente if fuente or len(elegidos) == 1 else self.archivos[i]["fuente"],
                               licencia if licencia or len(elegidos) == 1 else self.archivos[i]["licencia"])

    def _poner_origen(self, item, fuente, licencia):
        self.archivos[item].update(fuente=fuente, licencia=licencia)
        self.lista.set(item, "fuente", limpio(fuente, 80))
        self.lista.set(item, "licencia", limpio(licencia, 80))

    def _copiar_a_todos(self):
        if len(self.archivos) > 1 and messagebox.askyesno(
                "Aplicar a todos", "El origen y la licencia se asignarán a todos los archivos de la lista. ¿Continuar?"):
            for item in self.archivos:
                self._poner_origen(item, self.fuente_dato.get().strip()[:500], self.licencia.get().strip()[:500])

    def _pegar_fuente(self):
        try:
            self.fuente_dato.set(limpio(self.clipboard_get().strip(), 500))
        except tk.TclError:
            messagebox.showinfo("Portapapeles vacío", "El portapapeles no contiene una dirección web.")

    def _ir_a_reglas(self):
        elegido = self.perfil_elegido()
        if elegido:
            self.reglas.lista.set(elegido)
            self.reglas.mostrar()
        self.pestanas.elegir("Reglas")

    def perfiles_cambiaron(self, config):
        nombres = [AUTOMATICO] + list(config["perfiles"])
        # Lo que ya se usó antes aparece primero en las sugerencias.
        for campo, columna in ((self.c_fuente, "fuente_declarada"), (self.c_licencia, "licencia_declarada"), (self.c_analista, "analista")):
            campo.control.configure(values=list(dict.fromkeys(consultas.valores_previos(columna) + list(campos.AYUDAS[campo.clave].opciones))))
        self.lista_perfiles.configure(values=nombres)
        if self.perfil.get() not in nombres:
            self.perfil.set(AUTOMATICO)

    def perfil_elegido(self):
        return None if self.perfil.get() == AUTOMATICO else self.perfil.get()

    def _elegir_archivos(self):
        tipos = " ".join(f"*{e}" for e in sorted(EXTENSIONES))
        self.agregar(filedialog.askopenfilenames(
            title="Seleccionar archivos de datos", filetypes=[("Datos de sensores", tipos), ("Todos", "*.*")]))

    def _elegir_carpeta(self):
        carpeta = filedialog.askdirectory(title="Seleccionar carpeta")
        if carpeta:
            try:
                encontrados = consultas.archivos_de(carpeta)
            except OSError as error:
                messagebox.showerror("Carpeta no disponible", mensaje_de_error(error))
                return
            if not encontrados:
                messagebox.showinfo("Sin archivos", "La carpeta no contiene archivos en formatos admitidos.")
            self.agregar(encontrados)

    def agregar(self, rutas):
        presentes = {a["ruta"] for a in self.archivos.values()}
        for ruta in rutas:
            ruta = Path(ruta).resolve()
            if ruta in presentes or not ruta.is_file():
                continue
            presentes.add(ruta)
            compatible = ruta.suffix.lower() in EXTENSIONES
            item = self.lista.insert("", "end", values=(ruta.name, "Pendiente" if compatible else "Formato no soportado", "", ""))
            self.archivos[item] = {"ruta": ruta, "ajustes": {}, "pendiente": compatible, "fuente": "", "licencia": ""}
            if not self.lista.selection():
                self.lista.selection_set(item)
        self._mostrar_origen()
        self._actualizar_botones()

    def _quitar(self):
        """Quita de la lista. Los archivos del disco no se tocan."""
        for item in self.lista.selection():
            self.lista.delete(item)
            del self.archivos[item]
        if self.archivos:
            self.lista.selection_set(self.lista.get_children()[0])
        self._mostrar_origen()
        self._actualizar_botones()

    def _actualizar_botones(self):
        # Un archivo ya auditado se puede volver a auditar (por ejemplo, con otro perfil).
        compatibles = [a for a in self.archivos.values() if a["ruta"].suffix.lower() in EXTENSIONES]
        pendientes = sum(a["pendiente"] for a in compatibles)
        self.b_auditar.state(["!disabled"] if compatibles and not self.ocupada else ["disabled"])
        for b in (self.b_agregar, self.b_carpeta):
            b.state(["disabled"] if self.ocupada else ["!disabled"])
        for b in (self.b_quitar, self.b_revisar):
            b.state(["!disabled"] if self.archivos and not self.ocupada else ["disabled"])
        if len(compatibles) < 2:
            self.conjunta.set(False)
        self.c_conjunta.state(["!disabled"] if len(compatibles) >= 2 and not self.ocupada else ["disabled"])
        if self.ocupada:
            nota = "Procesando..."
        elif not compatibles:
            nota = "Se requiere al menos un archivo."
        elif self.conjunta.get() and len(compatibles) >= 2:
            nota = f"Auditoría conjunta de {len(compatibles)} archivos."
        elif pendientes:
            nota = "1 archivo pendiente de auditoría." if pendientes == 1 else f"{pendientes} archivos pendientes de auditoría."
        else:
            nota = "Archivos auditados. La ejecución generará una nueva auditoría."
        self.nota_auditar.set(nota)
        if self.archivos:
            self.vacio.place_forget()
        else:
            self.vacio.place(relx=0.5, rely=0.55, anchor="center")

    def revisar(self):
        seleccion = self.lista.selection() or (self.lista.get_children()[:1] if len(self.archivos) == 1 else ())
        if self.ocupada:
            return
        if not seleccion:
            messagebox.showinfo("Selección requerida", "Debe seleccionarse un archivo de la lista.")
            return
        item = seleccion[0]
        archivo = self.archivos[item]

        def leer():
            return configuracion_completa(), leer_tablas(leer_protegido(archivo["ruta"]), archivo["ruta"])

        def mostrar(resultado):
            config, tablas = resultado
            self.ventana = ventana_columnas.abrir(self, archivo, tablas, config, self.perfil_elegido(), lambda: self._ajustado(item))

        self.en_segundo_plano(leer, mostrar, f"Procesando {archivo['ruta'].name}...")

    def _ajustado(self, item):
        self.archivos[item]["pendiente"] = True
        self.lista.set(item, "estado", "Pendiente (columnas configuradas)")
        self._actualizar_botones()

    def auditar(self):
        compatibles = [(i, a) for i, a in self.archivos.items() if a["ruta"].suffix.lower() in EXTENSIONES]
        # Si quedan pendientes se auditan solo esos; si no, todos de nuevo.
        trabajos = [(i, a) for i, a in compatibles if a["pendiente"]] or compatibles
        datos = {"perfil": self.perfil_elegido(), "analista": self.analista.get().strip()[:100]}
        origenes = {i: {"fuente": a["fuente"], "licencia": a["licencia"]} for i, a in trabajos}
        if self.conjunta.get() and len(compatibles) >= 2:
            self._auditar_conjunto(compatibles, datos)
            return

        def trabajar():
            ultima, fallas = None, 0
            for n, (item, archivo) in enumerate(trabajos):
                self.cola.put(lambda i=item: self.lista.set(i, "estado", "En proceso"))
                avance = self._informar_avance(n, len(trabajos), archivo["ruta"].name)
                try:
                    hechas = auditar_archivo(archivo["ruta"], confirmar=self._con_ajustes(archivo, datos["perfil"]), progreso=avance,
                                             **datos, **origenes[item])
                except Exception as error:    # un archivo con problemas no frena a los demás
                    fallas += 1
                    texto = "Error: " + mensaje_de_error(error)
                    self.cola.put(lambda i=item, t=texto: self.lista.set(i, "estado", t))
                    continue
                ultima = hechas[-1].id_ejecucion
                revisar = sum(int((~h.resultado.filas["categoria"].isin(SIN_ALERTA)).sum()) for h in hechas)
                texto = "Auditado: " + ("sin observaciones" if not revisar else "1 registro observado" if revisar == 1 else f"{revisar} registros observados")
                if not all(h.integridad_ok for h in hechas):
                    texto = "ALERTA: archivo modificado durante la auditoría"
                self.cola.put(lambda i=item, t=texto: self._marcar_hecho(i, t))
            return ultima, fallas

        def terminar(resultado):
            ultima, fallas = resultado
            self.cargar_historial()
            if ultima:
                self.mostrar_resultado(ultima)
            if fallas:
                messagebox.showwarning("Auditoría terminada", f"{fallas} archivo(s) no pudieron procesarse. "
                                       "El detalle consta en la columna Estado.")

        self.en_segundo_plano(trabajar, terminar, "En proceso")

    def _auditar_conjunto(self, compatibles, datos):
        entradas = [{"ruta": a["ruta"], "fuente": a["fuente"], "licencia": a["licencia"]} for _, a in compatibles]

        def trabajar():
            for item, _ in compatibles:
                self.cola.put(lambda i=item: self.lista.set(i, "estado", "En proceso (conjunta)"))
            try:
                hecha = auditar_conjunto(entradas, progreso=self._informar_avance(0, 1, f"Auditoría conjunta de {len(entradas)} archivos"), **datos)[0]
            except Exception as error:
                texto = "Error: " + mensaje_de_error(error)
                for item, _ in compatibles:
                    self.cola.put(lambda i=item, t=texto: self.lista.set(i, "estado", t))
                raise
            texto = f"Auditado en conjunto (n.º {hecha.id_ejecucion})"
            for item, _ in compatibles:
                self.cola.put(lambda i=item, t=texto: self._marcar_hecho(i, t))
            return hecha.id_ejecucion

        def terminar(numero):
            self.cargar_historial()
            self.mostrar_resultado(numero)

        self.en_segundo_plano(trabajar, terminar, "En proceso")

    def _informar_avance(self, n, total, nombre):
        """Devuelve la función que el proceso llama para informar su avance (desde el hilo de trabajo)."""
        def avance(fraccion, etapa):
            global_ = (n + fraccion) / total
            texto = (f"Archivo {n + 1} de {total} ({limpio(nombre, 40)})" if total > 1 else limpio(nombre, 50)) + f": {etapa}. {global_ * 100:.0f} %"
            self.cola.put(lambda: self._mostrar_avance(global_, texto))
        return avance

    def _mostrar_avance(self, fraccion, texto):
        if self.ocupada:
            self.progreso.stop()
            self.progreso.configure(mode="determinate", maximum=100, value=fraccion * 100)
            self.estado.set(texto)

    def _con_ajustes(self, archivo, perfil_general):
        """Aplica lo que el usuario eligió en 'Revisar columnas'."""
        def confirmar(tabla, mapeo, config):
            elegido = archivo["ajustes"].get(tabla.nombre)
            if not elegido:
                return mapeo
            # El perfil elegido en la ventana de columnas manda; si no eligió, vale el general.
            perfil = elegido.get("perfil") or perfil_general
            perfil = perfil if perfil in config["perfiles"] else None
            # Si el archivo cambió desde la revisión, se descarta lo que ya no existe.
            vigente = {k: v for k, v in elegido.items() if k not in ("fecha", "id_sensor") or v == "" or v in tabla.datos.columns}
            return detectar_mapeo(tabla.datos, config, perfil, vigente)
        return confirmar

    def _marcar_hecho(self, item, texto):
        self.lista.set(item, "estado", texto)
        self.archivos[item]["pendiente"] = False
        self._actualizar_botones()

    def mostrar_resultado(self, id_ejecucion):
        self.resultados.mostrar(id_ejecucion)
        self.pestanas.elegir("Resultados")


    def _hoja_historial(self, hoja):
        botones = ttk.Frame(hoja)
        botones.pack(fill="x", pady=(0, 10))
        estilo.boton(botones, "Ver resultados", self._abrir_historial)
        estilo.boton(botones, "Abrir carpeta", self._abrir_base)
        campos.boton_ayuda(botones, "verificar", side="right")
        estilo.boton(botones, "Verificar archivo", self._verificar, side="right", padx=(0, 6))
        marco, self.tabla_historial = estilo.tabla(hoja, {
            "id": ("N.º", 50), "fecha": ("Fecha", 140), "archivo": ("Archivo", 350), "perfil": ("Perfil", 130),
            "filas": ("Registros", 85), "revisar": ("Observados", 100), "integridad": ("Integridad", 130)}, self.escala, alto=14)
        marco.pack(fill="both", expand=True)
        self.tabla_historial.bind("<Double-1>", lambda _: self._abrir_historial())

    def cargar_historial(self):
        self.tabla_historial.delete(*self.tabla_historial.get_children())
        try:
            for e in consultas.historial():
                self.tabla_historial.insert("", "end", iid=str(e["id_ejecucion"]), values=(
                    e["id_ejecucion"], e["fecha_hora"][:16].replace("T", " "), limpio(e["tabla"], 80), estilo.nombre_perfil(e["perfil"]), e["total_filas"],
                    e["para_revisar"], "Verificada" if e["integridad_ok"] else "ALTERADA"))
        except Exception as error:
            self.estado.set("No fue posible leer el historial: " + mensaje_de_error(error))

    def _abrir_historial(self):
        seleccion = self.tabla_historial.selection()
        if seleccion:
            self.mostrar_resultado(int(seleccion[0]))

    def _abrir_base(self):
        if RUTA_RESULTADOS.exists():
            self.abrir_en_sistema(RUTA_RESULTADOS)
        else:
            messagebox.showinfo("Sin resultados", "No se registran auditorías.")

    def _verificar(self):
        ruta = filedialog.askopenfilename(title="Seleccionar archivo a verificar")
        if ruta:
            self.en_segundo_plano(lambda: consultas.comparar_archivo(ruta), lambda r: messagebox.showinfo(
                "Verificación", f"{Path(ruta).name}\n\n{r[1]}\n\nSHA-256:\n{r[0]}"), "Calculando SHA-256...")

    def abrir_en_sistema(self, carpeta):
        """Abre una CARPETA en el explorador. No abre archivos: evita ejecutar algo por error."""
        if not Path(carpeta).is_dir():
            return
        try:
            if os.name == "nt":
                os.startfile(carpeta)
            else:
                subprocess.Popen(["xdg-open", str(carpeta)])
        except OSError as error:
            messagebox.showerror("Carpeta no disponible", f"{carpeta}\n\n{error}")


    def _hoja_ayuda(self, hoja):
        texto = estilo.texto_largo(hoja)
        for titulo, parrafo in AYUDA:
            texto.insert("end", titulo + "\n", "titulo")
            texto.insert("end", parrafo + "\n")
        for categoria in reversed(CATEGORIAS):
            que, causas, hacer = EXPLICACIONES[categoria]
            texto.insert("end", f"{estilo.NOMBRE_CATEGORIA[categoria]}  ({categoria})\n", "titulo")
            texto.insert("end", f"{que}\nConsideraciones: {causas}\nAcción recomendada: {hacer}\n")
        texto.insert("end", "Descripción de los campos\n", "titulo")
        for a in campos.AYUDAS.values():
            texto.insert("end", a.titulo + "\n", "titulo")
            texto.insert("end", a.que + (f"\nFinalidad: {a.para_que}" if a.para_que else "") + (f"\n{a.ejemplo}" if a.ejemplo else "") + "\n")
        texto.configure(state="disabled")


    def en_segundo_plano(self, funcion, al_terminar, mensaje):
        """Ejecuta 'funcion' en otro hilo y 'al_terminar' de vuelta en la ventana."""
        if self.ocupada:
            return
        self.ocupada = True
        self.estado.set(mensaje)
        self.progreso.pack(side="right")
        self.progreso.start(12)
        self._actualizar_botones()
        # Se pausa el recolector de memoria mientras trabaja el hilo (requisito de tkinter).
        gc.collect()
        gc.disable()

        def hilo():
            try:
                resultado, error = funcion(), None
            except Exception as e:
                resultado, error = None, e
            self.cola.put(lambda: self._terminado(al_terminar, resultado, error))

        threading.Thread(target=hilo, daemon=True).start()

    def _terminado(self, al_terminar, resultado, error):
        self.ocupada = False
        gc.enable()
        self.progreso.stop()
        self.progreso.configure(mode="indeterminate", value=0)
        self.progreso.pack_forget()
        self.estado.set("Disponible")
        self._actualizar_botones()
        if error:
            messagebox.showerror("Operación no completada", mensaje_de_error(error))
        else:
            al_terminar(resultado)

    def _atender_cola(self):
        # tkinter solo puede tocarse desde su propio hilo: por eso la cola.
        self._turno = self.after(80, self._atender_cola)
        try:
            while True:
                self.cola.get_nowait()()
        except queue.Empty:
            pass

    def cerrar(self):
        if self.ocupada and not messagebox.askyesno("Proceso en curso", "El cierre interrumpirá el proceso en ejecución. ¿Continuar?"):
            return
        self.after_cancel(self._turno)
        self.destroy()


AYUDA = (
    ("Objetivo",
     "Detectar y clasificar fallas de sensores, errores de transmisión y posibles alteraciones antes del análisis. La aplicación señala "
     "indicios; el dictamen corresponde al especialista."),
    ("Procedimiento",
     "1. Cargar los archivos y configurar las columnas: marca temporal, sensor, variables y unidades.\n"
     "2. Declarar la procedencia de cada archivo: origen y licencia de uso.\n"
     "3. Seleccionar el perfil de reglas. Los perfiles por cultivo, zona o equipo se definen en la sección Reglas.\n"
     "4. Ejecutar la auditoría y examinar los resultados.\n"
     "5. Emitir dictamen sobre los registros observados.\n"
     "6. Utilizar los archivos CSV o la base SQLite en herramientas de análisis como Power BI.\n\n"
     "El botón «?» de cada campo describe su contenido y finalidad."),
    ("Categoría y nivel de calidad",
     "La categoría identifica la observación detectada. El nivel de calidad determina la aptitud del dato:\n"
     "Apto: cumple los controles aplicados.\nApto parcial: las variables presentes cumplen los controles; registro incompleto.\n"
     "Requiere revisión: necesita dictamen profesional.\nNo apto: medición errónea; no se recomienda su uso.\n"
     "Sin datos: la fuente no reportó valores (ausencia de medición, no error).\nNo evaluado: sin reglas aplicables.\n\n"
     "Todos los registros y todas las mediciones reciben una categoría y un nivel: ningún dato queda sin clasificar."),
    ("Rango físico y rango agronómico",
     "El rango físico delimita lo posible: una temperatura del aire de 70 °C indica una falla (No apto). El rango agronómico delimita lo "
     "esperable: una helada en floración es atípica, pero puede ser real y relevante (Requiere revisión)."),
    ("Control histórico",
     "Las variables continuas se comparan con el histórico del mismo sensor para el mes correspondiente, mediante mediana y desvío absoluto "
     "mediano (MAD). Permite detectar, por ejemplo, un barómetro que registra 600 hPa con un histórico cercano a 995 hPa."),
    ("Comparación entre sensores vecinos", "Finalidad: detectar sensores descalibrados o con deriva, por contraste con otros que miden la misma variable en condiciones comparables.\n\nProcedimiento:\n1. Cargar un archivo por estación o sensor, del mismo período.\n2. Marcar «Auditoría conjunta de todos los archivos» (sección Cargar, paso 3). Los archivos cargados por separado se auditan de forma independiente y no se comparan.\n3. Opcional: definir en el perfil de reglas la «Discrepancia máxima entre sensores» de la variable. Sin ese valor la comparación es informativa y no clasifica registros.\n4. Ejecutar la auditoría y consultar Resultados > Comparación entre sensores.\n\nCriterio:\n- Tres o más sensores: cada valor se contrasta con la mediana del conjunto en el mismo instante. El sensor que se aparta es el sospechoso.\n- Dos sensores: se informa la diferencia entre ambos, sin clasificar, porque no es posible determinar cuál es incorrecto.\n- Desvío: diferencia mediana respecto de la referencia. Deriva: variación de ese desvío entre el primer y el último cuarto del período.\n\nRequisitos: misma variable con el mismo nombre de columna y la misma unidad; mismo período y frecuencia; ubicaciones comparables. Cuando las fichas incluyen coordenadas se informa la distancia entre estaciones y se advierte si supera 50 km (parámetro distancia_max_vecinos_km de config_reglas.json). Cada archivo debe contener una sola tabla de datos."),
    ("Alcance",
     "La aptitud no certifica la veracidad del dato: una alteración dentro de los rangos admitidos puede no detectarse. Los umbrales del "
     "catálogo son provisorios y deben reemplazarse por valores con referencia técnica."),
)


def iniciar(rutas=()):
    if os.name == "nt":
        try:    # texto nítido en pantallas con zoom
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    try:
        configuracion_completa()
        app = Aplicacion(rutas)
    except Exception as error:
        raiz = tk.Tk()
        raiz.withdraw()
        messagebox.showerror("Error de inicio", f"{mensaje_de_error(error)}\n\nReglas: {RUTA_CONFIG}")
        raiz.destroy()
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(iniciar(sys.argv[1:]))
