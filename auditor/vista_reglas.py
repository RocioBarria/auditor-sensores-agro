"""Pestaña "Reglas": donde el especialista adapta los controles a su cultivo, zona o equipo."""

import json
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import campos, estilo, perfiles
from .ingesta import leer_tablas
from .proceso import leer_protegido
from .reglas import ErrorConfig, catalogo_de, palabras
from .seguridad import escribir_atomico, limpio

# Grupos del formulario: (columna, título, explicación, renglones de campos).
GRUPOS = (
    (0, "Identificación", "", (("unidad",), ("buscar",), ("excluir",))),
    (0, "Sustento técnico", "", (("fuente_umbral",),)),
    (1, "Rango físico", "Los valores externos se clasifican como No apto.", (("min", "max"),)),
    (1, "Rango agronómico", "Los valores externos se clasifican como Requiere revisión.", (("min_esperado", "max_esperado"),)),
    (1, "Comportamiento temporal y espacial", "", (("salto_max", "horas_sin_cambio"), ("diferencia_vecinos",))),
)
GRUPOS_COLUMNA = ((0, "Unidad y sustento", "", (("unidad",), ("fuente_umbral",))),) + GRUPOS[2:]
GRUPOS_NUEVA = ((0, "Denominación", "", (("nombre_variable",),)),) + GRUPOS
GRUPOS_PERFIL = ((0, "", "", (("nombre",), ("descripcion",), ("autor",))),)
CON_SUGERENCIAS = ("unidad", "fuente_umbral")
# Nombre del campo en pantalla -> nombre con que se guarda
GUARDAR_COMO = {"fuente_umbral": "fuente"}
CAMPOS = [c for _, _, _, renglones in GRUPOS for renglon in renglones for c in renglon]


