"""Pruebas automáticas.  Ejecutar:  python -m unittest discover pruebas"""

import copy
import io
import json
import math
import random
import socket
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest import mock

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "pruebas" / "apoyo"))

from auditor import consultas, exportar, informe, integridad, perfiles, proceso, seguridad   # noqa: E402
from auditor.clasificador import auditar                                    # noqa: E402
from auditor.ingesta import ErrorIngesta, leer_tablas                       # noqa: E402
from auditor.proceso import auditar_archivo                                 # noqa: E402
from auditor.reglas import ErrorConfig, a_fecha, buscar_variable, cargar_config, detectar_mapeo   # noqa: E402
from auditor.rutas import RUTA_CONFIG   # noqa: E402
import generar_demo   # noqa: E402

CONFIG = cargar_config(RUTA_CONFIG)
AHORA = "2026-11-24"


def correr(texto, nombre="datos.csv", perfil=None, ajustes=None):
    contenido = texto if isinstance(texto, bytes) else texto.encode("utf-8")
    tabla = leer_tablas(contenido, nombre)[0]
    mapeo = detectar_mapeo(tabla.datos, CONFIG, perfil, ajustes)
    return tabla, mapeo, auditar(tabla, mapeo, CONFIG, AHORA)


def categorias(texto, **opciones):
    return correr(texto, **opciones)[2].filas["categoria"].tolist()


def serie(valores, columna="temperatura"):
    """CSV horario con los valores dados."""
    horas = pd.date_range("2026-01-01", periods=len(valores), freq="h")
    return f"fecha,{columna}\n" + "\n".join(f"{h},{v}" for h, v in zip(horas, valores))


