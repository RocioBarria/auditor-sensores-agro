"""Prueba la ventana de punta a punta, sin mostrarla."""

import ast
import gc
import re
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from auditor import campos, consultas, interfaz, perfiles, vista_reglas      # noqa: E402


class Ventana(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.carpeta = Path(self.temporal.name)
        res = self.carpeta / "res"
        # Resultados y perfiles de la prueba van a una carpeta temporal.
        cambios = {"auditor.proceso.RUTA_RESULTADOS": res, "auditor.interfaz.RUTA_RESULTADOS": res,
                   "auditor.vista_resultados.RUTA_RESULTADOS": res, "auditor.consultas.RUTA_RESULTADOS": res,
                   "auditor.consultas.RUTA_DB": res / "auditoria_sensores.db", "auditor.exportar.RUTA_RESULTADOS": res, "auditor.perfiles.RUTA_PERFILES": self.carpeta / "perfiles"}
        for objetivo, nuevo in cambios.items():
            mock.patch(objetivo, nuevo).start()
        for modulo in ("interfaz", "vista_resultados", "vista_reglas"):
            aviso = mock.patch(f"auditor.{modulo}.messagebox").start()
            aviso.askyesno.return_value = True
        self.avisos = aviso
        self.addCleanup(mock.patch.stopall)
        try:
            self.app = interfaz.Aplicacion()
        except tk.TclError:
            self.skipTest("No hay pantalla disponible")
        self.app.withdraw()
        self.addCleanup(self.cerrar)

    def cerrar(self):
        self.app.cerrar()
        self.app = None
        gc.collect()    # libera la ventana en este hilo

    def esperar(self):
        limite = time.time() + 60
        while time.time() < limite:
            self.app.update()
            if not self.app.ocupada and self.app.cola.empty():
                return
            time.sleep(0.02)
        self.fail("La tarea no terminó")

    def archivo(self, nombre, texto):
        ruta = self.carpeta / nombre
        ruta.write_text(texto, encoding="utf-8")
        return ruta

    def ventana(self):
        return next(v for v in self.app.winfo_children() if isinstance(v, tk.Toplevel))

    def auditar(self, *rutas):
        self.app.agregar(rutas)
        self.app.auditar()
        self.esperar()
        return [self.app.lista.set(i, "estado") for i in self.app.lista.get_children()]

    def test_auditar_decidir_y_verificar(self):
        bueno = self.archivo("a.csv", "fecha,temp\n2026-01-01,20\n2026-01-02,99\n2026-01-03,21\n")
        malo = self.archivo("b.csv", "")
        estados = self.auditar(bueno, malo, bueno)    # repetido: entra una sola vez
        self.assertEqual(estados[0], "Auditado: 1 registro observado")
        self.assertIn("vacío", estados[1])
        r = self.app.resultados
        self.assertEqual((len(r.filas.get_children()), self.app.pestanas.actual), (1, "Resultados"))
        r.filtrar("OK")
        self.assertEqual(len(r.filas.get_children()), 2)
        r.filtrar(None)
        r.filas.selection_set(r.filas.get_children()[0])
        r.revisar_fila()
        v = self.ventana()
        v.decision.set("EVENTO_REAL")
        v.guardar()    # sin analista ni motivo: no se guarda
        self.assertIn("responsable", v.aviso.get())
        self.app.analista.set("Ana")
        v.comentario.insert(0, "calibración")
        v.guardar()
        self.assertEqual(r.filas.set(r.filas.get_children()[0], "decision"), "Evento real")
        numero = r.ejecucion["id_ejecucion"]
        self.assertIn("EVENTO_REAL", consultas.exportar_decisiones(numero).read_text(encoding="utf-8-sig"))
        self.assertEqual(consultas.verificar_resultados(numero), [])
        (r.carpeta() / "reporte.md").write_text("cambiado", encoding="utf-8")
        self.assertEqual(consultas.verificar_resultados(numero), ["Archivo modificado: reporte.md"])
        r.ver_reporte()

    def test_corregir_columnas(self):
        self.app.agregar([self.archivo("c.csv", "fecha,x1\n2026-01-01,7\n2026-01-02,30\n2026-01-03,7\n")])
        item = self.app.lista.get_children()[0]
        self.app.lista.selection_set(item)
        self.app.revisar()
        self.esperar()
        panel = self.app.ventana.paneles[0]
        panel.cambio_variable("x1", list(panel.catalogo).index("ph") + 2)
        self.app.ventana.guardar()
        self.app.auditar()
        self.esperar()
        self.assertEqual(self.app.lista.set(item, "estado"), "Auditado: 1 registro observado")

    def test_perfil_propio_desde_la_ventana(self):
        reglas = self.app.reglas
        reglas.nuevo()
        v = self.ventana()
        v.entradas["nombre"].insert(0, "Soja - Santa Fe")
        v.guardar()
        self.assertEqual(reglas.lista.get(), "Soja - Santa Fe")
        item = next(i for i, (_, n, _) in reglas.filas.items() if n == "temperatura_aire")
        reglas.tabla.selection_set(item)
        reglas.editar()
        v = self.ventana()
        v.entradas["min_esperado"].insert(0, "-100")    # fuera del rango físico: se rechaza
        v.guardar()
        self.assertIn("rango físico", v.error.get())
        v.entradas["min_esperado"].delete(0, "end")
        v.entradas["min_esperado"].insert(0, "2,5")
        v.guardar()
        self.app.perfil.set("Soja - Santa Fe")
        estados = self.auditar(self.archivo("h.csv", "fecha,temp\n2026-01-01,12\n2026-01-02,-1\n2026-01-03,11\n"))
        self.assertEqual(estados[0], "Auditado: 1 registro observado")
        self.assertEqual(self.app.resultados.calidades, {"APTO": 2, "REVISAR": 1})
        reglas.eliminar()
        self.assertEqual(self.app.perfil.get(), interfaz.AUTOMATICO)

    def test_nueva_variable(self):
        perfiles.guardar({"nombre": "P"})
        self.app.reglas.recargar("P")
        self.app.reglas.nueva_variable()
        v = self.ventana()
        for clave, valor in (("nombre_variable", "temperatura canopia"), ("max", "45"), ("buscar", "canopia")):
            v.entradas[clave].insert(0, valor)
        v.guardar()
        self.app.perfil.set("P")
        self.assertEqual(self.auditar(self.archivo("k.csv", "fecha,canopia\n2026-01-01,30\n2026-01-02,60\n"))[0],
                         "Auditado: 1 registro observado")
        self.assertEqual(len(vista_reglas.CAMPOS), 11)

    def test_cada_archivo_tiene_su_origen_y_permiso(self):
        a, b = (self.archivo(n, "fecha,temp\n2026-01-01,20\n2026-01-02,21\n") for n in ("a.csv", "b.csv"))
        self.app.agregar([a, b])
        uno, dos = self.app.lista.get_children()
        self.app.lista.selection_set(uno)
        self.app.update()
        self.app.fuente_dato.set("INTA")
        self.app.licencia.set("No determinada")
        self.app.lista.selection_set(dos)
        self.app.update()
        self.assertEqual(self.app.fuente_dato.get(), "")
        self.app.fuente_dato.set("NASA POWER")
        self.app.lista.selection_set(uno, dos)    # distintos: vacío, y escribir uno no borra el otro
        self.app.update()
        self.assertEqual(self.app.fuente_dato.get(), "")
        self.app.licencia.set("CC BY")
        self.app.auditar()
        self.esperar()
        guardado = {e["archivo"]: (e["fuente_declarada"], e["licencia_declarada"]) for e in consultas.historial()}
        self.assertEqual(guardado, {"a.csv": ("INTA", "CC BY"), "b.csv": ("NASA POWER", "CC BY")})
        self.app.reglas.recargar()
        self.assertEqual(self.app.c_fuente.control["values"][0], "NASA POWER")    # sugiere lo último usado

    def test_todos_los_campos_tienen_ayuda(self):
        def recorrer(w):
            yield w
            for hijo in w.winfo_children():
                yield from recorrer(hijo)

        perfiles.guardar({"nombre": "P"})
        self.app.reglas.recargar("P")
        self.app.reglas.nueva_variable()
        v = self.ventana()
        for clave in v.entradas:
            self.assertTrue(campos.AYUDAS[clave].que, clave)
        encontrados = [w for w in recorrer(self.app) if isinstance(w, campos.Campo)]
        self.assertGreaterEqual(len(encontrados), 16)
        for campo in encontrados:
            campo.ayuda.invoke()      # abre
            self.assertIsNotNone(campos._globo)
            campo.ayuda.invoke()      # y cierra
            self.assertIsNone(campos._globo)
        v.destroy()

    def test_la_ayuda_no_se_cierra_si_la_ventana_solo_pasa_al_frente(self):
        self.app.c_fuente.ayuda.invoke()
        self.assertTrue(campos._globo.attributes("-topmost"))      # en Windows, si no, queda detrás de la ventana
        self.app.event_generate("<Configure>")      # Windows lo envía al hacer clic, sin mover la ventana
        self.app.update()
        self.assertIsNotNone(campos._globo)
        campos._globo.posicion = "100x100+0+0"           # como si la ventana se hubiera movido
        self.app.event_generate("<Configure>")
        self.app.update()
        self.assertIsNone(campos._globo)

    def test_elegir_columna_para_las_palabras(self):
        self.app.agregar([self.archivo("z.csv", "fecha,Temp_Canopia_Norte\n2026-01-01,20\n")])
        perfiles.guardar({"nombre": "P"})
        self.app.reglas.recargar("P")
        self.app.reglas.nueva_variable()
        v = self.ventana()
        self.app.reglas.elegir_columna(v.entradas["buscar"], v)
        self.esperar()
        e = self.app.reglas.ventana_elegir
        e.lista.selection_set(e.lista.get_children()[1])
        e.usar()
        self.assertEqual(v.entradas["buscar"].get(), "temp canopia norte")

    def test_avisos_de_pantalla_vacia(self):
        self.assertIn("requiere", self.app.nota_auditar.get())
        self.app.agregar([self.archivo("a.csv", "fecha,temp\n2026-01-01,20\n")])
        self.assertIn("1 archivo", self.app.nota_auditar.get())

    def test_exportar_desde_resultados_y_progreso(self):
        ruta = self.archivo("a.csv", "fecha,temp\n2026-01-01,20\n2026-01-02,99\n2026-01-03,21\n")
        avances = []
        original = self.app._mostrar_avance
        self.app._mostrar_avance = lambda f, t: (avances.append(f), original(f, t))
        self.auditar(ruta)
        self.assertEqual(avances[-1], 1.0)
        r = self.app.resultados
        self.assertIn("sin registros", r.estado_dictamen.get())
        destino = self.carpeta / "salida.csv"
        with mock.patch("auditor.vista_resultados.filedialog.asksaveasfilename", return_value=str(destino)):
            v = r.exportar_datos()
            v.tipo.set("depurado")
            v.ejecutar()
            self.esperar()
        self.assertEqual(len(pd.read_csv(destino)), 2)
        with mock.patch("auditor.vista_resultados.filedialog.asksaveasfilename", return_value=str(self.carpeta / "i.pdf")):
            self.assertTrue(r.guardar_informe((r.carpeta() / "reporte.md").read_text(encoding="utf-8"), "pdf"))

    def test_auditoria_conjunta_desde_la_ventana(self):
        rutas = [self.archivo(f"e{n}.csv", "fecha,temp\n" + "".join(f"2026-01-01 {h:02}:00,{20 + h / 3 + n:.2f}\n" for h in range(24)))
                 for n in range(3)]
        self.app.agregar(rutas)
        self.app.update()
        self.app.conjunta.set(True)
        self.app._actualizar_botones()
        self.assertIn("conjunta de 3", self.app.nota_auditar.get())
        self.app.auditar()
        self.esperar()
        r = self.app.resultados
        self.assertEqual(len(r.vecinos.get_children()), 3)
        self.assertEqual(len(r.superpuestas), 3)
        self.assertIn("coordenadas", r.aviso_vecinos.get())
        self.assertEqual(len(consultas.historial()), 1)

    def test_carpeta_alterada_en_la_base(self):
        self.auditar(self.archivo("a.csv", "fecha,temp\n2026-01-01,20\n"))
        self.app.resultados.ejecucion["carpeta"] = "..\\.."
        self.assertIsNone(self.app.resultados.carpeta())


class Tono(unittest.TestCase):
    """Los textos de la aplicación son técnicos e impersonales: sin voseo, segunda persona ni preguntas coloquiales."""

    COLOQUIAL = re.compile(
        r"\b(vos|tus?|te|podés|querés|sabés|tenés|hacé\w*|elegí|agregá|presioná|seleccioná|revisá|completá|contá|poné|escribí|usá|creá|copiá|cerrá|"
        r"verificá|mirá|dejá|abrí|dividí|todavía|hay que|de a poco|a mano|roto|cortado|trabado|raro|pasó|llegó|app)\b", re.IGNORECASE)

    def test_sin_expresiones_coloquiales(self):
        for ruta in sorted((Path(__file__).resolve().parent.parent / "auditor").glob("*.py")):
            arbol = ast.parse(ruta.read_text(encoding="utf-8"))
            documentacion = {id(n.body[0].value) for n in ast.walk(arbol)
                             if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
            for n in ast.walk(arbol):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in documentacion and " " in n.value:
                    self.assertIsNone(self.COLOQUIAL.search(n.value), f"{ruta.name}:{n.lineno}: {n.value!r}")
                    self.assertNotIn("¿", n.value.replace("¿Continuar?", "").replace("¿Abrir la carpeta de destino?", ""), f"{ruta.name}:{n.lineno}")


if __name__ == "__main__":
    unittest.main()
