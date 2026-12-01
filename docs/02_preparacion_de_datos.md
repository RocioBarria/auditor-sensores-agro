# 2. Preparación y limpieza de datos

La limpieza la hace el auditor. La idea principal es **clasificar, no borrar**: cada registro queda en el resultado con una categoría, un nivel de calidad y el motivo. Quien analiza decide qué usar.

## Pasos

1. **Lectura protegida.** El archivo se abre en modo lectura y se calcula su SHA-256. Se rechazan archivos de más de 200 MB, Excel de más de 250 MB descomprimidos y tablas de más de 2.000.000 de filas o 500 columnas.
2. **Detección del formato.** Se reconoce por el contenido: CSV con cualquier separador, Excel (`.xls` y `.xlsx`), JSON, logs de texto. Se detectan codificación, coma decimal, líneas previas al encabezado y la ficha de la estación.
3. **Mapeo de columnas.** Se identifica la fecha, el sensor y cada variable por el nombre de la columna (en español o inglés). La app muestra lo que entendió y se puede corregir.
4. **Conversión.** Los textos se pasan a número y fecha. Los códigos de ausencia (`-999`, `S/D`, `NA`, celdas vacías) se toman como dato faltante.
5. **Controles.** Cada medición pasa por los controles de la tabla siguiente.
6. **Clasificación.** Si una medición tiene varios problemas, queda la categoría más grave y el motivo los nombra todos.
7. **Salidas.** Base SQLite, CSV etiquetado, reporte y manifiesto SHA-256. El original no se toca.

## Controles

| Control | Qué revisa | Ejemplo |
|---|---|---|
| Marca temporal | Fecha ausente, ilegible, futura o fuera de orden | `2026-13-45`, `2031-01-01` |
| Duplicados y replay | Registros repetidos, valores distintos para el mismo momento, bloques de lecturas retransmitidos con fecha nueva | Mensaje MQTT recibido dos veces |
| Formato | Texto donde va un número, mensaje cortado, falta el sensor | `"temp": "2x.4"` |
| Dato faltante | No hay valor | celda vacía o `-999` |
| Rango físico | Valor imposible | humedad 140 % |
| Coherencia | Variables que se contradicen | mínima mayor que máxima, rocío mayor que temperatura, lluvia de 30 min mayor que la del día, viento medio mayor que el máximo |
| Señal congelada | El mismo valor repetido más horas de lo aceptable (al menos 6 lecturas) | 30 h a 18,4 °C |
| Comparación con vecinos | Diferencia con la mediana de otros sensores en el mismo momento (3 o más sensores) | un nodo 5 °C más alto que los otros |
| Variación anómala | Cambio entre dos lecturas seguidas mayor al permitido | +25 °C en 10 minutos |
| Valor atípico | Fuera del rango agronómico del perfil o muy lejos de lo habitual de ese sensor en ese mes (mediana y MAD, 8 desvíos) | presión de 600 hPa en Reconquista |
| Registro incompleto | Faltan algunas variables pero las demás están bien | día sin radiación |

La lluvia no tiene control de variación ni de señal congelada: pasar de 0 a 90 mm es una tormenta y muchos días seguidos en 0 es normal.

## Categorías y niveles de calidad

La categoría dice qué le pasa al dato. La calidad dice si se puede usar.

| Código | Nombre en la app | Calidad |
|---|---|---|
| `OK` | Conforme | `APTO` |
| `NO_EVALUADO` | No evaluado | `SIN_EVALUAR` |
| `DATO_INCOMPLETO` | Registro incompleto | `APTO_PARCIAL` |
| `VALOR_INUSUAL` | Valor atípico | `REVISAR` |
| `SALTO_ANOMALO` | Variación anómala | `REVISAR` |
| `DISCREPANTE` | Discrepancia entre sensores | `REVISAR` |
| `VALOR_CONGELADO` | Señal congelada | `REVISAR` |
| `INCOHERENTE` | Incoherencia | `REVISAR` |
| `FUERA_DE_RANGO` | Fuera de rango físico | `NO_APTO` |
| `DATO_FALTANTE` | Dato faltante | `SIN_DATOS` |
| `ERROR_FORMATO` | Error de formato | `NO_APTO` |
| `DUPLICADO_O_REPLAY` | Duplicado o replay | `NO_APTO` |
| `ERROR_TIMESTAMP` | Error de marca temporal | `NO_APTO` |