class Formatos(unittest.TestCase):
    def test_punto_y_coma_decimal_con_coma_y_latin1(self):
        texto = "Fecha;Temperatura Máxima (°C);Humedad (%)\n01/02/2026;25,3;60\n15/02/2026;26,1;61\n16/02/2026;24,0;62\n"
        _, mapeo, r = correr(texto.encode("cp1252"))
        self.assertEqual(r.mediciones["valor_numerico"].tolist()[:3], [25.3, 26.1, 24.0])
        self.assertEqual(mapeo.variables["Temperatura Máxima (°C)"][0], "temperatura_aire")
        self.assertTrue(r.filas["timestamp"][0].startswith("2026-02-01"))

    def test_lineas_previas_al_encabezado(self):
        tabla, _, r = correr("Estación Pergamino\nDatos oficiales\n\nfecha,lluvia\n2026-01-01,3\n2026-01-02,0\n")
        self.assertEqual(len(r.filas), 2)
        self.assertEqual(len(tabla.metadatos), 2)
        self.assertEqual(r.filas["numero_fila"].tolist(), [5, 6])

    def test_filas_cortas_y_largas_se_conservan(self):
        tabla, _, r = correr("fecha,temp,hum\n2026-01-01,20,50\n2026-01-02,21\n2026-01-03,22,52,99\n2026-01-04,22,50\n")
        self.assertEqual(r.filas["categoria"].tolist(), ["OK", "ERROR_FORMATO", "ERROR_FORMATO", "OK"])
        self.assertIn("campos_extra", tabla.datos.columns)

    def test_comilla_sin_cerrar_no_pierde_filas(self):
        _, _, r = correr('fecha,temp\n2026-01-01,20\n2026-01-02,"21\n2026-01-03,22\n2026-01-04,23\n')
        self.assertEqual(len(r.filas), 4)

    def test_xlsx(self):
        memoria = io.BytesIO()
        pd.DataFrame({"fecha": pd.date_range("2026-01-01", periods=3), "ph": [7.0, 6.9, 20]}).to_excel(memoria, index=False)
        self.assertEqual(categorias(memoria.getvalue(), nombre="a.xlsx"), ["OK", "OK", "FUERA_DE_RANGO"])

    def test_xls_que_es_tabla_html_o_texto(self):
        html = "<html><script>alert(1)</script><table><tr><th>fecha</th><th>temp</th></tr><tr><td>2026-01-01</td><td>20</td></tr>" \
               "<tr><td>2026-01-02</td><td>99</td></tr><tr><td>2026-01-03</td><td>21</td></tr></table></html>"
        self.assertEqual(categorias(html, nombre="a.xls"), ["OK", "FUERA_DE_RANGO", "OK"])
        self.assertEqual(categorias("fecha\ttemp\n2026-01-01\t20\n2026-01-02\t99\n", nombre="a.xls"), ["OK", "FUERA_DE_RANGO"])

    def test_xls_danado_da_mensaje(self):
        for resto in (b"", b"\x00" * 5000, bytes(range(256)) * 40):
            with self.assertRaises(ErrorIngesta):
                leer_tablas(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + resto, "a.xls")

    def test_ficha_de_estacion_en_otra_hoja(self):
        memoria = io.BytesIO()
        with pd.ExcelWriter(memoria) as libro:
            pd.DataFrame({"fecha": pd.date_range("2026-01-01", periods=5).astype(str), "temp": range(20, 25)}).to_excel(libro, sheet_name="Datos", index=False)
            pd.DataFrame({"Id Interno": ["E-7"], "Localidad": ["Reconquista"]}).to_excel(libro, sheet_name="Estacion", index=False)
        self.assertEqual(len(leer_tablas(memoria.getvalue(), "a.xlsx")), 1)
        _, _, r = correr(memoria.getvalue(), nombre="a.xlsx")
        self.assertEqual(set(r.filas["id_sensor"]), {"E-7"})

    @unittest.skipUnless((RAIZ / "datos" / "ejemplos" / "inta_A872865_reconquista.xls").exists(), "requiere el dataset del INTA")
    def test_xls_real_del_inta(self):
        tabla, mapeo, r = correr((RAIZ / "datos" / "ejemplos" / "inta_A872865_reconquista.xls").read_bytes(), nombre="A872865.xls")
        self.assertEqual((len(r.filas), mapeo.fecha, set(r.filas["id_sensor"])), (3030, {"columna": "Fecha"}, {"A872865"}))
        raras = r.mediciones[r.mediciones["categoria"] == "VALOR_INUSUAL"]
        self.assertGreater((raras["variable"] == "Presion_Media").sum(), 100)

    def test_json_lista_historial_y_lineas(self):
        lecturas = [{"sensor_id": "A", "temp": 20 + i, "timestamp": f"2026-01-01T0{i}:00:00"} for i in range(3)]
        for texto in (json.dumps(lecturas), json.dumps({"status": "online", "mensajes": lecturas}),
                      "\n".join(json.dumps(x) for x in lecturas)):
            self.assertEqual(categorias(texto, nombre="a.json"), ["OK"] * 3)

    def test_json_por_columnas_y_nasa(self):
        columnas = {"hourly": {"time": ["2026-01-01T00:00", "2026-01-01T01:00"], "temperature_2m": [20, 99]}}
        self.assertEqual(categorias(json.dumps(columnas), nombre="a.json"), ["OK", "FUERA_DE_RANGO"])
        nasa = {"properties": {"parameter": {"T2M": {"20260101": 20.1, "20260102": -999}}}}
        self.assertEqual(categorias(json.dumps(nasa), nombre="a.json"), ["OK", "DATO_FALTANTE"])

    def test_log_mqtt_y_mensaje_cortado(self):
        texto = ('Conectado a localhost\n[LOCAL] Publicado: {"sensor_id": "S", "valor": 20.5, "timestamp": "2026-01-01T00:00:00"}\n'
                 '[REMOTO] Publicado: {"sensor_id": "S", "valor": 20.5, "timestamp": "2026-01-01T00:00:00"}\n'
                 '[LOCAL] Publicado: {"sensor_id": "S", "val\n')
        _, _, r = correr(texto, nombre="a.log", ajustes={"variables": {"valor": "temperatura_aire"}})
        self.assertEqual(r.filas["categoria"].tolist()[:2], ["OK", "DUPLICADO_O_REPLAY"])
        self.assertIn("truncado", r.filas["motivo"][2])

    def test_log_clave_valor_y_diccionario_python(self):
        self.assertEqual(categorias("2026-01-01 10:00:00 temp=20.1 hum=50\n2026-01-01 11:00:00 temp=90 hum=51\n", nombre="a.txt"),
                         ["OK", "FUERA_DE_RANGO"])
        self.assertEqual(categorias("Enviado: {'sensor_id': 'S-001', 'valor': 22.3}, Respuesta: 200\n", nombre="a.log",
                                    ajustes={"variables": {"valor": "temperatura_aire"}}), ["OK"])

    def test_columnas_por_espacios_y_nombre_con_espacios(self):
        _, mapeo, r = correr("FECHA HORA TEMP HUM NOMBRE\n01012026 0 20.1 50 ROSARIO AERO\n01012026 1 20.5 51 ROSARIO AERO\n"
                             "01012026 0 18.1 60 BUENOS AIRES OBSERVATORIO\n01012026 1 18.5 61 BUENOS AIRES OBSERVATORIO\n", nombre="a.txt")
        self.assertEqual(mapeo.id_sensor, "NOMBRE")
        self.assertEqual(r.filas["timestamp"][1], "2026-01-01T01:00:00")
        self.assertEqual(set(r.filas["categoria"]), {"OK"})

    def test_archivos_invalidos_dan_mensaje(self):
        for contenido, nombre in ((b"", "a.csv"), (b"hola", "a.pdf"), (b"no es excel", "a.xlsx"), (b"{roto", "a.json")):
            with self.assertRaises(ErrorIngesta):
                leer_tablas(contenido, nombre)


