"""Campos de entrada: denominación, condición (opcional u obligatorio), ejemplo y botón "?" con la descripción."""

import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

from . import estilo


@dataclass
class Ayuda:
    titulo: str          # cómo se llama el campo
    que: str             # qué se debe ingresar
    ejemplo: str = ""    # se ve siempre debajo del campo
    para_que: str = ""   # por qué se pide
    opciones: tuple = ()


AYUDAS = {
    "perfil": Ayuda(
        "Perfil de reglas",
        "Conjunto de umbrales con el que se controlan los datos. La selección automática asigna las reglas según el nombre de las columnas.\n\n"
        "Los perfiles específicos por cultivo, zona o equipo se definen en la sección Reglas.",
        "", "Adecuar el control a las condiciones del sistema productivo analizado."),
    "analista": Ayuda(
        "Responsable de la auditoría",
        "Nombre y apellido de la persona que realiza el control.",
        "Ejemplo: Ana Pérez", "Trazabilidad. Se registra en el informe y en la base local."),
    "fuente": Ayuda(
        "Origen de los datos",
        "Organismo, institución o repositorio que publica los datos. Se recomienda indicar la dirección web de descarga.",
        "Ejemplo: INTA, o dirección web de la descarga",
        "Permitir la verificación independiente de los datos.",
        ("INTA", "Servicio Meteorológico Nacional (SMN)", "NASA POWER", "Bolsa de Comercio de Rosario", "Portal de datos abiertos",
         "Universidad o grupo de investigación", "Red de sensores propia", "Provisto por terceros")),
    "licencia": Ayuda(
        "Licencia de uso",
        "Condiciones legales establecidas por el titular para utilizar los datos. Suele figurar en el sitio de descarga como «Licencia», "
        "«Términos y condiciones» o «Aviso legal».\n\nSi no se conoce, corresponde seleccionar «No determinada»: queda constancia de que "
        "está pendiente de verificación.",
        "Ejemplo: Creative Commons CC BY 4.0",
        "Documentar el respaldo legal del uso. La aplicación registra lo declarado, no lo verifica.",
        ("No determinada", "Uso libre con cita de la fuente", "Creative Commons CC BY 4.0 (atribución)",
         "Creative Commons CC BY-SA 4.0 (atribución, compartir igual)", "Creative Commons CC BY-NC 4.0 (atribución, no comercial)",
         "CC0 / dominio público", "Open Database License (ODbL)", "Uso académico exclusivo",
         "Datos propios", "Autorización escrita del titular", "Uso restringido o confidencial")),
    "col_perfil": Ayuda(
        "Perfil de reglas",
        "Perfil aplicado a este archivo. La opción automática utiliza el perfil definido en la sección Cargar."),
    "col_fecha": Ayuda(
        "Marca temporal",
        "Columna con la fecha y hora de cada lectura. Las fechas distribuidas en varias columnas (por ejemplo, año y día juliano) se detectan "
        "automáticamente. Si el archivo no incluye fecha, corresponde seleccionar «No disponible».",
        "", "Control de duplicados, orden cronológico y períodos sin registro."),
    "col_id_sensor": Ayuda(
        "Identificador del sensor",
        "Columna que identifica al sensor o a la estación. Si el archivo contiene un único sensor, corresponde seleccionar «No disponible».",
        "", "Evaluar cada sensor por separado y compararlos entre sí."),
    "col_variable": Ayuda(
        "Asignación de variables",
        "Variable que mide cada columna. Se indican entre corchetes el rango físico y la unidad, que debe coincidir con la del archivo.\n\n"
        "«Automático» corresponde a la detección por nombre. «Sin reglas» excluye la columna del control.",
        "", "Una unidad incorrecta (por ejemplo, °F en lugar de °C) genera falsos positivos."),
    "reglas_perfil": Ayuda(
        "Perfil de reglas",
        "Los perfiles «General» y «NASA POWER» son de referencia y no admiten modificaciones. La opción «Nuevo perfil» genera una copia editable.\n\n"
        "«Importar» incorpora un perfil externo. «Exportar» guarda el perfil en un archivo para su intercambio."),
    "nombre": Ayuda("Nombre del perfil", "Denominación del perfil. Hasta 40 caracteres: letras, números, espacios, puntos o guiones.",
                    "Ejemplo: Soja R3 - Centro de Santa Fe"),
    "descripcion": Ayuda("Ámbito de aplicación", "Cultivo, estado fenológico, zona, período o equipamiento para el que se definen los umbrales.",
                         "Ejemplo: Soja en R3, centro de Santa Fe, diciembre a febrero", "Evitar la aplicación del perfil fuera de su contexto."),
    "autor": Ayuda("Responsable del perfil", "Profesional o equipo técnico que define los umbrales.", "Ejemplo: Equipo de Agroclimatología"),
    "nombre_variable": Ayuda("Nombre de la variable", "Denominación de la magnitud, sin unidad. Debe comenzar con una letra.", "Ejemplo: temperatura de canopia"),
    "unidad": Ayuda("Unidad de medida", "Unidad en la que se expresan los valores del archivo.", "Ejemplo: °C",
                    "Los umbrales deben expresarse en la misma unidad.",
                    ("°C", "%", "mm", "m/s", "km/h", "hPa", "kPa", "MJ/m2/dia", "W/m2", "g/kg", "fraccion 0-1", "pH", "dS/m", "uS/cm", "ppm",
                     "mg/kg", "horas/dia", "lux", "V")),
    "min": Ayuda("Límite físico inferior", "Valor mínimo físicamente posible para la variable.", "Ejemplo: -30",
                 "Los valores inferiores se clasifican como «No apto»."),
    "max": Ayuda("Límite físico superior", "Valor máximo físicamente posible para la variable.", "Ejemplo: 55",
                 "Los valores superiores se clasifican como «No apto»."),
    "min_esperado": Ayuda("Límite agronómico inferior", "Valor mínimo esperable según cultivo, zona y época.", "Ejemplo: 2 (riesgo de helada)",
                          "Los valores inferiores se clasifican como «Requiere revisión»: pueden corresponder a un evento real."),
    "max_esperado": Ayuda("Límite agronómico superior", "Valor máximo esperable según cultivo, zona y época.", "Ejemplo: 38 (estrés térmico)",
                          "Los valores superiores se clasifican como «Requiere revisión»: pueden corresponder a un evento real."),
    "salto_max": Ayuda("Variación máxima entre lecturas", "Máxima diferencia admitida entre dos lecturas consecutivas. Depende de la frecuencia de "
                       "muestreo. No se recomienda en variables intermitentes, como la precipitación.", "Ejemplo: 15",
                       "Detección de picos por fallas eléctricas o alteración de datos."),
    "horas_sin_cambio": Ayuda("Persistencia máxima (horas)", "Tiempo máximo admitido con un valor idéntico. No se recomienda en variables en las que la "
                              "repetición es normal, como la precipitación nula.", "Ejemplo: 24", "Detección de sensores detenidos o desconectados."),
    "diferencia_vecinos": Ayuda("Discrepancia máxima entre sensores", "Máxima diferencia admitida respecto de la mediana de los sensores. Requiere al menos tres "
                                "sensores en ubicaciones comparables y la auditoría conjunta de sus archivos. Procedimiento completo: "
                                "Ayuda > Comparación entre sensores vecinos.", "Ejemplo: 3", "Detección de deriva y pérdida de calibración."),
    "fuente_umbral": Ayuda("Referencia técnica", "Publicación, norma, manual o criterio profesional que fundamenta los umbrales.",
                           "Ejemplo: Manual del fabricante, sección 4.2", "Se incluye en el informe como sustento de la auditoría.",
                           ("Manual del fabricante: ", "Publicación científica: ", "Estadísticas climatológicas del SMN: ", "Informe técnico del INTA: ",
                            "Norma o protocolo: ", "Criterio profesional: ", "Provisorio, sin referencia")),
    "buscar": Ayuda("Términos de identificación", "Términos presentes en el encabezado de la columna, separados por comas. El asterisco final indica prefijo. "
                    "«Seleccionar columna» los obtiene de un archivo cargado.", "Ejemplo: canopia, temp* hoja",
                    "Detección automática de la variable en otros archivos."),
    "excluir": Ayuda("Términos de exclusión", "Términos que descartan la asignación cuando figuran en el encabezado, separados por comas.", "Ejemplo: fahrenheit, kelvin"),
    "decision": Ayuda(
        "Dictamen",
        "Resolución del especialista sobre el registro observado.\n\nEvento real: el dato es atípico pero válido.\nAnomalía confirmada: el dato no es válido.\n"
        "Pendiente: requiere verificación adicional.\n\nCada dictamen se conserva con fecha y responsable; los anteriores no se sobrescriben."),
    "motivo": Ayuda("Fundamento", "Evidencia o criterio técnico que sustenta el dictamen.", "Ejemplo: Concordancia con la estación vecina",
                    "Justificar la decisión ante terceros.",
                    ("Concordancia con otra estación: ", "Evento meteorológico confirmado: ", "Labor o riego en el lote: ", "Mantenimiento o calibración del sensor",
                     "Falla o desconexión del sensor", "Reemplazo o reubicación del equipo", "Sin concordancia con otras fuentes",
                     "Consulta pendiente al proveedor de los datos")),
    "calidad": Ayuda(
        "Niveles de calidad",
        "Apto (negro): cumple los controles aplicados.\nApto parcial (gris): las variables presentes cumplen los controles; el registro está incompleto.\n"
        "Requiere revisión (ámbar): necesita criterio profesional.\nNo apto (rojo): medición errónea; no se recomienda su uso.\n"
        "Sin datos (gris medio): la fuente no reportó valores; no es un error de medición.\n"
        "No evaluado (gris claro): sin reglas aplicables."),
    "serie": Ayuda("Serie", "Variable y sensor representados. Al posicionar el cursor sobre una marca se informan el registro y la observación."),
    "conjunto": Ayuda(
        "Auditoría conjunta",
        "Procesa todos los archivos de la lista como una única serie. Cada archivo se identifica como un sensor, según la ficha de la "
        "estación o, en su defecto, el nombre del archivo.\n\nHabilita la comparación entre sensores, que requiere al menos tres archivos de "
        "la misma variable y período. Los archivos deben contener una sola tabla y se interpretan con la configuración automática.",
        "", "Detectar deriva o fallas de un sensor por contraste con estaciones de ubicación comparable."),
    "exportacion": Ayuda(
        "Tipo de exportación",
        "Dataset completo etiquetado: todas las filas originales con aptitud, categoría, motivo, dictamen, id_auditoria y hash_origen.\n\n"
        "Dataset depurado: solo registros Apto y Apto parcial. Las variables se expresan como números con punto decimal y los valores no "
        "aptos quedan vacíos, sin códigos como -999.\n\nModelo para Power BI: tabla de hechos con una fila por medición y tablas de "
        "dimensiones de sensores (con coordenadas), variables y categorías, más un diccionario de datos.",
        "", "Incorporar los datos a Power BI sin depuración manual en Power Query."),
    "imputacion": Ayuda(
        "Imputación controlada",
        "Agrega valores estimados por interpolación lineal temporal en huecos internos cortos, solo en variables continuas y entre dos "
        "valores aptos. Nunca se aplica a la precipitación ni a variables sin variación máxima definida.\n\nLos valores estimados se "
        "identifican con imputado = 1. El archivo original no se modifica.",
        "", "Continuidad de las series en visualizaciones. No reemplaza a la medición."),
    "comparacion": Ayuda("Comparación entre sensores vecinos", "Finalidad: detectar sensores descalibrados o con deriva, por contraste con otros que miden la misma variable en condiciones comparables.\n\nProcedimiento:\n1. Cargar un archivo por estación o sensor, del mismo período.\n2. Marcar «Auditoría conjunta de todos los archivos» (sección Cargar, paso 3). Los archivos cargados por separado se auditan de forma independiente y no se comparan.\n3. Opcional: definir en el perfil de reglas la «Discrepancia máxima entre sensores» de la variable. Sin ese valor la comparación es informativa y no clasifica registros.\n4. Ejecutar la auditoría y consultar Resultados > Comparación entre sensores.\n\nCriterio:\n- Tres o más sensores: cada valor se contrasta con la mediana del conjunto en el mismo instante. El sensor que se aparta es el sospechoso.\n- Dos sensores: se informa la diferencia entre ambos, sin clasificar, porque no es posible determinar cuál es incorrecto.\n- Desvío: diferencia mediana respecto de la referencia. Deriva: variación de ese desvío entre el primer y el último cuarto del período.\n\nRequisitos: misma variable con el mismo nombre de columna y la misma unidad; mismo período y frecuencia; ubicaciones comparables. Cuando las fichas incluyen coordenadas se informa la distancia entre estaciones y se advierte si supera 50 km (parámetro distancia_max_vecinos_km de config_reglas.json). Cada archivo debe contener una sola tabla de datos."),
    "verificar": Ayuda(
        "Verificación de integridad",
        "«Verificar integridad» comprueba mediante SHA-256 que los archivos de la auditoría no fueron modificados desde su generación.\n\n"
        "«Verificar archivo», en Historial, determina si un archivo es idéntico a uno ya auditado."),
}


