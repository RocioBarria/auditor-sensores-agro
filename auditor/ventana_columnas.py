"""Ventana "Revisar columnas": cómo se interpretó cada columna y cómo corregirlo."""

from tkinter import ttk

from . import campos, estilo
from .reglas import detectar_mapeo
from .seguridad import limpio

MAX_PREVIA = 20_000
AUTO, SIN_REGLAS, NO_TIENE = "Automático", "Sin reglas", "No disponible"


def describir(variable, regla):
    minimo, maximo = (regla.get(k) if regla.get(k) is not None else "-" for k in ("min", "max"))
    # El nombre de una columna se deja igual; el de una variable del catálogo se muestra legible.
    nombre = estilo.nombre_variable(variable) if variable == variable.lower() else variable
    unidad = regla.get("unidad") or "sin unidad"
    return f"{nombre}   [{minimo} a {maximo}; {unidad}]"


def abrir(app, archivo, tablas, config, perfil, al_guardar):
    v = estilo.ventana(app, f"Configuración de columnas: {archivo['ruta'].name}", 920, 680, app.escala)
    pie = ttk.Frame(v, padding=16)
    pie.pack(side="bottom", fill="x")
    ttk.Label(pie, style="Suave.TLabel", text="La configuración no modifica el archivo original.").pack(side="left")
    contenedor = estilo.Pestanas(v, chica=True)
    contenedor.pack(fill="both", expand=True, padx=16, pady=(12, 0))
    v.paneles = []
    for i, tabla in enumerate(tablas, 1):
        nombre = limpio(tabla.nombre, 40) if len(tablas) == 1 else f"{i}. {limpio(tabla.nombre, 24)}"
        panel = PanelTabla(contenedor.agregar(nombre), tabla, config, perfil, archivo["ajustes"].get(tabla.nombre))
        panel.pack(fill="both", expand=True)
        v.paneles.append(panel)

    def guardar():
        for panel in v.paneles:
            archivo["ajustes"][panel.tabla.nombre] = panel.elegido
        v.destroy()
        al_guardar()

    v.guardar = guardar
    estilo.boton(pie, "Guardar", guardar, principal=True, side="right")
    estilo.boton(pie, "Cancelar", v.destroy, side="right", padx=8)
    v.grab_set()
    return v


