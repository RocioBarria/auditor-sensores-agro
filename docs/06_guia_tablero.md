# 6. Tablero: datos crudos y depurados

Objetivo: construir un tablero que compare los datos crudos de los sensores con los datos depurados por el auditor, con la clasificación de cada medición. Se presentan dos alternativas:

- **Power BI Desktop:** tablero interactivo sin programación.
- **RStudio (R + Shiny):** tablero listo para usar en `herramientas/tablero_auditoria.R`.

Las dos parten del mismo insumo: el **Modelo para Power BI** exportado por el auditor.

---

## Paso 0. Exportar los datos desde el auditor

1. Auditar el archivo o los archivos. Para comparar estaciones, marcar **Auditoría conjunta de todos los archivos**.
2. Emitir los dictámenes necesarios: se reflejan en la exportación.
3. En **Resultados**, presionar **Exportar datos** y elegir **Modelo para Power BI**.
4. Elegir el formato:
   - **Excel (.xlsx):** un solo archivo con una hoja por tabla. Es la opción más simple, hasta 1.048.575 filas por tabla.
   - **CSV:** una carpeta con un archivo por tabla. Es la opción recomendada para series largas.
5. Opcional: marcar **imputación controlada** para disponer de `valor_imputado`.

Contenido del modelo:

| Tabla | Una fila por | Columnas principales |
|---|---|---|
| `hechos_mediciones` | Medición (variable de un registro) | `fecha`, `marca_temporal`, `id_sensor`, `variable`, `valor_numerico` (crudo), `valor_validado` (depurado), `valor_imputado`, `aptitud_final`, `categoria_hallazgo`, `dictamen` |
| `dim_sensores` | Sensor o estación | `id_sensor`, `nombre`, `localidad`, `provincia`, `latitud`, `longitud`, `altitud` |
| `dim_variables` | Variable | `variable`, `unidad`, límites físicos y agronómicos, `referencia_tecnica`, `continua` |
| `dim_categorias` | Categoría de hallazgo | `categoria_hallazgo`, `denominacion`, `aptitud`, `descripcion` |
| `auditoria` | Auditoría | archivo, perfil, responsable, origen, licencia, SHA-256 |

Columnas clave para la comparación:

- **`valor_numerico`:** valor crudo tal como lo registró la fuente. Los códigos de ausencia (por ejemplo, -999) no se interpretan como número.
- **`valor_validado`:** valor depurado; queda vacío si la medición no es apta.
- **`aptitud_final`:** `APTO`, `REVISAR`, `NO_APTO`, `SIN_DATOS` o `SIN_EVALUAR`, considerando los dictámenes.

---

## Parte A. Power BI Desktop

### A1. Importar las tablas

**Con el archivo Excel:**

1. **Inicio > Obtener datos > Libro de Excel** y seleccionar el archivo exportado.
2. En el navegador, marcar las hojas `hechos_mediciones`, `dim_sensores`, `dim_variables`, `dim_categorias` y `auditoria`.
3. Presionar **Transformar datos**.

**Con la carpeta CSV:**

1. **Inicio > Obtener datos > Texto o CSV** y seleccionar `hechos_mediciones.csv`.
2. En la vista previa, verificar **Origen del archivo: 65001: Unicode (UTF-8)** y **Delimitador: Coma**, y presionar **Transformar datos**.
3. Repetir con las demás tablas: **Nuevo origen > Texto o CSV** en el editor de Power Query.

### A2. Verificar los tipos de datos (Power Query)

En la tabla `hechos_mediciones`, seleccionar cada columna y asignar el tipo desde **Transformar > Tipo de datos**:

| Columna | Tipo |
|---|---|
| `fecha` | Fecha |
| `marca_temporal` | Fecha y hora |
| `valor_numerico`, `valor_validado`, `valor_imputado` | Número decimal |
| `imputado`, `fila_origen`, `id_auditoria` | Número entero |
| Resto | Texto |

En `dim_sensores`: `latitud`, `longitud` y `altitud` como **Número decimal**.

**Decimales.** Los archivos usan punto decimal. Si Power BI está configurado en español y los valores aparecen multiplicados (por ejemplo, 2628169 en lugar de 2,628169), se debe cambiar el tipo con configuración regional: clic derecho en la columna > **Cambiar tipo > Usar configuración regional** > Número decimal > **Inglés (Estados Unidos)**. La alternativa general es **Archivo > Opciones y configuración > Opciones > Configuración regional (archivo actual) > Inglés (Estados Unidos)**, antes de importar.