_globo = None


def cerrar_globo(*_):
    global _globo
    if _globo is not None:
        globo, _globo = _globo, None
        try:
            if globo.winfo_exists():
                globo.destroy()
        except tk.TclError:      # la ventana ya se cerró
            pass


def mostrar_globo(boton, clave):
    """Muestra la explicación junto al botón. Se cierra con otro clic o con Escape."""
    global _globo
    mismo = _globo is not None and getattr(_globo, "clave", None) == (str(boton), clave)
    cerrar_globo()
    if mismo:
        return
    a, ventana = AYUDAS[clave], boton.winfo_toplevel()
    escala = max(1.0, ventana.winfo_fpixels("1i") / 96)
    _globo = globo = tk.Toplevel(ventana, bg=estilo.ACENTO)
    globo.clave = (str(boton), clave)
    globo.overrideredirect(True)
    # En Windows una ventana sin bordes puede quedar detrás de la principal: se la fuerza adelante.
    globo.attributes("-topmost", True)
    cuerpo = tk.Frame(globo, bg=estilo.BLANCO, padx=16, pady=12)
    cuerpo.pack(padx=1, pady=1)
    for texto, negrita in ((a.titulo, True), (a.que, False), (f"Finalidad: {a.para_que}" if a.para_que else "", False)):
        if texto:
            tk.Label(cuerpo, text=texto, bg=estilo.BLANCO, fg=estilo.TEXTO, justify="left", wraplength=int(360 * escala),
                     font=(estilo.FUENTE, 10) + (("bold",) if negrita else ())).pack(anchor="w", pady=(0, 6))
    globo.update_idletasks()
    x = min(boton.winfo_rootx(), ventana.winfo_screenwidth() - globo.winfo_reqwidth() - 10)
    y = boton.winfo_rooty() + boton.winfo_height() + 4
    if y + globo.winfo_reqheight() > ventana.winfo_screenheight() - 50:    # no entra abajo: va arriba
        y = max(5, boton.winfo_rooty() - globo.winfo_reqheight() - 4)
    globo.geometry(f"+{max(5, x)}+{y}")
    globo.lift()
    globo.posicion = ventana.geometry()
    globo.bind("<Button-1>", cerrar_globo)
    if not getattr(ventana, "globo_atado", False):
        ventana.globo_atado = True
        ventana.bind("<Escape>", cerrar_globo, add="+")
        ventana.bind("<Button-1>", lambda e: cerrar_globo() if not getattr(e.widget, "es_ayuda", False) else None, add="+")
        ventana.bind("<Configure>", lambda e: _si_se_movio(e, ventana), add="+")