class Clasificacion(unittest.TestCase):
    def test_categorias_basicas(self):
        self.assertEqual(categorias(serie([20, "", "-999.0", "ERR", 99, 21])),
                         ["OK", "DATO_FALTANTE", "DATO_FALTANTE", "ERROR_FORMATO", "FUERA_DE_RANGO", "OK"])

    def test_salto_por_sensor(self):
        filas = "".join(f"2026-01-01 0{h}:00,A,{20 + h}\n2026-01-01 0{h}:00,B,{-5 + h}\n" for h in range(4))
        self.assertEqual(set(categorias("fecha,sensor_id,temp\n" + filas)), {"OK"})
        # se marca el pico, no la vuelta a la normalidad
        self.assertEqual(categorias(serie([20, 21, 48, 21])), ["OK", "OK", "SALTO_ANOMALO", "OK"])
        # un cambio de nivel que se mantiene se marca una sola vez
        self.assertEqual(categorias(serie([20, 21, 48, 47]))[2:], ["SALTO_ANOMALO", "OK"])

    def test_lluvia_no_tiene_salto(self):
        self.assertEqual(categorias(serie([0, 120, 0], "lluvia")), ["OK"] * 3)

    def test_salto_tras_un_hueco_no_se_marca(self):
        texto = serie([20, 21, 20, 21, 20]) + "\n2026-01-20 00:00:00,45"
        _, _, r = correr(texto)
        self.assertEqual(r.filas["categoria"].iloc[-1], "OK")
        self.assertEqual(len(r.huecos), 1)

    def test_duplicado_y_conflicto(self):
        texto = "fecha,temp\n2026-01-01,20\n2026-01-02,21\n2026-01-02,21.0\n2026-01-03,22\n2026-01-04,23\n2026-01-04,24\n2026-01-05,24\n2026-01-06,24\n"
        self.assertEqual(categorias(texto), ["OK", "OK", "DUPLICADO_O_REPLAY", "OK",
                                             "DUPLICADO_O_REPLAY", "DUPLICADO_O_REPLAY", "OK", "OK"])

    def test_replay_de_una_secuencia(self):
        bloque = [20.13, 20.57, 21.02, 21.48, 21.93, 22.31, 22.04, 21.77, 21.35, 20.92, 20.41, 20.08]
        self.assertEqual(categorias(serie([19.2, 19.5] + bloque + [21.1, 20.6, 20.4] + bloque))[-12:], ["DUPLICADO_O_REPLAY"] * 12)

    def test_valores_repetidos_no_son_replay(self):
        self.assertEqual(set(categorias(serie([0] * 60, "lluvia"))), {"OK"})

    def test_fechas_malas(self):
        texto = "fecha,temp\n" + "".join(f"2026-01-{d:02},{20 + d % 3}\n" for d in range(1, 21))
        texto += "2026-01-05,20\n2026-01-21,20\n2030-01-01,20\nnada,20\n,20\n2026-01-22,20\n"
        obtenido = categorias(texto)
        self.assertEqual([obtenido[i] for i in (22, 23, 24)], ["ERROR_TIMESTAMP"] * 3)
        self.assertEqual((obtenido[21], obtenido[25]), ("OK", "OK"))
        self.assertEqual(obtenido[20], "ERROR_TIMESTAMP")

    def test_archivo_descendente_no_es_error(self):
        texto = "fecha,temp\n" + "".join(f"2026-01-{d:02},{20 + d % 3}\n" for d in range(20, 0, -1))
        self.assertEqual(set(categorias(texto)), {"OK"})

    def test_formato_largo(self):
        filas = "".join(f"2026-01-01 0{h}:00,N1,temperatura,{20 + h}\n2026-01-01 0{h}:00,N1,humedad,{60 + h}\n" for h in range(4))
        self.assertEqual(set(categorias("fecha,nodo,variable,valor\n" + filas)), {"OK"})

    def test_sin_reglas_no_dice_ok(self):
        self.assertEqual(set(categorias(serie([1, 2, 3], "cosa_rara"))), {"NO_EVALUADO"})

    def test_mayoria_fuera_de_rango_no_se_oculta(self):
        _, _, r = correr(serie([75, 77, 80, 79], "temperatura"))
        self.assertEqual(set(r.filas["categoria"]), {"FUERA_DE_RANGO"})
        self.assertTrue(any("diferencia de unidad" in a for a in r.avisos))

    def test_id_por_registro_no_es_sensor(self):
        texto = "sensor_id,fecha,temp\n" + "".join(f"R{i},2026-01-{i:02},20\n" for i in range(1, 29))
        self.assertIsNone(correr(texto)[1].id_sensor)