Al finalizar: **Inicio > Cerrar y aplicar**.

### A3. Crear la tabla calendario

En **Modelado > Nueva tabla**:

```DAX
Calendario = CALENDAR ( MIN ( hechos_mediciones[fecha] ), MAX ( hechos_mediciones[fecha] ) )
```

Columnas adicionales, desde **Herramientas de tabla > Nueva columna**:

```DAX
Año = YEAR ( Calendario[Date] )
Mes = FORMAT ( Calendario[Date], "MM" ) & " - " & FORMAT ( Calendario[Date], "MMM" )
```

Luego, **Herramientas de tabla > Marcar como tabla de fechas** y seleccionar la columna `Date`.

### A4. Relacionar las tablas

En la vista **Modelo**, arrastrar cada campo de la dimensión hacia la tabla de hechos. Todas las relaciones son de uno a varios, con dirección de filtro única:

| Desde (uno) | Hacia (varios) |
|---|---|
| `Calendario[Date]` | `hechos_mediciones[fecha]` |
| `dim_sensores[id_sensor]` | `hechos_mediciones[id_sensor]` |
| `dim_variables[variable]` | `hechos_mediciones[variable]` |
| `dim_categorias[categoria_hallazgo]` | `hechos_mediciones[categoria_hallazgo]` |
| `auditoria[id_auditoria]` | `hechos_mediciones[id_auditoria]` |

En `dim_sensores`, seleccionar `latitud` y asignar **Herramientas de columna > Categoría de datos > Latitud**; lo mismo con `longitud` y **Longitud**.

### A5. Crear las medidas

En **Modelado > Nueva medida**, crear cada una (se recomienda guardarlas en `hechos_mediciones`):

```DAX
Promedio crudo = AVERAGE ( hechos_mediciones[valor_numerico] )
Promedio depurado = AVERAGE ( hechos_mediciones[valor_validado] )
Promedio con imputación = AVERAGE ( hechos_mediciones[valor_imputado] )
Diferencia por depuración = [Promedio crudo] - [Promedio depurado]

Mediciones = COUNTROWS ( hechos_mediciones )
Mediciones crudas = COUNT ( hechos_mediciones[valor_numerico] )
Mediciones aptas = COUNT ( hechos_mediciones[valor_validado] )
% conservado = DIVIDE ( [Mediciones aptas], [Mediciones crudas] )

Sin datos = CALCULATE ( [Mediciones], hechos_mediciones[aptitud_final] = "SIN_DATOS" )
No aptas = CALCULATE ( [Mediciones], hechos_mediciones[aptitud_final] = "NO_APTO" )
En revisión = CALCULATE ( [Mediciones], hechos_mediciones[aptitud_final] = "REVISAR" )
Imputadas = CALCULATE ( [Mediciones], hechos_mediciones[imputado] = 1 )
```

Formato: `% conservado` como **Porcentaje**; los promedios con dos decimales.

**Importante:** los promedios solo tienen sentido para **una variable por vez**, porque cada variable tiene su propia unidad. En todas las páginas, el segmentador de variable debe ser de **selección única**.

### A6. Diseñar las páginas

Paleta, la misma de la aplicación: Apto `#000000`, Requiere revisión `#B9770E`, No apto `#A63A3A`, Sin datos `#A3A3A3`, No evaluado `#CFCFCF`. Fondo blanco.

**Segmentadores comunes** (copiarlos en cada página con **Ver > Sincronizar segmentaciones**):
- `dim_variables[variable]`, con **Selección única** activada.
- `dim_sensores[nombre]` o `id_sensor`.
- `Calendario[Date]`, como rango de fechas.

**Página 1: Resumen de calidad**
- Cuatro tarjetas: `Mediciones crudas`, `% conservado`, `Sin datos` y `No aptas` + `En revisión`.
- Gráfico de barras apiladas al 100 %: eje `dim_sensores[nombre]`, leyenda `aptitud_final`, valores `Mediciones`.

**Página 2: Crudo y depurado** (la comparación principal)
- Gráfico de líneas: eje `Calendario[Date]`; valores `Promedio crudo` y `Promedio depurado`. Asignar gris claro al crudo y negro al depurado, para que se vea qué quitó la auditoría.
- Opcional: **Varios pequeños** (small multiples) con `dim_sensores[nombre]`, para un panel por estación.
- Tabla: `dim_sensores[nombre]`, `Promedio crudo`, `Promedio depurado`, `Diferencia por depuración`, `% conservado`.

