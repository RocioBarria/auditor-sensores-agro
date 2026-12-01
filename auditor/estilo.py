"""Aspecto de la ventana: colores, tipografía y piezas que se repiten."""

import os
import tkinter as tk
import unicodedata
import tkinter.font
from tkinter import ttk

from .clasificador import NOMBRE_CALIDAD, NOMBRE_CATEGORIA  # noqa: F401

# Fondo blanco y acento negro. Ámbar y rojo solo para el estado de los datos.
BLANCO = "#ffffff"
TEXTO = "#1a1a1a"
SUAVE = "#5f5f5f"
LINEA = "#dcdcdc"
ACENTO = "#000000"
ACENTO_OSCURO = "#333333"
ACENTO_CLARO = "#f2f2f2"
APAGADO = "#9c9c9c"

COLOR_CALIDAD = {"APTO": "#000000", "APTO_PARCIAL": "#6e6e6e", "REVISAR": "#b9770e", "NO_APTO": "#a63a3a", "SIN_DATOS": "#a3a3a3", "SIN_EVALUAR": "#cfcfcf"}
# Los grises claros no se leen como texto: para las referencias se usa este color.
TEXTO_CALIDAD = {"SIN_DATOS": "#7a7a7a", "SIN_EVALUAR": "#8f8f8f"}

NOMBRE_VARIABLE = {
    "ph": "pH", "co2": "CO2", "temperatura_aire": "Temperatura del aire", "temperatura_suelo": "Temperatura del suelo",
    "punto_rocio": "Punto de rocío", "humedad_suelo_fraccion": "Humedad del suelo (fracción)", "humedad_suelo": "Humedad del suelo",
    "humedad_especifica": "Humedad específica", "humedad_hoja": "Humedad foliar", "evapotranspiracion": "Evapotranspiración",
    "precipitacion": "Precipitación", "viento_direccion": "Dirección del viento", "viento_velocidad": "Velocidad del viento",
    "tension_vapor": "Tensión de vapor", "presion_atmosferica": "Presión atmosférica", "radiacion": "Radiación",
    "indice_vegetacion": "Índice de vegetación", "bateria": "Batería", "senal_radio": "Intensidad de señal (RSSI)",
    "heliofania": "Heliofanía efectiva", "heliofania_relativa": "Heliofanía relativa", "horas_frio": "Horas de frío"}


def nombre_variable(variable):
    """'temperatura_aire' -> 'Temperatura del aire'. Las propias se muestran sin guiones."""
    return NOMBRE_VARIABLE.get(variable, variable.replace("_", " ").capitalize())


def alfabetico(texto):
    """Para ordenar sin que los acentos manden las palabras al final."""
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def barra_automatica(barra, contenido):
    """La barra de desplazamiento aparece solo cuando hace falta."""
    def poner(desde, hasta):
        if float(desde) <= 0 and float(hasta) >= 1:
            barra.pack_forget()
        elif not barra.winfo_manager():
            barra.pack(side="right", fill="y", before=contenido)
        barra.set(desde, hasta)
    return poner


def nombre_perfil(perfil):
    """Las auditorías viejas guardaron los nombres anteriores."""
    return {"automatico": "General", "nasa_power": "NASA POWER"}.get(perfil, perfil)


def nombre_sensor(sensor):
    return "No identificado" if sensor == "SIN_ID" else sensor


FUENTE = "Segoe UI" if os.name == "nt" else "DejaVu Sans"