class CriterioBiologico(unittest.TestCase):
    def perfil(self, **regla):
        config = copy.deepcopy(CONFIG)
        config["perfiles"]["P"] = {"catalogo": {"temperatura_aire": regla}}
        return config

    def con_perfil(self, texto, **regla):
        config = self.perfil(**regla)
        tabla = leer_tablas(texto.encode(), "a.csv")[0]
        return auditar(tabla, detectar_mapeo(tabla.datos, config, "P"), config, AHORA)

    def test_helada_es_inusual_pero_no_se_descarta(self):
        r = self.con_perfil(serie([8, 4, -2, 5]), min_esperado=0)
        self.assertEqual(r.filas["categoria"].tolist(), ["OK", "OK", "VALOR_INUSUAL", "OK"])
        self.assertEqual(r.filas["calidad"][2], "REVISAR")
        self.assertEqual(self.con_perfil(serie([8, -50]), min_esperado=0).filas["calidad"][1], "NO_APTO")

    def test_sensor_trabado(self):
        variable = [20 + i % 7 for i in range(30)]
        self.assertEqual(categorias(serie(variable + [21.5] * 30 + variable)).count("VALOR_CONGELADO"), 30)
        self.assertNotIn("VALOR_CONGELADO", categorias(serie([100] * 80, "humedad")))     # saturación: es normal
        self.assertNotIn("VALOR_CONGELADO", categorias(serie([0] * 80, "lluvia")))        # no llovió: es normal
        self.assertNotIn("VALOR_CONGELADO", categorias(serie([21.5] * 10)))               # poco tiempo

    def test_minima_media_maxima(self):
        texto = "fecha,T2M,T2M_MIN,T2M_MAX\n2026-01-01,20,12,28\n2026-01-02,20,30,28\n2026-01-03,21,12,27\n"
        _, _, r = correr(texto)
        self.assertEqual(r.filas["categoria"].tolist(), ["OK", "INCOHERENTE", "OK"])
        self.assertEqual(categorias("fecha,tmin,tmax\n2026-01-01,25,15\n"), ["INCOHERENTE"])

    def test_no_mezcla_profundidades(self):
        texto = "fecha,Temp_Suelo_5cm_Min,Temp_Suelo_50cm_Max\n2026-01-01,25,15\n"
        self.assertEqual(categorias(texto), ["OK"])

    def test_rocio_mayor_que_temperatura(self):
        texto = "fecha,temperatura,punto_rocio\n2026-01-01,20,12\n2026-01-02,20,25\n"
        self.assertEqual(categorias(texto), ["OK", "INCOHERENTE"])

    def sensores(self, deriva=0.0, cantidad=4, puntual=0.0, retraso=0):
        """Sensores vecinos con lecturas horarias; el último es el problemático."""
        filas, azar = [], random.Random(1)
        for k in range(200):
            for s in range(cantidad):
                hora = pd.Timestamp("2026-01-01") + pd.Timedelta(hours=k, seconds=s * retraso)
                valor = 20 + 5 * math.sin(k / 24 * 2 * math.pi) + azar.gauss(0, 0.2)
                if s == cantidad - 1:
                    valor += deriva * k / 199 + (puntual if k == 100 else 0)
                filas.append(f"{hora},S{s},{valor:.2f}")
        return "fecha,sensor_id,temp\n" + "\n".join(filas)

    def test_deriva_lenta_se_ve_con_vecinos(self):
        r = self.con_perfil(self.sensores(deriva=6), diferencia_vecinos=3)
        malos = r.filas[r.filas["categoria"] == "DISCREPANTE"]
        self.assertEqual(set(malos["id_sensor"]), {"S3"})
        self.assertGreater(len(malos), 60)
        self.assertEqual([v["id_sensor"] for v in r.vecinos if v["posible_deriva"]], ["S3"])
        self.assertTrue(any("POSIBLE DERIVA" in a for a in r.avisos))

    def test_vecinos_avisa_antes_de_superar_el_limite(self):
        r = self.con_perfil(self.sensores(deriva=2.8), diferencia_vecinos=4)
        self.assertNotIn("DISCREPANTE", set(r.filas["categoria"]))
        self.assertEqual([v["id_sensor"] for v in r.vecinos if v["posible_deriva"]], ["S3"])

    def test_vecinos_sanos_y_relojes_distintos(self):
        for texto in (self.sensores(), self.sensores(retraso=120)):
            r = self.con_perfil(texto, diferencia_vecinos=3)
            self.assertEqual(set(r.filas["categoria"]), {"OK"})
            self.assertFalse(any(v["posible_deriva"] for v in r.vecinos))
        r = self.con_perfil(self.sensores(puntual=8, retraso=120), diferencia_vecinos=3)
        self.assertEqual(r.filas["categoria"].tolist().count("DISCREPANTE"), 1)

    def test_vecinos_no_marca_sin_limite_ni_con_dos_sensores(self):
        r = self.con_perfil(self.sensores(deriva=6))
        self.assertNotIn("DISCREPANTE", set(r.filas["categoria"]))
        self.assertEqual(len(r.vecinos), 4)
        # Con dos sensores la comparación es informativa: se informa la diferencia, pero no se clasifica.
        dos = self.con_perfil(self.sensores(deriva=6, cantidad=2), diferencia_vecinos=3)
        self.assertNotIn("DISCREPANTE", set(dos.filas["categoria"]))
        self.assertEqual([v["posible_deriva"] for v in dos.vecinos], [0, 0])
        self.assertTrue(all(v["referencia"].startswith("diferencia con") for v in dos.vecinos))

    def test_faltante_parcial_no_invalida_la_fila(self):
        _, _, r = correr("fecha,temp,hum\n2026-01-01,20,50\n2026-01-02,,51\n2026-01-03,,\n")
        self.assertEqual(r.filas["categoria"].tolist(), ["OK", "DATO_INCOMPLETO", "DATO_FALTANTE"])
        self.assertEqual(r.filas["calidad"].tolist(), ["APTO", "APTO_PARCIAL", "SIN_DATOS"])
        self.assertEqual(r.mediciones[r.mediciones["fila"] == 1]["calidad"].tolist(), ["SIN_DATOS", "APTO"])

    def test_ningun_dato_queda_sin_clasificar(self):
        texto = "fecha,sensor_id,temp,hum\n2026-01-01,A,20,50\n2026-01-02,A,,\n2026-01-03,,21,51\n2026-01-04,A,99,-999\n"
        _, _, r = correr(texto)
        self.assertFalse(r.filas[["categoria", "calidad", "motivo"]].isna().any().any())
        self.assertFalse(r.mediciones[["categoria", "calidad", "motivo"]].isna().any().any())
        self.assertEqual(r.filas["calidad"].tolist(), ["APTO", "SIN_DATOS", "NO_APTO", "NO_APTO"])
        self.assertIn("identificador de sensor ausente", r.filas["motivo"][2])

    def test_fuera_de_lo_habitual_para_ese_mes(self):
        azar, dias = random.Random(2), pd.date_range("2022-01-01", periods=1461)
        valores = [round(20 + 8 * math.cos((d.timetuple().tm_yday - 15) / 365 * 2 * math.pi) + azar.gauss(0, 1), 2) for d in dias]
        texto = "fecha,temp\n" + "\n".join(f"{d.date()},{v}" for d, v in zip(dias, valores))
        self.assertEqual(set(categorias(texto)), {"OK"})
        i = list(dias).index(pd.Timestamp("2024-07-10"))
        valores[i] = 27    # normal en verano, rarísimo en julio
        r = correr("fecha,temp\n" + "\n".join(f"{d.date()},{v}" for d, v in zip(dias, valores)))[2]
        self.assertEqual(r.filas["categoria"][i], "VALOR_INUSUAL")
        self.assertEqual((r.filas["categoria"] != "OK").sum(), 1)

    def test_un_dato_sano_en_fila_duplicada_no_es_apto(self):
        _, _, r = correr("fecha,temp\n2026-01-01,20\n2026-01-01,20\n2026-01-02,21\n")
        self.assertEqual(r.mediciones["calidad"].tolist(), ["APTO", "NO_APTO", "APTO"])

    def test_completitud_y_calidad_por_variable(self):
        _, _, r = correr("fecha,temp\n" + "".join(f"2026-01-{d:02},{20 + d % 3}\n" for d in range(1, 11) if d != 5) + "2026-01-11,99\n")
        self.assertEqual((r.completitud[0]["esperadas"], r.completitud[0]["recibidas"]), (11, 10))
        v = r.calidad_variables.iloc[0]
        self.assertEqual((v["apto"], v["no_apto"], v["maximo"]), (9, 1, 22.0))


