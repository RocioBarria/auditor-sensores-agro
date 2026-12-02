# Auditor de sensores IoT para el agro

Aplicación de escritorio para revisar datos de sensores y estaciones meteorológicas **antes** de analizarlos. Clasifica cada registro y cada medición, explica el motivo y genera una versión depurada lista para Power BI o R.

- No modifica ni borra los archivos originales.
- No elimina registros: los clasifica.
- Funciona sin internet y sin instalar nada (versión portable).
- Las reglas se adaptan al cultivo, la zona o el equipo sin programar.

Proyecto final de la Diplomatura en Análisis de Datos para el Agro.

**Autor/a:** Barria Rocio Anabela

---

## Contenido

1. [Instalación](#instalación)
2. [Uso paso a paso](#uso-paso-a-paso)
3. [Archivos que acepta](#archivos-que-acepta)
4. [Categorías y niveles de calidad](#categorías-y-niveles-de-calidad)
5. [Reglas y perfiles](#reglas-y-perfiles)
6. [Comparación entre sensores vecinos](#comparación-entre-sensores-vecinos)
7. [Exportar para Power BI o R](#exportar-para-power-bi-o-r)
8. [Resultados que genera](#resultados-que-genera)
9. [Datos de ejemplo](#datos-de-ejemplo)
10. [Estructura del repositorio](#estructura-del-repositorio)
11. [Documentación del proyecto](#documentación-del-proyecto)
12. [Pruebas](#pruebas)
13. [Análisis exploratorio](#análisis-exploratorio)
14. [Límites](#límites)
15. [Fuentes de datos y licencias](#fuentes-de-datos-y-licencias)

---

## Instalación

### Opción 1: versión portable (Windows, sin instalar nada)

1. Descargar el `.zip` desde la sección **Releases** del repositorio.
2. Descomprimirlo en cualquier carpeta, incluso un pendrive.
3. Abrir `AuditorSensores.exe`.

No hace falta Python ni internet. Las reglas y los resultados se guardan en esa misma carpeta, que tiene que permitir escritura. El `.exe` no se puede separar de la carpeta `_internal`.

Como el programa no tiene firma digital, Windows puede mostrar una advertencia la primera vez ("Más información" > "Ejecutar de todas formas"). Para comprobar que el `.zip` no se alteró, se compara su SHA-256 con el publicado junto a la descarga:

```
certutil -hashfile AuditorSensores.zip SHA256
```

Para generar el portable desde el código (necesita internet la primera vez):

```
uv run --group empaquetar herramientas/crear_portable.py
```

El resultado queda en `portable/` (no se incluye en el repositorio). Solo genera la versión del sistema operativo donde se ejecuta.

### Opción 2: desde el código

Requisito: Python 3.11 o superior. Hace falta internet una sola vez para instalar las dependencias.

Con [uv](https://docs.astral.sh/uv/):

```
uv sync
uv run app.py
```

Sin uv:

```
python -m venv .venv
.venv\Scripts\activate            (Windows)
source .venv/bin/activate         (Linux / macOS)
pip install pandas openpyxl xlrd defusedxml fpdf2
python app.py
```

---

## Uso paso a paso

La aplicación tiene cinco pestañas: **Cargar**, **Resultados**, **Reglas**, **Historial** y **Ayuda**. Cada campo tiene un botón **?** que explica qué completar.

### 1. Cargar los archivos

En **Cargar > 1. Archivos de datos**, presionar **Agregar archivos** (o **Agregar carpeta**). También se pueden arrastrar archivos sobre el ícono del programa.

Con doble clic sobre un archivo se abre la revisión de columnas: muestra cuál tomó como fecha, cuál como sensor y qué variable reconoció en cada columna, con su unidad. Si algo está mal, se corrige ahí. Conviene revisar las unidades en este paso.

### 2. Declarar la procedencia

En **2. Procedencia**, indicar el origen (por ejemplo, "INTA - SIGA") y la licencia de uso de cada archivo. Quedan registrados en la auditoría.

### 3. Elegir los parámetros

En **3. Parámetros de auditoría**:

- **Perfil de reglas:** "General" reconoce las variables por el nombre de la columna. "NASA POWER" está preparado para esa fuente. Los perfiles propios se crean en la pestaña Reglas.
- **Responsable de la auditoría:** nombre de quien audita.
- **Auditoría conjunta de todos los archivos:** marcarla para comparar estaciones entre sí (ver [Comparación entre sensores vecinos](#comparación-entre-sensores-vecinos)).

Presionar **Auditar**. La barra muestra el avance.

### 4. Revisar los resultados

La pestaña **Resultados** muestra el resumen de calidad y cuatro solapas:

- **Hallazgos:** cada registro con observaciones, su categoría y el motivo.
- **Calidad por variable:** porcentaje de datos aptos, a revisar, no aptos y sin datos por variable.
- **Comparación entre sensores:** desvío y deriva entre estaciones (solo en auditorías conjuntas).
- **Serie temporal:** gráfico de una variable en el tiempo, con los datos observados resaltados.

Botones: **Ver informe** (se puede guardar en PDF, HTML o Markdown), **Abrir carpeta**, **Verificar integridad** (comprueba que los resultados no se modificaron) y **Exportar datos**.

### 5. Emitir dictámenes

Con doble clic sobre un hallazgo se abre el detalle del registro. Ahí el especialista indica si es un **evento real** (pasa a apto), un **problema confirmado** (pasa a no apto) o queda **pendiente**, con su nombre y el fundamento. Los dictámenes anteriores se conservan.

### 6. Exportar

**Exportar datos** genera el dataset completo, el depurado o el modelo para Power BI. Ver [Exportar para Power BI o R](#exportar-para-power-bi-o-r).

### 7. Consultar auditorías anteriores

En **Historial** están todas las auditorías. Con doble clic se vuelven a abrir los resultados. **Verificar archivo** comprueba si un archivo original cambió desde que se auditó.

---

## Archivos que acepta

`.csv`, `.txt`, `.xls`, `.xlsx`, `.json` y `.log`.

- El tipo se reconoce por el contenido, no por la extensión.
- Detecta separador, codificación, coma decimal, formato de fecha y líneas previas al encabezado.
- Acepta datos "anchos" (una columna por variable) y "largos" (una columna con el nombre de la variable y otra con el valor).
- Una hoja de Excel de una o dos filas con datos de la estación se toma como ficha: identifica al sensor y aporta nombre, localidad y coordenadas.
- La fecha puede venir en una columna o separada (año + día del año, como en NASA POWER).
- No ejecuta macros. No lee PDF ni imágenes.

Límites por seguridad: 200 MB por archivo, 250 MB para un Excel descomprimido, 2.000.000 de filas y 500 columnas.

Variables que reconoce sin configurar nada (en español o inglés): temperatura del aire y del suelo, punto de rocío, humedad relativa, humedad de suelo, humedad específica, precipitación, viento (velocidad y dirección), presión, radiación, heliofanía, follaje mojado, horas de frío, evapotranspiración, tensión de vapor, pH, conductividad, índices de vegetación, CO2, nutrientes, batería y señal de radio. Una columna que no reconoce queda como "No evaluado" y se le puede asignar una regla.

---

## Categorías y niveles de calidad

La **categoría** dice qué le pasa al dato. El **nivel de calidad** dice si se puede usar.

| Categoría | Qué significa | Calidad |
|---|---|---|
| Conforme (`OK`) | Pasó todos los controles que se pudieron aplicar | Apto |
| Registro incompleto (`DATO_INCOMPLETO`) | Faltan algunas variables; las presentes están bien | Apto parcial |
| Valor atípico (`VALOR_INUSUAL`) | Posible pero raro: fuera del rango agronómico o lejos de lo habitual del sensor en ese mes | Revisar |
| Variación anómala (`SALTO_ANOMALO`) | Cambió demasiado respecto de la lectura anterior | Revisar |
| Discrepancia entre sensores (`DISCREPANTE`) | Se aparta de los sensores vecinos en el mismo momento | Revisar |
| Señal congelada (`VALOR_CONGELADO`) | Repite el mismo valor demasiadas horas | Revisar |
| Incoherencia (`INCOHERENTE`) | Dos variables se contradicen (mínima mayor que máxima, rocío mayor que temperatura) | Revisar |
| Fuera de rango físico (`FUERA_DE_RANGO`) | Valor imposible | No apto |
| Error de formato (`ERROR_FORMATO`) | Texto donde va un número, mensaje cortado, sin sensor | No apto |
| Duplicado o replay (`DUPLICADO_O_REPLAY`) | Registro repetido o bloque de lecturas reenviado | No apto |
| Error de marca temporal (`ERROR_TIMESTAMP`) | Fecha ausente, ilegible, futura o fuera de orden | No apto |
| Dato faltante (`DATO_FALTANTE`) | La fuente no reportó valor (incluye códigos como `-999`) | Sin datos |
| No evaluado (`NO_EVALUADO`) | No hay reglas para esa columna | Sin evaluar |

Si un registro tiene varios problemas, se muestra el más grave y el motivo los nombra todos. En la ventana y el informe se ven los nombres; en los CSV y la base, los códigos.

"Sin datos" y "No apto" son distintos: el primero indica que no hubo medición; el segundo, que hubo una medición errónea.

---

## Reglas y perfiles

En la pestaña **Reglas** se crean perfiles propios sin modificar los de referencia. Por cada variable se puede definir:

| Campo | Para qué sirve |
|---|---|
| Límites físicos | Valores posibles. Fuera de ellos, el dato es no apto |
| Límites agronómicos | Valores esperables para el cultivo, la zona o la época. Fuera de ellos, se marca para revisar |
| Variación máxima entre lecturas | Mayor cambio aceptado entre dos lecturas seguidas |
| Persistencia máxima (horas) | Tiempo máximo con el mismo valor antes de considerar el sensor trabado |
| Discrepancia máxima entre sensores | Cuánto puede apartarse de los vecinos |
| Referencia técnica | De dónde sale el umbral; aparece en el informe |
| Términos de identificación y exclusión | Cómo se reconoce la columna |

También se pueden crear variables nuevas e importar o exportar perfiles para compartirlos. Cada perfil es un archivo `.json` en la carpeta `perfiles/`.

**Los umbrales del catálogo base son provisorios.** Para un trabajo formal hay que reemplazarlos por valores con fuente (SMN, INTA, bibliografía).

---

## Comparación entre sensores vecinos

Los archivos cargados por separado se auditan cada uno por su cuenta. Para compararlos:

1. Cargar un archivo por estación, del mismo período.
2. Marcar **Auditoría conjunta de todos los archivos**. Cada archivo pasa a ser un sensor.
3. Opcional: definir en el perfil la **discrepancia máxima entre sensores** de la variable. Sin ese valor la comparación es solo informativa.
4. Auditar y abrir **Resultados > Comparación entre sensores**.

| Sensores | Con qué se compara cada uno | ¿Marca registros? |
|---|---|---|
| Tres o más | Con la mediana del conjunto en el mismo momento | Sí, como "Discrepancia entre sensores", si hay límite definido |
| Dos | Con el otro | No: no se puede saber cuál de los dos está mal |

Si las fichas traen coordenadas, se calcula la distancia entre estaciones y se avisa cuando supera 50 km: a esa distancia las diferencias suelen ser de clima y no de falla. Por ejemplo, San Jorge y Reconquista están a 361 km.

Para comparar, las variables tienen que tener el mismo nombre de columna y la misma unidad.

---

## Exportar para Power BI o R

En **Resultados > Exportar datos**:

| Opción | Contenido |
|---|---|
| Dataset completo etiquetado | Todas las filas originales más `aptitud`, `categoria_hallazgo`, `motivo`, `dictamen` y `aptitud_final` |
| Dataset depurado | Solo los registros aptos y aptos parciales, con números normalizados |
| Modelo para Power BI | Modelo estrella: `hechos_mediciones`, `dim_sensores`, `dim_variables`, `dim_categorias`, `auditoria` y un diccionario de datos con medidas DAX |

Formatos: CSV (UTF-8) o Excel (.xlsx).

En el modelo, cada medición tiene el dato crudo (`valor_numerico`) y el depurado (`valor_validado`) en la misma fila, para comparar los dos en el tablero.

**Imputación (opcional):** agrega `valor_imputado`, con interpolación lineal en huecos de hasta 3 lecturas, solo en variables continuas. La lluvia nunca se imputa. El dato medido no se reemplaza.

Guía para armar el tablero en Power BI o usar el de R incluido (`herramientas/tablero_auditoria.R`): [docs/06_guia_tablero.md](docs/06_guia_tablero.md).

---

## Resultados que genera

Todo se guarda en `resultados_auditoria/`:

| Archivo | Contenido |
|---|---|
| `auditoria_sensores.db` | Base SQLite con todas las auditorías |
| `<auditoría>/*_auditado.csv` | Filas y columnas originales más las columnas `audit_` |
| `<auditoría>/*_mediciones.csv` | Una fila por medición, con su calidad |
| `<auditoría>/reporte.md` | Informe con la calidad por variable, completitud y hallazgos |
| `<auditoría>/reglas_usadas.json` | Las reglas exactas, para repetir la auditoría |
| `<auditoría>/manifiesto_sha256.txt` | Huella de cada archivo de resultados |

La única diferencia con el original en los CSV de salida: a las celdas que Excel podría ejecutar como fórmula se les antepone un apóstrofo.

Consultas SQL de ejemplo sobre la base: [sql/consultas.sql](sql/consultas.sql).

---

## Datos de ejemplo

| Carpeta | Contenido |
|---|---|
| `datos/ejemplos/` | Estaciones INTA de San Jorge y Reconquista (`.xls`) y serie diaria de NASA POWER para Santa Fe (`.csv`) |
| `datos/demo/` | Telemetría de tres nodos IoT con fallas y ataques conocidos, la lista de lo que se alteró y un perfil para importar |

Para probar la detección de fallas IoT: importar `datos/demo/perfil_demostracion.json` en Reglas, cargar `datos/demo/telemetria_simulador_manipulada.log` con ese perfil y comparar el resultado con `datos/demo/clave_manipulaciones.txt`.

Herramientas de prueba:

| Comando | Qué hace |
|---|---|
| `uv run pruebas/apoyo/generar_demo.py` | Vuelve a generar la telemetría de `datos/demo/` |
| `uv run pruebas/apoyo/sembrar_errores.py archivo.csv` | Crea una copia con errores conocidos en `datos/pruebas/` y mide cuántos detecta |
| `uv run pruebas/apoyo/capturar_simulador.py 60 ruta/al/simulador` | Graba 60 segundos del simulador IoT de la materia (WebSocket local). El simulador no se incluye en este repositorio |

---

## Estructura del repositorio

```
auditor/                    Código de la aplicación
  ingesta.py                Lectura de formatos
  reglas.py                 Reglas, columnas, números y fechas
  controles.py              Controles de calidad
  clasificador.py           Categorías y niveles de calidad
  proceso.py                Auditoría de un archivo o un conjunto
  salidas.py                Base SQLite, CSV, informe y manifiesto
  exportar.py               Dataset completo, depurado y modelo estrella
  interfaz.py, vista_*.py   Ventana
analisis/
  analisis_exploratorio.ipynb   Análisis exploratorio, correlación y regresión
datos/
  ejemplos/                 Datos reales (INTA y NASA POWER)
  demo/                     Telemetría de prueba
docs/                       Documentación del proyecto
herramientas/
  crear_portable.py         Genera la versión portable
  tablero_auditoria.R       Tablero en R + Shiny
pruebas/                    Pruebas automáticas y herramientas de prueba
sql/
  consultas.sql             Consultas sobre la base de auditoría
app.py                      Inicio de la aplicación
config_reglas.json          Catálogo base de reglas
pyproject.toml              Dependencias
```

---

## Documentación del proyecto

| Documento | Contenido |
|---|---|
| [01 Problema y datos](docs/01_problema_y_datos.md) | Problema, pregunta, fuentes, integridad y licencias |
| [02 Preparación de datos](docs/02_preparacion_de_datos.md) | Cómo limpia y clasifica el auditor |
| [03 Modelo de datos](docs/03_modelo_de_datos.md) | Modelo entidad-relación, relacional y estrella |
| [04 Consultas SQL](docs/04_consultas_sql.md) | 15 consultas con sus resultados |
| [05 Análisis exploratorio](docs/05_analisis_exploratorio.md) | Estadística descriptiva, campaña 2025/26, correlación y regresión |
| [06 Tablero](docs/06_guia_tablero.md) | Paso a paso en Power BI y en R |
| [07 Informe final](docs/07_informe_final.md) | Hallazgos, decisiones y guion de la presentación |
| [08 Arquitectura y seguridad](docs/08_arquitectura_y_seguridad.md) | Diseño del código, seguridad y pruebas |

Diagramas editables (draw.io): `docs/diagramas/`.

---

## Pruebas

```
uv run -m unittest discover pruebas
```

## Análisis exploratorio

El cuaderno `analisis/analisis_exploratorio.ipynb` ya incluye sus resultados: se puede leer sin ejecutarlo. Para volver a ejecutarlo:

```
uv sync --group analisis
```

1. Abrir el cuaderno en VS Code (con las extensiones Python y Jupyter) o en Jupyter.
2. Elegir como kernel el Python de `.venv`.
3. Ejecutar todas las celdas.

O, sin abrirlo:

```
uv run --group analisis jupyter nbconvert --to notebook --execute --inplace analisis/analisis_exploratorio.ipynb
```

Audita los datos de `datos/ejemplos/` con el mismo código de la aplicación y guarda lo que genera en `analisis/salida/`, que se borra y se vuelve a crear en cada ejecución.

---

## Límites

- Los umbrales del catálogo son provisorios.
- La auditoría señala indicios; la decisión final es del especialista.
- Una alteración pequeña dentro de los rangos puede pasar como conforme.
- Algunas fallas solo se ven al comparar con otra fuente (por ejemplo, un pluviómetro que marca 0 mm durante meses).
- La deriva lenta solo se detecta con 3 o más sensores cercanos y un límite definido.
- El hash prueba que el archivo no cambió durante la auditoría, no que fuera auténtico antes.
- La unidad de una columna se supone por su nombre.
- Sin columna de fecha no se controlan duplicados, orden ni huecos.
- El archivo se carga completo en memoria: 200.000 filas con 3 variables tardan unos 35 segundos.

---

## Fuentes de datos y licencias

- **NASA POWER:** datos de uso libre. *These data were obtained from the NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program.*
- **INTA:** datos de estaciones meteorológicas descargados del Sistema de Información y Gestión Agrometeorológica (SIGA) del INTA. Revisar las condiciones de uso del sitio antes de redistribuirlos.