def preparar(raiz):
    """Define los estilos y devuelve la escala de la pantalla."""
    raiz.configure(bg=BLANCO)
    e = ttk.Style(raiz)
    e.theme_use("clam")
    e.configure(".", font=(FUENTE, 10), background=BLANCO, foreground=TEXTO, bordercolor=LINEA,
                lightcolor=BLANCO, darkcolor=BLANCO, troughcolor=BLANCO, focuscolor=ACENTO)
    e.configure("Titulo.TLabel", font=(FUENTE, 17, "bold"), foreground=ACENTO)
    e.configure("Seccion.TLabel", font=(FUENTE, 11, "bold"))
    e.configure("Suave.TLabel", foreground=SUAVE)
    e.configure("Chico.TLabel", foreground=SUAVE, font=(FUENTE, 8))
    e.configure("Alerta.TLabel", foreground=COLOR_CALIDAD["NO_APTO"])

    e.configure("TButton", padding=(12, 6), background=BLANCO, foreground=ACENTO, bordercolor="#b5b5b5", relief="solid", borderwidth=1)
    e.map("TButton", background=[("disabled", BLANCO), ("active", ACENTO_CLARO)], foreground=[("disabled", APAGADO)],
          bordercolor=[("disabled", LINEA), ("focus", ACENTO), ("active", ACENTO)])
    e.configure("Principal.TButton", background=ACENTO, foreground=BLANCO, bordercolor=ACENTO,
                font=(FUENTE, 11, "bold"), padding=(22, 9))
    e.map("Principal.TButton", background=[("disabled", "#bdbdbd"), ("active", ACENTO_OSCURO)],
          foreground=[("disabled", BLANCO)], bordercolor=[("disabled", "#bdbdbd"), ("focus", ACENTO_OSCURO)])

    e.configure("Ayuda.TButton", padding=(2, 3), font=(FUENTE, 9, "bold"))
    e.configure("Campo.TButton", padding=(8, 3), font=(FUENTE, 9))

    for nombre in ("TEntry", "TCombobox"):
        e.configure(nombre, fieldbackground=BLANCO, background=BLANCO, bordercolor=LINEA, padding=4, arrowcolor=ACENTO)
        e.map(nombre, fieldbackground=[("readonly", BLANCO), ("disabled", BLANCO)], bordercolor=[("focus", ACENTO)],
              lightcolor=[("focus", BLANCO)], darkcolor=[("focus", BLANCO)],
              selectbackground=[("readonly", BLANCO), ("!readonly", ACENTO)],
              selectforeground=[("readonly", TEXTO), ("!readonly", BLANCO)])
    raiz.option_add("*TCombobox*Listbox.background", BLANCO)
    raiz.option_add("*TCombobox*Listbox.selectBackground", ACENTO)
    raiz.option_add("*TCombobox*Listbox.selectForeground", BLANCO)

    alto = tkinter.font.Font(font=(FUENTE, 10)).metrics("linespace") + 12
    e.configure("Treeview", rowheight=alto, background=BLANCO, fieldbackground=BLANCO, bordercolor=LINEA, relief="flat")
    e.configure("Treeview.Heading", font=(FUENTE, 10, "bold"), background=BLANCO, foreground=ACENTO, padding=6, relief="flat")
    e.map("Treeview.Heading", background=[("active", ACENTO_CLARO)])
    e.map("Treeview", background=[("selected", "#e4e4e4")], foreground=[("selected", TEXTO)])

    e.configure("Vertical.TScrollbar", background="#e6e6e6", bordercolor=BLANCO, arrowcolor=SUAVE, gripcount=0)
    e.map("Vertical.TScrollbar", background=[("active", "#cccccc"), ("disabled", BLANCO)])
    e.configure("Horizontal.TProgressbar", background=ACENTO, troughcolor=ACENTO_CLARO, bordercolor=BLANCO)
    e.configure("TCheckbutton", background=BLANCO, indicatorcolor=BLANCO)
    e.map("TCheckbutton", background=[("active", BLANCO)], indicatorcolor=[("selected", ACENTO), ("disabled", LINEA)],
          foreground=[("disabled", APAGADO)])
    e.configure("TRadiobutton", background=BLANCO, indicatorcolor=BLANCO)
    e.map("TRadiobutton", background=[("active", BLANCO)], indicatorcolor=[("selected", ACENTO)])
    return max(1.0, raiz.winfo_fpixels("1i") / 96)


def boton(padre, texto, accion, principal=False, **pack):
    b = ttk.Button(padre, text=texto, command=accion, style="Principal.TButton" if principal else "TButton")
    b.pack(**(pack or {"side": "left", "padx": (0, 8)}))
    return b