**Página 3: Calidad por variable**
- Matriz: filas `dim_variables[variable]`, columnas `aptitud_final`, valores `Mediciones`, con **formato condicional** de color de fondo.
- En esta página el segmentador de variable no aplica: desactivar su interacción con **Formato > Editar interacciones**.

**Página 4: Hallazgos**
- Gráfico de barras: eje `dim_categorias[denominacion]`, valores `Mediciones`, con un filtro de nivel visual que excluya `Conforme` y `No evaluado`.
- Tabla de detalle: `fecha`, `id_sensor`, `variable`, `valor_original`, `denominacion_hallazgo`, `dictamen`.

**Página 5: Estaciones**
- Visual **Mapa**: latitud y longitud de `dim_sensores`, tamaño `% conservado`, información sobre herramientas `nombre` y `localidad`. Este visual necesita conexión a internet para el fondo cartográfico. Sin conexión, se puede usar un **gráfico de dispersión** con longitud en X y latitud en Y.

### A7. Actualizar con una auditoría nueva

Cada exportación genera un archivo o carpeta nuevo. Para actualizar el tablero:

1. **Transformar datos > Configuración del origen de datos > Cambiar origen** y seleccionar la nueva exportación.
2. **Inicio > Actualizar**.

---

## Parte B. RStudio (R + Shiny)

El tablero ya está programado en `herramientas/tablero_auditoria.R`. Requiere el modelo exportado en formato **CSV** (carpeta).

### B1. Preparar R (una sola vez)

1. Abrir RStudio.
2. En la consola, instalar los paquetes. Se necesita conexión a internet:
   ```r
   install.packages(c("shiny", "ggplot2", "dplyr"))
   ```

### B2. Abrir y ejecutar el tablero

1. **File > Open File** y abrir `herramientas/tablero_auditoria.R`.
2. Indicar la carpeta del modelo exportado. Hay dos opciones:
   - Editar la línea `CARPETA_MODELO <- ...` con la ruta. Usar barras `/`, por ejemplo `"C:/Users/usuario/Desktop/auditoria_1_modelo"`.
   - Dejarla vacía: al iniciar, el tablero solicita la carpeta en una ventana.
3. Presionar **Run App** (arriba a la derecha del editor). El tablero se abre en el visor de RStudio o en el navegador.

### B3. Contenido del tablero

| Pestaña | Contenido |
|---|---|
| Resumen | Indicadores (registros, % conservado, sin datos, no aptos) y aptitud por sensor |
| Crudo y depurado | Serie cruda (gris) y depurada (negro) por estación; tabla con promedios, mínimos, máximos y porcentaje conservado |
| Calidad por variable | Proporción de cada nivel de calidad en todas las variables |
| Hallazgos | Hallazgos de la variable elegida y detalle de los registros |
| Estaciones | Ubicación de las estaciones según sus fichas, con el porcentaje conservado |

Controles: variable, sensores, período y opción de mostrar valores imputados en la serie depurada.

### B4. Confidencialidad

El tablero de R funciona en la propia computadora y no envía datos. Publicarlo en servicios como shinyapps.io implica subir los datos a la nube: se recomienda verificar antes la licencia de uso y la confidencialidad.

---

## Criterios de interpretación

- Una diferencia entre el promedio crudo y el depurado indica cuánto incidían los datos excluidos. Una diferencia grande requiere revisar los hallazgos antes de concluir.
- `SIN_DATOS` no es un error: la fuente no reportó valores. Conviene informarlo por separado de `NO_APTO`.
- `valor_imputado` sirve para visualizar la continuidad de una serie, no para calcular estadísticas oficiales.
- `Requiere revisión` sin dictamen queda fuera del valor depurado. Si el especialista lo confirma como evento real, pasa a apto en la siguiente exportación.

## Verificación realizada

- El tablero de R se probó con R 4.6.1 sobre el modelo conjunto de San Jorge y Reconquista: las nueve salidas se generan sin errores y la serie de presión muestra en gris los días con el barómetro en 600 hPa, excluidos de la serie depurada.
- En Power BI los nombres de tablas, columnas y valores son los mismos de los archivos exportados. Los menús pueden cambiar un poco según la versión de Power BI Desktop.

Criterios de diseño del tablero (storytelling, colores y orden de lectura): ver [07_informe_final.md](07_informe_final.md).