def _si_se_movio(evento, ventana):
    # Windows avisa también cuando la ventana solo pasa al frente: se cierra únicamente si se movió o cambió de tamaño.
    if evento.widget is ventana and _globo is not None and getattr(_globo, "posicion", None) != ventana.geometry():
        cerrar_globo()


def boton_ayuda(padre, clave, **pack):
    b = ttk.Button(padre, text="?", width=2, style="Ayuda.TButton")
    b.configure(command=lambda: mostrar_globo(b, clave))
    b.es_ayuda = True
    b.pack(**(pack or {"side": "left", "padx": (6, 0)}))
    return b


class Campo(ttk.Frame):
    """Título + control + botón extra + "?" + ejemplo."""

    def __init__(self, padre, clave, tipo="texto", nota="", extra=None, variable=None, opciones=None):
        super().__init__(padre)
        a = AYUDAS[clave]
        self.clave = clave
        cabeza = ttk.Frame(self)
        cabeza.pack(fill="x")
        ttk.Label(cabeza, text=a.titulo).pack(side="left")
        if nota:
            ttk.Label(cabeza, text=f"  {nota}", style="Chico.TLabel").pack(side="left")
        linea = ttk.Frame(self)
        linea.pack(fill="x", pady=(2, 0))
        # Los botones se ubican primero: así nunca quedan tapados.
        self.ayuda = boton_ayuda(linea, clave, side="right", padx=(6, 0))
        if extra:
            self.extra = ttk.Button(linea, text=extra[0], command=extra[1], style="Campo.TButton")
            self.extra.pack(side="right", padx=(6, 0))
        argumentos = {"textvariable": variable} if variable is not None else {}
        if tipo == "texto":
            self.control = ttk.Entry(linea, **argumentos)
        else:
            self.control = ttk.Combobox(linea, values=list(opciones if opciones is not None else a.opciones),
                                        state="readonly" if tipo == "lista" else "normal", **argumentos)
            self.control.bind("<MouseWheel>", lambda _: "break")    # evita cambios accidentales con la rueda
        self.control.pack(side="left", fill="x", expand=True)
        if a.ejemplo:
            ttk.Label(self, text=a.ejemplo, style="Chico.TLabel").pack(anchor="w")


def zona_desplazable(padre):
    """Marco con barra de desplazamiento. Devuelve (marco exterior, zona para poner cosas)."""
    marco = ttk.Frame(padre)
    lienzo = tk.Canvas(marco, bg=estilo.BLANCO, highlightthickness=0)
    barra = ttk.Scrollbar(marco, command=lienzo.yview)
    lienzo.pack(side="left", fill="both", expand=True)
    lienzo.configure(yscrollcommand=estilo.barra_automatica(barra, lienzo))
    zona = ttk.Frame(lienzo)
    dentro = lienzo.create_window(0, 0, window=zona, anchor="nw")

    def ajustar(_=None):
        lienzo.configure(scrollregion=lienzo.bbox("all"))

    def rueda(evento):
        if zona.winfo_height() > lienzo.winfo_height():
            lienzo.yview_scroll(-1 if evento.delta > 0 else 1, "units")

    zona.bind("<Configure>", ajustar)
    lienzo.bind("<Configure>", lambda e: lienzo.itemconfigure(dentro, width=e.width))
    for w in (lienzo, zona):
        w.bind("<MouseWheel>", rueda)
    return marco, zona