def tabla(padre, columnas, escala=1.0, alto=8, seleccion="browse"):
    """Tabla con barra de desplazamiento. columnas: {clave: (título, ancho)}"""
    marco = ttk.Frame(padre)
    t = ttk.Treeview(marco, columns=list(columnas), show="headings", height=alto, selectmode=seleccion)
    for clave, (titulo, ancho) in columnas.items():
        t.heading(clave, text=titulo, anchor="w")
        t.column(clave, width=int(ancho * escala), minwidth=int(45 * escala), stretch=clave == list(columnas)[-1])
    barra = ttk.Scrollbar(marco, command=t.yview)
    t.pack(side="left", fill="both", expand=True)
    t.configure(yscrollcommand=barra_automatica(barra, t))
    for calidad, color in COLOR_CALIDAD.items():
        t.tag_configure(calidad, foreground=TEXTO_CALIDAD.get(calidad, color))
    return marco, t


def texto_largo(padre):
    """Cuadro de lectura con títulos. Devuelve el Text."""
    texto = tk.Text(padre, wrap="word", font=(FUENTE, 10), padx=16, pady=12, bg=BLANCO, fg=TEXTO, relief="flat",
                    highlightthickness=1, highlightbackground=LINEA, highlightcolor=LINEA,
                    selectbackground=ACENTO, selectforeground=BLANCO, inactiveselectbackground="#e4e4e4")
    barra = ttk.Scrollbar(padre, command=texto.yview)
    texto.configure(yscrollcommand=barra.set)
    barra.pack(side="right", fill="y")
    texto.pack(fill="both", expand=True)
    texto.tag_configure("titulo", font=(FUENTE, 11, "bold"), foreground=ACENTO, spacing1=12, spacing3=3)
    return texto


class Pestanas(ttk.Frame):
    """Barra de pestañas con subrayado de color (más sobria que la de ttk)."""

    def __init__(self, padre, chica=False):
        super().__init__(padre)
        self.barra = ttk.Frame(self)
        self.barra.pack(fill="x")
        tk.Frame(self, bg=LINEA, height=1).pack(fill="x")
        self.cuerpo = ttk.Frame(self)
        self.cuerpo.pack(fill="both", expand=True)
        self.hojas, self.actual = {}, None
        self.letra = (FUENTE, 10 if chica else 11)

    def agregar(self, nombre, margen=(0, 14, 0, 0)):
        hoja = ttk.Frame(self.cuerpo, padding=margen)
        caja = tk.Frame(self.barra, bg=BLANCO)
        caja.pack(side="left", padx=(0, 22))
        etiqueta = tk.Label(caja, text=nombre, bg=BLANCO, fg=SUAVE, font=self.letra, cursor="hand2", pady=7, takefocus=1,
                            highlightthickness=1, highlightbackground=BLANCO, highlightcolor=ACENTO)
        etiqueta.pack()
        raya = tk.Frame(caja, bg=BLANCO, height=3)
        raya.pack(fill="x")
        for evento in ("<Button-1>", "<Return>", "<space>"):    # también con teclado
            etiqueta.bind(evento, lambda _, n=nombre: self.elegir(n))
        self.hojas[nombre] = (hoja, etiqueta, raya)
        if self.actual is None:
            self.elegir(nombre)
        return hoja

    def elegir(self, nombre):
        for n, (hoja, etiqueta, raya) in self.hojas.items():
            activa = n == nombre
            etiqueta.configure(fg=ACENTO if activa else SUAVE, font=self.letra + (("bold",) if activa else ()))
            raya.configure(bg=ACENTO if activa else BLANCO)
            if activa:
                hoja.pack(fill="both", expand=True)
            else:
                hoja.pack_forget()
        self.actual = nombre


def ventana(padre, titulo, ancho, alto, escala):
    """Ventana secundaria centrada sobre la principal."""
    v = tk.Toplevel(padre)
    v.title(titulo)
    v.configure(bg=BLANCO)
    ancho = min(int(ancho * escala), v.winfo_screenwidth() - 40)
    alto = min(int(alto * escala), v.winfo_screenheight() - 100)
    raiz = padre.winfo_toplevel()
    x = max(0, raiz.winfo_rootx() + (raiz.winfo_width() - ancho) // 2)
    y = max(0, raiz.winfo_rooty() + (raiz.winfo_height() - alto) // 3)
    v.geometry(f"{ancho}x{alto}+{x}+{y}")
    v.transient(raiz)
    return v