class VistaReglas(ttk.Frame):
    def __init__(self, padre, app):
        super().__init__(padre)
        self.app = app
        arriba = ttk.Frame(self)
        arriba.pack(fill="x")
        ttk.Label(arriba, text="Perfil de reglas").pack(side="left", padx=(0, 8))
        self.lista = ttk.Combobox(arriba, state="readonly", width=28)
        self.lista.pack(side="left")
        campos.boton_ayuda(arriba, "reglas_perfil", side="left", padx=(6, 14))
        self.lista.bind("<<ComboboxSelected>>", lambda _: self.mostrar())
        estilo.boton(arriba, "Nuevo perfil", self.nuevo)
        estilo.boton(arriba, "Importar", self.importar)
        self.b_exportar = estilo.boton(arriba, "Exportar", self.exportar)
        self.b_eliminar = estilo.boton(arriba, "Eliminar", self.eliminar)
        self.descripcion = tk.StringVar()
        d = ttk.Label(self, textvariable=self.descripcion, style="Suave.TLabel", justify="left")
        d.pack(fill="x", pady=(10, 8))
        d.bind("<Configure>", lambda e: d.configure(wraplength=max(200, e.width - 10)))

        abajo = ttk.Frame(self)
        abajo.pack(side="bottom", fill="x", pady=(10, 0))
        self.b_editar = estilo.boton(abajo, "Editar regla", self.editar)
        self.b_nueva = estilo.boton(abajo, "Nueva variable", self.nueva_variable)
        self.b_restaurar = estilo.boton(abajo, "Restablecer regla original", self.restaurar)
        marco, self.tabla = estilo.tabla(self, {
            "variable": ("Variable", 200), "unidad": ("Unidad", 100), "fisico": ("Rango físico", 110),
            "esperado": ("Rango agronómico", 135), "salto": ("Variación", 80), "horas": ("Persistencia", 95), "vecinos": ("Discrepancia", 100),
            "origen": ("Regla", 85), "fuente": ("Referencia técnica", 140)}, app.escala, alto=10)
        marco.pack(fill="both", expand=True)
        self.tabla.bind("<Double-1>", lambda _: self.editar())
        self.recargar()


    def recargar(self, elegir=None):
        try:
            self.config_reglas = perfiles.configuracion_completa()
        except ErrorConfig as error:
            messagebox.showerror("Error en las reglas", str(error))
            return
        nombres = list(self.config_reglas["perfiles"])
        actual = elegir or self.lista.get()
        self.lista.configure(values=nombres)
        self.lista.set(actual if actual in nombres else nombres[0])
        self.mostrar()
        self.app.perfiles_cambiaron(self.config_reglas)

    @property
    def perfil(self):
        return self.config_reglas["perfiles"][self.lista.get()]

    def mostrar(self):
        p, propio = self.perfil, self.perfil.get("propio")
        texto = p.get("descripcion", "")
        if propio:
            texto += f"   Responsable: {p.get('autor') or 'no informado'}. Última modificación: {p.get('fecha', '-')}."
        else:
            texto += "   Perfil de referencia, sin edición. La opción «Nuevo perfil» genera una copia editable."
        if self.config_reglas["avisos_perfiles"]:
            texto += "\nPerfiles no cargados: " + "; ".join(self.config_reglas["avisos_perfiles"])
        self.descripcion.set(texto)
        for b in (self.b_eliminar, self.b_exportar, self.b_editar, self.b_nueva, self.b_restaurar):
            b.state(["!disabled"] if propio else ["disabled"])

        self.tabla.delete(*self.tabla.get_children())
        self.filas = {}
        for columna, regla in p.get("variables", {}).items():
            self._fila("variables", columna, regla, "por columna")
        propias = p.get("catalogo", {})
        # Primero lo que definió el especialista; después, en orden alfabético.
        todas = sorted(catalogo_de(self.config_reglas, self.lista.get()).items(),
                       key=lambda par: (par[0] not in propias, estilo.alfabetico(estilo.nombre_variable(par[0]))))
        for variable, regla in todas:
            origen = "original"
            if variable in propias:
                origen = "modificada" if variable in self.config_reglas["variables_agro"] else "propia"
            self._fila("catalogo", variable, regla, origen)

    def _fila(self, seccion, nombre, regla, origen):
        def rango(a, b):
            a, b = regla.get(a), regla.get(b)
            return "-" if a is None and b is None else f"{'-' if a is None else a} a {'-' if b is None else b}"

        def dato(k):
            return "-" if regla.get(k) in (None, "") else regla[k]

        item = self.tabla.insert("", "end", values=(
            estilo.nombre_variable(nombre) if seccion == "catalogo" else nombre, dato("unidad"), rango("min", "max"), rango("min_esperado", "max_esperado"), dato("salto_max"),
            dato("horas_sin_cambio"), dato("diferencia_vecinos"), origen, dato("fuente")), tags=("APTO",) if origen in ("modificada", "propia") else ())
        self.filas[item] = (seccion, nombre, regla)


    def nuevo(self):
        base = self.lista.get()

        def crear(datos):
            if datos["nombre"] in self.config_reglas["perfiles"]:
                raise ErrorConfig("Existe un perfil con la misma denominación.")
            copia = perfiles.limpiar(self.perfil)
            copia.update(datos)
            perfiles.guardar(copia)
            self.recargar(datos["nombre"])

        formulario(self.app, "Nuevo perfil de reglas", f"Copia editable del perfil «{base}».",
                   GRUPOS_PERFIL, {"autor": self.app.analista.get()}, crear)

    def importar(self):
        ruta = filedialog.askopenfilename(title="Importar perfil", filetypes=[("Perfil", "*.json")])
        if not ruta:
            return
        try:
            perfil = perfiles.leer_perfil(ruta)
            if perfil["nombre"] in self.config_reglas["perfiles"]:
                raise ErrorConfig(f"Existe un perfil denominado «{perfil['nombre']}».")
            perfiles.guardar(perfil)
        except (ErrorConfig, OSError) as error:
            messagebox.showerror("Importación no completada", str(error))
            return
        self.recargar(perfil["nombre"])
        messagebox.showinfo("Perfil importado", "Se recomienda verificar el responsable y las referencias técnicas antes de su aplicación.")

    def exportar(self):
        ruta = filedialog.asksaveasfilename(title="Exportar perfil", defaultextension=".json",
                                            initialfile=perfiles.ruta_de(self.lista.get()).name, filetypes=[("Perfil", "*.json")])
        if ruta:
            try:
                escribir_atomico(Path(ruta), json.dumps(perfiles.limpiar(self.perfil), ensure_ascii=False, indent=2))
            except OSError as error:
                messagebox.showerror("Exportación no completada", str(error))

    def eliminar(self):
        nombre = self.lista.get()
        if messagebox.askyesno("Eliminar perfil", f"Se eliminará el perfil «{nombre}». Las auditorías realizadas no se modifican "
                               "y el archivo se conserva con extensión .eliminado. ¿Continuar?"):
            try:
                perfiles.eliminar(nombre)
            except OSError as error:
                messagebox.showerror("Eliminación no completada", str(error))
            self.recargar()


    def editar(self):
        seleccion = self.tabla.selection()
        if not self.perfil.get("propio"):
            messagebox.showinfo("Perfil de referencia", "El perfil no admite modificaciones. La opción «Nuevo perfil» genera una copia editable.")
            return
        if not seleccion:
            messagebox.showinfo("Selección requerida", "Debe seleccionarse una variable de la tabla.")
            return
        seccion, nombre, regla = self.filas[seleccion[0]]
        formulario(self.app, f"Regla: {estilo.nombre_variable(nombre) if seccion == 'catalogo' else nombre}", NOTA_REGLA,
                   GRUPOS if seccion == "catalogo" else GRUPOS_COLUMNA, regla,
                   lambda datos: self.guardar_regla(seccion, nombre, datos), self.elegir_columna)

    def nueva_variable(self):
        def crear(datos):
            nombre = re.sub(r"\s+", "_", datos.pop("nombre_variable").strip()).lower()
            if nombre in catalogo_de(self.config_reglas, self.lista.get()):
                raise ErrorConfig("Existe una variable con la misma denominación.")
            self.guardar_regla("catalogo", nombre, datos)

        formulario(self.app, "Nueva variable", NOTA_REGLA, GRUPOS_NUEVA, {}, crear, self.elegir_columna)

    def elegir_columna(self, entrada, formulario_abierto):
        """Botón «Elegir columna»: toma las palabras del título de una columna de un archivo cargado."""
        rutas = [a["ruta"] for a in self.app.archivos.values()]
        if not rutas:
            messagebox.showinfo("Sin archivos", "Se requiere un archivo cargado en la sección Cargar. Los términos también pueden ingresarse manualmente.",
                                parent=formulario_abierto)
            return
        ruta = next((self.app.archivos[i]["ruta"] for i in self.app.lista.selection() if i in self.app.archivos), rutas[0])

        def mostrar(tablas):
            v = estilo.ventana(formulario_abierto, f"Columnas de {ruta.name}", 460, 460, self.app.escala)
            pie = ttk.Frame(v, padding=14)
            pie.pack(side="bottom", fill="x")
            marco, lista = estilo.tabla(v, {"columna": ("Columnas disponibles", 400)}, self.app.escala)
            marco.pack(fill="both", expand=True, padx=14, pady=(14, 0))
            nombres = list(dict.fromkeys(c for t in tablas for c in t.datos.columns))
            for c in nombres:
                lista.insert("", "end", values=(limpio(c, 80),))

            def usar(*_):
                if lista.selection():
                    frase = " ".join(palabras(nombres[lista.index(lista.selection()[0])]))[:60]
                    actual = entrada.get().strip().rstrip(",")
                    entrada.delete(0, "end")
                    entrada.insert(0, f"{actual}, {frase}" if actual else frase)
                    cerrar()

            def cerrar():
                v.destroy()
                formulario_abierto.grab_set()

            v.usar, v.lista = usar, lista
            v.protocol("WM_DELETE_WINDOW", cerrar)
            lista.bind("<Double-1>", usar)
            estilo.boton(pie, "Seleccionar", usar, principal=True, side="right")
            estilo.boton(pie, "Cancelar", cerrar, side="right", padx=8)
            v.grab_set()
            self.ventana_elegir = v

        self.app.en_segundo_plano(lambda: leer_tablas(leer_protegido(ruta), ruta), mostrar, f"Procesando {ruta.name}...")

    def guardar_regla(self, seccion, nombre, datos):
        regla = {}
        for campo in CAMPOS:
            clave, texto = GUARDAR_COMO.get(campo, campo), datos.get(campo, "")
            if clave in ("buscar", "excluir"):
                if seccion == "catalogo":
                    regla[clave] = [x.strip() for x in texto.split(",") if x.strip()]
            elif clave in ("unidad", "fuente"):
                regla[clave] = texto.strip()
            else:
                regla[clave] = perfiles.a_numero_o_nada(texto, campos.AYUDAS[campo].titulo)
        perfil = perfiles.limpiar(self.perfil)
        perfil.setdefault(seccion, {})[nombre] = regla
        perfiles.guardar(perfil)
        self.recargar()

    def restaurar(self):
        seleccion = self.tabla.selection()
        if not seleccion or not self.perfil.get("propio"):
            return
        seccion, nombre, _ = self.filas[seleccion[0]]
        perfil = perfiles.limpiar(self.perfil)
        if nombre not in perfil.get(seccion, {}):
            messagebox.showinfo("Sin cambios", "La variable utiliza la regla original.")
            return
        del perfil[seccion][nombre]
        try:
            perfiles.guardar(perfil)
        except (ErrorConfig, OSError) as error:
            messagebox.showerror("Operación no completada", str(error))
        self.recargar()