`SIN_DATOS` se separa de `NO_APTO` porque no es lo mismo que la estación no haya medido que haber medido mal.

## Dictamen del especialista

Un valor marcado para revisar puede ser un evento real (una helada fuerte) o una falla. El especialista emite un dictamen sobre el registro con su nombre y el fundamento:

- **Evento real:** el dato pasa a `APTO`.
- **Problema confirmado:** pasa a `NO_APTO`.
- **Pendiente:** queda como estaba.

Los dictámenes se guardan en la tabla `decisiones_analista` y nunca se pisan los anteriores.

## Reglas y perfiles

Los umbrales están en `config_reglas.json` (catálogo base) y en perfiles propios que se crean desde la pestaña **Reglas**. Por cada variable se puede definir:

- Límites físicos (fuera de ellos el dato es imposible).
- Límites agronómicos (fuera de ellos es raro para el cultivo o la zona).
- Variación máxima entre lecturas.
- Persistencia máxima en horas.
- Diferencia máxima con sensores vecinos.
- Referencia técnica (de dónde sale el umbral).

Los umbrales del catálogo base son provisorios y están marcados así en la columna `referencia_tecnica`. Para un trabajo formal hay que reemplazarlos por valores con fuente (SMN, INTA, bibliografía).

## Datos depurados e imputación

Al exportar, la app genera:

- **Dataset completo:** todas las filas originales con la calidad, la categoría, el motivo y el dictamen.
- **Dataset depurado:** solo los registros `APTO` y `APTO_PARCIAL`, con los números normalizados.
- **Modelo estrella:** tablas de hechos y dimensiones para Power BI (ver [03_modelo_de_datos.md](03_modelo_de_datos.md)).

La imputación es opcional y no reemplaza al dato medido: se guarda en otra columna (`valor_imputado`). Se aplica interpolación lineal en el tiempo, solo en variables continuas, en huecos de hasta 3 lecturas seguidas entre dos valores aptos. La lluvia nunca se imputa.

## Resultados de la preparación

| Archivo | Apto | Apto parcial | Revisar | No apto | Sin datos |
|---|---|---|---|---|---|
| NASA POWER | 729 (99,9 %) | 0 | 1 | 0 | 0 |
| INTA San Jorge | 2731 (66,0 %) | 547 (13,2 %) | 39 (0,9 %) | 0 | 819 (19,8 %) |
| INTA Reconquista | 293 (9,7 %) | 2383 (78,7 %) | 168 (5,5 %) | 0 | 186 (6,1 %) |
| Telemetría de prueba | 2307 (88,0 %) | 0 | 280 (10,7 %) | 34 (1,3 %) | 0 |

En la telemetría de prueba se detectaron las 9 manipulaciones. En 30 copias de NASA POWER con errores sembrados se detectaron 987 de 987 errores.

## Límites conocidos

- Una manipulación sutil pasa como conforme. En una prueba se sumaron 1,5 °C a 60 días seguidos y no se marcó ninguno.
- Algunas fallas solo se ven comparando con otra fuente. El pluviómetro de Reconquista marcó 0 mm en octubre, noviembre y diciembre de 2025 y la auditoría no lo detecta, porque 0 mm es un valor válido.
- La deriva lenta solo se detecta con 3 o más sensores comparables y un límite definido.
- El hash prueba que el archivo no cambió durante la auditoría, no que fuera auténtico antes.
- La unidad de una columna se supone por su nombre.