class Perfiles(unittest.TestCase):
    def test_guardar_cargar_y_eliminar(self):
        with tempfile.TemporaryDirectory() as c:
            perfiles.guardar({"nombre": "Maíz V6", "catalogo": {"ph": {"min": 4, "max": 9, "fuente": "Laboratorio"}}}, c)
            config = perfiles.configuracion_completa(carpeta=c)
            mapeo = detectar_mapeo(pd.DataFrame({"ph": ["7"]}, dtype=object), config, "Maíz V6")
            self.assertEqual(mapeo.variables["ph"][1]["max"], 9)
            self.assertEqual(config["variables_agro"]["ph"]["max"], 14)    # el catálogo no cambia
            perfiles.eliminar("Maíz V6", c)
            self.assertNotIn("Maíz V6", perfiles.configuracion_completa(carpeta=c)["perfiles"])
            self.assertEqual(len(list(Path(c).iterdir())), 1)              # se conserva renombrado

    def test_rechaza_perfiles_peligrosos_o_rotos(self):
        malos = [{"nombre": "../../x"}, {"nombre": ""}, [], {"nombre": "a", "codigo": "x"}, {"nombre": "a", "general": {}},
                 {"nombre": "a", "catalogo": {"ph": {"min": "1"}}}, {"nombre": "a", "catalogo": {"ph": {"min": 9, "max": 1}}},
                 {"nombre": "a", "catalogo": {"ph": {"eval": 1}}}, {"nombre": "a", "catalogo": {"ph": {"max": float("inf")}}},
                 {"nombre": "a", "timestamp": {"hora": "x"}}, {"nombre": "a", "catalogo": {"ph": {"buscar": "x"}}},
                 {"nombre": "a", "catalogo": {"ph": None}}, {"nombre": "a" * 99}]
        for malo in malos:
            with self.assertRaises(ErrorConfig, msg=malo):
                perfiles.validar_perfil(malo)

    def test_un_perfil_roto_no_frena_la_app(self):
        with tempfile.TemporaryDirectory() as c:
            (Path(c) / "roto.json").write_text("{", encoding="utf-8")
            self.assertEqual(len(perfiles.configuracion_completa(carpeta=c)["avisos_perfiles"]), 1)


class Seguridad(unittest.TestCase):
    def test_bomba_zip(self):
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/hoja.xml", b"0" * 20_000_000)
        with mock.patch("auditor.seguridad.MAX_EXCEL_MB", 10), self.assertRaises(ErrorIngesta):
            leer_tablas(memoria.getvalue(), "a.xlsx")

    def test_xml_malicioso_en_excel(self):
        memoria = io.BytesIO()
        pd.DataFrame({"a": ["x"]}).to_excel(memoria, index=False)
        origen, salida = zipfile.ZipFile(memoria), io.BytesIO()
        with zipfile.ZipFile(salida, "w") as z:
            for n in origen.namelist():
                d = origen.read(n)
                if n == "xl/worksheets/sheet1.xml":
                    d = b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]>' + d[d.index(b"<worksheet"):]
                z.writestr(n, d)
        with self.assertRaises(ErrorIngesta):
            leer_tablas(salida.getvalue(), "a.xlsx")

    def test_textos_y_estructuras_exageradas(self):
        for contenido in (b"[" * 100_000, b"a,b\n" + b"1" * 300_000 + b",2\n", b"{" + b"a:" * 50_000, b"x=" + b"1" * 2_000_000):
            for extension in ("csv", "json", "txt"):
                try:
                    leer_tablas(contenido, "a." + extension)
                except ErrorIngesta:
                    pass    # rechazarlo con un mensaje es correcto; cualquier otra excepción no

    def test_formulas_neutralizadas_solo_en_la_salida(self):
        with tempfile.TemporaryDirectory() as c:
            origen = Path(c) / "a.csv"
            origen.write_text("fecha,nota,temp\n2026-01-01,=cmd|'/c calc'!A1,-5\n2026-01-02,@SUM(1),20\n", encoding="utf-8")
            h = auditar_archivo(origen, resultados=Path(c) / "r")[0]
            salida = pd.read_csv(h.carpeta / "a_auditado.csv", dtype=str)
            self.assertTrue(all(v.startswith("'") for v in salida["nota"]))
            self.assertEqual(salida["temp"].tolist(), ["-5", "20"])        # un negativo no es una fórmula
            self.assertIn(b"=cmd", origen.read_bytes())

    def test_caracteres_de_control(self):
        _, _, r = correr("fecha,temp\n2026-01-01,\x1b[31mROJO\n2026-01-02,20\n2026-01-03,20\n")
        self.assertNotIn("\x1b", "".join(r.filas["motivo"]))

    def test_no_usa_la_red(self):
        with tempfile.TemporaryDirectory() as c, mock.patch.object(socket, "socket", side_effect=AssertionError("uso de red")):
            origen = Path(c) / "a.csv"
            origen.write_text(serie([20, 21]), encoding="utf-8")
            auditar_archivo(origen, resultados=Path(c) / "r")

    def test_carpeta_fuera_de_resultados(self):
        with tempfile.TemporaryDirectory() as c:
            (Path(c) / "res" / "buena").mkdir(parents=True)
            base = Path(c) / "res"
            self.assertIsNotNone(seguridad.subcarpeta_segura(base, "buena"))
            for mala in ("..", "../..", "", None, ".", "C:\\Windows", "/etc", "buena/.."):
                self.assertIsNone(seguridad.subcarpeta_segura(base, mala), mala)

    def test_base_alterada_se_detecta(self):
        with tempfile.TemporaryDirectory() as c:
            res = Path(c) / "r"
            origen = Path(c) / "a.csv"
            origen.write_text(serie([20, 99, 21]), encoding="utf-8")
            h = auditar_archivo(origen, resultados=res)[0]
            with mock.patch.multiple(consultas, RUTA_RESULTADOS=res, RUTA_DB=res / "auditoria_sensores.db"):
                self.assertEqual(consultas.verificar_resultados(h.id_ejecucion), [])
                with closing(sqlite3.connect(res / "auditoria_sensores.db")) as db, db:
                    db.execute("UPDATE lecturas_auditadas SET categoria = 'OK'")
                self.assertTrue(consultas.verificar_resultados(h.id_ejecucion))