NOTA_REGLA = "Los campos sin valor deshabilitan el control correspondiente."


def formulario(app, titulo, nota, grupos, valores, al_guardar, elegir_columna=None):
    """Formulario por grupos. Si al_guardar lanza ErrorConfig, muestra el motivo y no se cierra."""
    dos = any(columna for columna, *_ in grupos)
    v = estilo.ventana(app, titulo, 1000 if dos else 620, 640 if dos else 430, app.escala)
    pie = ttk.Frame(v, padding=16)
    pie.pack(side="bottom", fill="x")
    ttk.Label(v, text=nota, style="Suave.TLabel", padding=(18, 14, 18, 4)).pack(anchor="w")
    marco, zona = campos.zona_desplazable(v)
    marco.pack(fill="both", expand=True, padx=(18, 8))
    columnas = []
    for c in (0, 1) if dos else (0,):
        zona.columnconfigure(c, weight=1, uniform="grupos")
        cuadro = ttk.Frame(zona, padding=(0 if c == 0 else 16, 0, 16 if c == 0 else 8, 0))
        cuadro.grid(row=0, column=c, sticky="new")
        columnas.append(cuadro)

    v.entradas = {}
    for columna, encabezado, explicacion, renglones in grupos:
        cuadro = columnas[columna]
        if encabezado:
            ttk.Label(cuadro, text=encabezado, style="Seccion.TLabel").pack(anchor="w", pady=(8, 0))
        if explicacion:
            ttk.Label(cuadro, text=explicacion, style="Suave.TLabel").pack(anchor="w")
        for renglon in renglones:
            linea = ttk.Frame(cuadro)
            linea.pack(fill="x", pady=3)
            for n, clave in enumerate(renglon):
                linea.columnconfigure(n, weight=1, uniform="renglon")
                extra = None
                if clave == "buscar" and elegir_columna:
                    extra = ("Seleccionar columna", lambda: elegir_columna(v.entradas["buscar"], v))
                campo = campos.Campo(linea, clave, "sugerencias" if clave in CON_SUGERENCIAS else "texto",
                                     nota="obligatorio" if clave in ("nombre", "nombre_variable") else "", extra=extra)
                campo.grid(row=0, column=n, sticky="new", padx=(0 if n == 0 else 8, 0))
                valor = valores.get(GUARDAR_COMO.get(clave, clave))
                campo.control.insert(0, ", ".join(valor) if isinstance(valor, list) else "" if valor is None else str(valor))
                v.entradas[clave] = campo.control

    error_visible = tk.StringVar()

    def guardar():
        try:
            al_guardar({k: e.get() for k, e in v.entradas.items()})
        except (ErrorConfig, ValueError) as error:
            error_visible.set(str(error))
        except OSError as error:
            error_visible.set(f"No fue posible guardar: {error}")
        else:
            campos.cerrar_globo()
            v.destroy()

    v.guardar, v.error = guardar, error_visible
    estilo.boton(pie, "Guardar", guardar, principal=True, side="right")
    estilo.boton(pie, "Cancelar", v.destroy, side="right", padx=8)
    ttk.Label(pie, textvariable=error_visible, style="Alerta.TLabel", wraplength=int((560 if dos else 280) * app.escala)).pack(side="left")
    next(iter(v.entradas.values())).focus_set()
    v.grab_set()
    return v