class PanelTabla(ttk.Frame):
    def __init__(self, padre, tabla, config, perfil, previo):
        super().__init__(padre)
        self.tabla, self.config_reglas = tabla, config
        self.muestra = tabla.datos.head(MAX_PREVIA)
        self.columnas = list(tabla.datos.columns)
        self.elegido = dict(previo or {"perfil": perfil})
        self.elegido["variables"] = dict(self.elegido.get("variables", {}))
        if self.elegido.get("perfil") not in config["perfiles"]:
            self.elegido["perfil"] = None

        nota = f"{len(tabla.datos)} registros."
        if len(tabla.datos) > MAX_PREVIA:
            nota += f" Vista previa de los primeros {MAX_PREVIA}; la detección final considera la totalidad."
        ttk.Label(self, text=nota, style="Suave.TLabel").pack(anchor="w")
        arriba = ttk.Frame(self)
        arriba.pack(fill="x", pady=8)
        self.listas = {}
        for columna, clave in enumerate(("fecha", "id_sensor", "perfil")):
            arriba.columnconfigure(columna, weight=1, uniform="campos")
            campo = campos.Campo(arriba, f"col_{clave}", "lista")
            campo.grid(row=0, column=columna, sticky="new", padx=(0 if columna == 0 else 10, 0 if columna == 2 else 10))
            campo.control.bind("<<ComboboxSelected>>", lambda _, c=clave: self._cambio(c))
            self.listas[clave] = campo.control
        self.nota_largo = ttk.Label(self, style="Suave.TLabel")
        self.nota_largo.pack(anchor="w")
        titulo = ttk.Frame(self)
        titulo.pack(fill="x", pady=(4, 2))
        ttk.Label(titulo, text="Asignación de variables", style="Seccion.TLabel").pack(side="left")
        campos.boton_ayuda(titulo, "col_variable")
        ttk.Label(titulo, text="La unidad indicada debe coincidir con la del archivo.", style="Suave.TLabel").pack(side="left", padx=12)
        marco, self.zona = campos.zona_desplazable(self)
        marco.pack(fill="both", expand=True)
        self.refrescar()

    def refrescar(self):
        mapeo = detectar_mapeo(self.muestra, self.config_reglas, self.elegido.get("perfil"), self.elegido)
        self.catalogo = dict(sorted(mapeo.catalogo.items(), key=lambda par: estilo.alfabetico(estilo.nombre_variable(par[0]))))
        self.listas["perfil"].configure(values=[AUTO] + list(self.config_reglas["perfiles"]))
        self.listas["perfil"].set(self.elegido.get("perfil") or f"{AUTO} ({mapeo.perfil})")
        detectada = " + ".join(mapeo.fecha.values()) or "no detectado"
        for clave, encontrado in (("fecha", detectada), ("id_sensor", mapeo.id_sensor or (f"según metadatos: {limpio(self.tabla.id_fijo, 30)}" if self.tabla.id_fijo else "no detectado"))):
            self.listas[clave].configure(values=[AUTO, NO_TIENE] + self.columnas)
            if clave in self.elegido:
                self.listas[clave].set(self.elegido[clave] or NO_TIENE)
            else:
                self.listas[clave].set(f"{AUTO} ({encontrado})")
        self.nota_largo.configure(text=f"Formato largo: variable en '{mapeo.tipo}', valor en '{mapeo.valor}'." if mapeo.valor else "")

        for hijo in self.zona.winfo_children():
            hijo.destroy()
        self.zona.columnconfigure(2, weight=1)
        usadas = set(mapeo.fecha.values()) | {mapeo.id_sensor, mapeo.tipo, mapeo.valor}
        opciones = [AUTO, SIN_REGLAS] + [describir(v, r) for v, r in self.catalogo.items()]
        for fila, columna in enumerate(c for c in self.columnas if c not in usadas):
            variable, regla = mapeo.variables.get(columna, (None, None))
            ejemplo = next((v for v in self.muestra[columna] if str(v).strip()), "")
            ttk.Label(self.zona, text=limpio(columna, 32), width=32).grid(row=fila, column=0, sticky="w", pady=2)
            ttk.Label(self.zona, text=f"{limpio(ejemplo, 14)}" if str(ejemplo).strip() else "sin datos", style="Suave.TLabel", width=20).grid(row=fila, column=1, sticky="w")
            lista = ttk.Combobox(self.zona, state="readonly", values=opciones)
            manual = self.elegido["variables"].get(columna)
            if manual in self.catalogo:
                lista.set(describir(manual, self.catalogo[manual]))
            elif manual == "":
                lista.set(SIN_REGLAS)
            else:
                lista.set(f"{AUTO}: " + (describir(variable, regla) if regla else "sin asignación"))
            lista.grid(row=fila, column=2, sticky="ew", pady=2)
            lista.bind("<<ComboboxSelected>>", lambda _, c=columna, l=lista: self.cambio_variable(c, l.current()))
            lista.bind("<MouseWheel>", lambda _: "break")    # evita cambios accidentales con la rueda

    def _cambio(self, clave):
        indice = self.listas[clave].current()
        if clave == "perfil":
            self.elegido["perfil"] = None if indice == 0 else list(self.config_reglas["perfiles"])[indice - 1]
        elif indice == 0:
            self.elegido.pop(clave, None)
        else:
            self.elegido[clave] = "" if indice == 1 else self.columnas[indice - 2]
        self.refrescar()

    def cambio_variable(self, columna, indice):
        if indice == 0:
            self.elegido["variables"].pop(columna, None)
        else:
            self.elegido["variables"][columna] = "" if indice == 1 else list(self.catalogo)[indice - 2]
        self.refrescar()