class ExportacionYConjunto(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.carpeta = Path(self.temporal.name)
        self.res = self.carpeta / "res"
        for parche in (mock.patch.multiple(consultas, RUTA_RESULTADOS=self.res, RUTA_DB=self.res / "auditoria_sensores.db"),
                       mock.patch("auditor.exportar.RUTA_RESULTADOS", self.res)):
            parche.start()
            self.addCleanup(parche.stop)

    def auditar(self, texto, nombre="a.csv"):
        ruta = self.carpeta / nombre
        ruta.write_text(texto, encoding="utf-8")
        return auditar_archivo(ruta, resultados=self.res)[0]

    def test_completo_depurado_y_modelo(self):
        h = self.auditar("fecha,temp,lluvia\n" + "".join(f"2026-01-{d:02},{v},{l}\n" for d, v, l in (
            (1, 20, 0), (2, 21, 5), (3, "-999", 0), (4, 23, 0), (5, 99, 0), (6, 25, "-999"), (7, 26, 0))))
        n = h.id_ejecucion
        completo = pd.read_csv(exportar.exportar(n, "completo", self.carpeta / "c.csv"), dtype=str, keep_default_na=False)
        self.assertEqual(len(completo), 7)
        for columna in ("id_auditoria", "aptitud", "categoria_hallazgo", "motivo", "hash_origen", "aptitud_final"):
            self.assertIn(columna, completo.columns)
        self.assertEqual(completo["hash_origen"].iloc[0], consultas.ejecucion_de(n)["sha256_inicial"])
        depurado = pd.read_csv(exportar.exportar(n, "depurado", self.carpeta / "d.csv"))
        self.assertEqual(set(depurado["aptitud_final"]), {"APTO", "APTO_PARCIAL"})
        self.assertNotIn(99, depurado["temp"].tolist())
        self.assertEqual(str(depurado["temp"].dtype), "float64")               # sin "-999" ni textos

        imputado = pd.read_csv(exportar.exportar(n, "depurado", self.carpeta / "i.csv", imputar=True))
        self.assertIn(22.0, imputado["temp"].tolist())                      # 3 de enero: entre 21 y 23
        modelo = exportar.exportar(n, "modelo", self.carpeta / "m", imputar=True)
        hechos = pd.read_csv(modelo / "hechos_mediciones.csv")
        self.assertEqual(hechos.query("variable == 'lluvia'")["imputado"].sum(), 0)   # la lluvia nunca se imputa
        self.assertEqual(hechos.query("variable == 'temp' and imputado == 1")["valor_imputado"].tolist(), [22.0, 24.0])
        for nombre in ("dim_sensores.csv", "dim_variables.csv", "dim_categorias.csv", "auditoria.csv", "diccionario_datos.md"):
            self.assertTrue((modelo / nombre).exists(), nombre)
        hojas = pd.read_excel(exportar.exportar(n, "modelo", self.carpeta / "m.xlsx", "xlsx"), sheet_name=None)
        self.assertIn("dim_sensores", hojas)

    def test_depurado_conserva_variables_sin_reglas(self):
        h = self.auditar("fecha,temp,indice_propio\n2026-01-01,20,7\n2026-01-02,21,8\n2026-01-03,99,9\n")
        depurado = pd.read_csv(exportar.exportar(h.id_ejecucion, "depurado", self.carpeta / "d.csv"))
        self.assertEqual(depurado["indice_propio"].tolist(), [7, 8])

    def test_dictamen_cambia_la_aptitud_final(self):
        dias = pd.date_range("2024-01-01", periods=400)
        valores = [round(20 + math.sin(i / 9) + (i % 7) / 10, 2) for i in range(400)]
        valores[300] = 45
        h = self.auditar("fecha,temp\n" + "\n".join(f"{d.date()},{v}" for d, v in zip(dias, valores)))
        lectura = consultas.lecturas_de(h.id_ejecucion, "SALTO_ANOMALO")[0]
        consultas.decidir(lectura["id_lectura"], "EVENTO_REAL", "Ana", "helada confirmada")
        depurado = pd.read_csv(exportar.exportar(h.id_ejecucion, "depurado", self.carpeta / "d.csv"))
        self.assertIn(lectura["numero_fila"], depurado["fila_origen"].tolist())
        self.assertEqual(consultas.estado_dictamenes(h.id_ejecucion)[0], 1)

    def test_exportacion_rechaza_resultados_alterados(self):
        h = self.auditar("fecha,temp\n2026-01-01,20\n2026-01-02,21\n")
        archivo = next(h.carpeta.glob("*_auditado.csv"))
        archivo.write_text(archivo.read_text(encoding="utf-8-sig").replace("APTO", "NO_APTO"), encoding="utf-8")
        with self.assertRaises(exportar.ErrorExportacion):
            exportar.exportar(h.id_ejecucion, "completo", self.carpeta / "c.csv")

    def test_conjunto_compara_estaciones(self):
        rutas = []
        for n, desvio in enumerate((0, 0.1, 6)):
            filas = "".join(f"2026-01-01 {h:02}:00,{20 + 5 * math.sin(h / 4) + desvio * h / 23:.2f}\n" for h in range(24))
            ruta = self.carpeta / f"estacion_{n}.csv"
            ruta.write_text("fecha,temp\n" + filas, encoding="utf-8")
            rutas.append({"ruta": ruta, "fuente": "propia", "licencia": "Datos propios"})
        avances = []
        h = proceso.auditar_conjunto(rutas, resultados=self.res, progreso=lambda f, e: avances.append(f))[0]
        self.assertEqual(set(h.resultado.filas["id_sensor"]), {"estacion_0", "estacion_1", "estacion_2"})
        self.assertEqual(len(h.resultado.vecinos), 3)
        self.assertEqual(len(consultas.archivos_de_ejecucion(h.id_ejecucion)), 3)
        self.assertEqual(consultas.verificar_resultados(h.id_ejecucion), [])
        self.assertEqual(avances[-1], 1.0)
        self.assertEqual(avances, sorted(avances))

    def test_conjunto_no_penaliza_variables_nunca_medidas(self):
        rutas = []
        for n, columnas in enumerate(("fecha,temp,presion", "fecha,temp")):
            filas = "".join(f"2026-01-{d:02},{20 + d % 3}" + (f",{1000 + d}" if n == 0 else "") + "\n" for d in range(1, 11))
            ruta = self.carpeta / f"e{n}.csv"
            ruta.write_text(columnas + "\n" + filas, encoding="utf-8")
            rutas.append({"ruta": ruta})
        h = proceso.auditar_conjunto(rutas, resultados=self.res)[0]
        self.assertEqual(set(h.resultado.filas["calidad"]), {"APTO"})
        self.assertTrue(any("no tiene datos de presion" in a for a in h.resultado.avisos))

    def test_dos_estaciones_informativo_y_distancia(self):
        rutas = []
        for n, (lat, lon, desvio) in enumerate(((-31.95, -61.83, 0), (-29.26, -59.71, 2))):
            memoria = io.BytesIO()
            with pd.ExcelWriter(memoria) as libro:
                pd.DataFrame({"fecha": pd.date_range("2026-01-01", periods=40).astype(str),
                              "temp": [round(20 + math.sin(d / 5) + desvio, 2) for d in range(40)]}).to_excel(libro, sheet_name="Datos", index=False)
                pd.DataFrame({"Id Interno": [f"E{n}"], "Latitud": [str(lat)], "Longitud": [str(lon)]}).to_excel(libro, sheet_name="Estacion", index=False)
            ruta = self.carpeta / f"e{n}.xlsx"
            ruta.write_bytes(memoria.getvalue())
            rutas.append({"ruta": ruta})
        h = proceso.auditar_conjunto(rutas, resultados=self.res)[0]
        self.assertEqual(set(h.resultado.filas["categoria"]), {"OK"})                   # informativo: no clasifica
        self.assertEqual({v["referencia"] for v in h.resultado.vecinos}, {"diferencia con E0", "diferencia con E1"})
        self.assertEqual(sorted(v["desvio"] for v in h.resultado.vecinos), [-2.0, 2.0])
        distancia = h.resultado.distancias[0]
        self.assertTrue(355 < distancia["km"] < 365 and distancia["comparable"] == 0)    # San Jorge - Reconquista
        self.assertTrue(any("50 km" in a for a in h.resultado.avisos))
        self.assertEqual(len(consultas.distancias_de(h.id_ejecucion)), 1)

    def test_ficha_de_estacion_en_la_dimension(self):
        memoria = io.BytesIO()
        with pd.ExcelWriter(memoria) as libro:
            pd.DataFrame({"fecha": pd.date_range("2026-01-01", periods=5).astype(str), "temp": range(20, 25)}).to_excel(
                libro, sheet_name="Datos", index=False)
            pd.DataFrame({"Id Interno": ["E-7"], "Nombre": ["San Jorge"], "Latitud": ["-31.9"], "Longitud": ["-61.8"],
                          "Altitud": ["104"]}).to_excel(libro, sheet_name="Estacion", index=False)
        ruta = self.carpeta / "e.xlsx"
        ruta.write_bytes(memoria.getvalue())
        h = auditar_archivo(ruta, resultados=self.res)[0]
        sensores = pd.read_csv(exportar.exportar(h.id_ejecucion, "modelo", self.carpeta / "m") / "dim_sensores.csv")
        self.assertEqual(sensores.iloc[0][["id_sensor", "nombre", "latitud", "altitud"]].tolist(), ["E-7", "San Jorge", -31.9, 104.0])

    def test_informe_en_html_y_pdf(self):
        h = self.auditar("fecha,temp\n2026-01-01,20\n2026-01-02,99\n")
        texto = (h.carpeta / "reporte.md").read_text(encoding="utf-8")
        self.assertIn("<table>", informe.a_html(texto))
        informe.a_pdf(texto, self.carpeta / "i.pdf")
        self.assertTrue((self.carpeta / "i.pdf").read_bytes().startswith(b"%PDF"))


class DemostracionSimulador(unittest.TestCase):
    """Telemetría en el formato del simulador de la materia, con manipulaciones conocidas."""

    def test_detecta_las_manipulaciones(self):
        with tempfile.TemporaryDirectory() as c:
            demo = Path(c) / "demo"
            with mock.patch("generar_demo.DESTINO", demo), mock.patch("builtins.print"):
                generar_demo.main()
            config = copy.deepcopy(CONFIG)
            config["perfiles"]["demo"] = json.loads((demo / "perfil_demostracion.json").read_text(encoding="utf-8"))
            tabla = leer_tablas((demo / "telemetria_simulador_manipulada.log").read_bytes(), "t.log")[0]
            r = auditar(tabla, detectar_mapeo(tabla.datos, config, "demo"), config, AHORA)
        conteo = r.filas.groupby(["categoria", "id_sensor"]).size().to_dict()
        self.assertEqual(conteo[("VALOR_CONGELADO", "NODO-02")], 180)
        self.assertGreaterEqual(conteo[("DUPLICADO_O_REPLAY", "NODO-01")], 27)       # 3 copias y 24 de replay
        self.assertEqual(conteo[("FUERA_DE_RANGO", "NODO-01")], 1)
        self.assertEqual(sum(v for (c, _), v in conteo.items() if c == "ERROR_TIMESTAMP"), 3)
        self.assertEqual(sum(v for (c, _), v in conteo.items() if c == "ERROR_FORMATO"), 1)
        self.assertEqual({s for (c, s) in conteo if c == "DISCREPANTE"}, {"NODO-03"})
        self.assertEqual([v["id_sensor"] for v in r.vecinos if v["posible_deriva"]], ["NODO-03"])
        # La fecha futura manipulada no debe alterar la completitud del nodo.
        self.assertEqual({c["id_sensor"]: c["porcentaje"] > 95 for c in r.completitud}, {"NODO-01": True, "NODO-02": True, "NODO-03": True})


class Reglas(unittest.TestCase):
    def test_nombres_de_columnas(self):
        casos = {"Temperatura_Suelo_5cm_Media": "temperatura_suelo", "soilMoisture": "humedad_suelo", "temp1": "temperatura_aire",
                 "Precipitacion_Pluviometrica": "precipitacion", "WS10M": "viento_velocidad", "pH": "ph",
                 "Humedad relativa (%)": "humedad_relativa", "Temp (F)": None, "temporada": None}
        for columna, esperada in casos.items():
            self.assertEqual(buscar_variable(columna, CONFIG["variables_agro"])[0], esperada, columna)

    def test_fechas_dia_mes_y_mes_dia(self):
        self.assertEqual(a_fecha(pd.Series(["03/01/2026", "03/02/2026", "03/25/2026"]))[0][0], pd.Timestamp("2026-03-01"))
        self.assertEqual(a_fecha(pd.Series(["03/01/2026", "25/01/2026"]))[0][0], pd.Timestamp("2026-01-03"))

    def test_fecha_y_hora_separadas_y_partes(self):
        _, mapeo, r = correr("fecha,hora,temp\n01/02/2026,14:30,20\n01/02/2026,15:30,21\n15/02/2026,15:30,21\n")
        self.assertEqual(r.filas["timestamp"][0], "2026-02-01T14:30:00")
        _, _, r = correr("YEAR,MO,DY,HR,T2M\n2026,1,2,0,20\n2026,1,2,1,21\n")
        self.assertEqual(r.filas["timestamp"][1], "2026-01-02T01:00:00")

    def test_anio_absurdo_no_rompe(self):
        self.assertEqual(categorias("YEAR,DOY,T2M\n2025,1,20\n2624,2,20\n2025,3,20\n")[1], "ERROR_TIMESTAMP")

    def test_dia_366_en_anio_no_bisiesto(self):
        self.assertEqual(categorias("YEAR,DOY,T2M\n2025,364,20\n2025,365,20\n2025,366,20\n")[2], "ERROR_TIMESTAMP")


class Proceso(unittest.TestCase):
    def test_original_intacto_y_salidas_completas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            origen, salida = Path(carpeta) / "datos.csv", Path(carpeta) / "res"
            origen.write_text(serie([20, 99, "", 21]), encoding="utf-8")
            antes = integridad.sha256_de_archivo(origen)
            for _ in range(2):    # la segunda vez no debe pisar la primera
                hecha = auditar_archivo(origen, resultados=salida)[0]
            self.assertEqual(antes, integridad.sha256_de_archivo(origen))
            self.assertTrue(hecha.integridad_ok)
            self.assertEqual(len([p for p in salida.iterdir() if p.is_dir()]), 2)

            auditado = pd.read_csv(hecha.carpeta / "datos_auditado.csv", dtype=str, keep_default_na=False)
            self.assertEqual(auditado["temperatura"].tolist(), ["20", "99", "", "21"])
            self.assertTrue((hecha.carpeta / "reporte.md").exists())
            with closing(sqlite3.connect(salida / "auditoria_sensores.db")) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM lecturas_auditadas").fetchone()[0], 8)
                self.assertEqual(db.execute("SELECT SUM(cantidad) FROM resumen_anomalias").fetchone()[0], 8)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_aviso_de_formulas(self):
        tabla, _, _ = correr("fecha,nota,temp\n2026-01-01,=cmd()|x,20\n2026-01-02,bien,-5\n")
        self.assertTrue(any("SEGURIDAD: 1 " in a for a in tabla.avisos))


if __name__ == "__main__":
    unittest.main()
