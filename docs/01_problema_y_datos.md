# 1. Problema y datos

## Problema

En el agro se toman decisiones con datos de sensores y estaciones meteorológicas: cuándo sembrar, cuándo regar, si hubo helada, cuánto llovió en la campaña. Esos datos llegan con errores que no se ven a simple vista: sensores trabados, días sin registro, valores imposibles, mensajes duplicados o equipos que se descalibran.

Si se cargan directamente en un tablero, los errores se mezclan con los datos buenos y cambian los promedios y las conclusiones. Además, quien arma el tablero muchas veces no sabe qué se corrigió ni por qué.

## Pregunta del proyecto

¿Qué tan confiables son los datos climáticos públicos de estaciones del centro y norte de Santa Fe para analizar la campaña 2025/26, y cuánto cambia el diagnóstico si se usan sin depurar?

## Propuesta

Un auditor local que revisa los datos antes del análisis. No borra ni corrige nada: clasifica cada registro y cada medición, explica el motivo y deja una versión depurada lista para Power BI o R. Después, con los datos auditados, se hace el análisis exploratorio y el tablero.

Usuarios: biólogos, ingenieros agrónomos y analistas de datos del agro, sin necesidad de programar.

## Datos utilizados

Están en `datos/ejemplos/`. Se usan copias: los originales no se modifican y la app los abre en modo lectura.

| Archivo | Fuente | Período | Registros | Variables |
|---|---|---|---|---|
| `inta_A872863_san_jorge.xls` | INTA, estación San Jorge (EEA Rafaela) | 22/07/2013 a 22/11/2026 | 4136 días | 29 |
| `inta_A872865_reconquista.xls` | INTA, estación Reconquista (EEA Reconquista) | 19/12/2006 a 22/11/2026 | 3030 días | 29 |
| `nasa_power_santa_fe_diario.csv` | NASA POWER, punto -31,6 / -60,7 | 01/07/2024 a 30/06/2026 | 730 días | 7 |

Variables de las estaciones INTA: temperatura de abrigo (media, máxima, mínima), temperaturas de intemperie y de suelo, humedad de suelo, precipitación (pluviométrica, cronológica y máxima en 30 minutos), heliofanía efectiva y relativa, tensión de vapor, humedad relativa, punto de rocío, duración de follaje mojado, velocidad y dirección del viento a 2 y 10 m, viento máximo, presión, radiación global, horas y unidades de frío. Cada archivo trae además una hoja con la ficha de la estación (nombre, localidad, latitud, longitud).

Variables de NASA POWER: temperatura a 2 m (media, mínima y máxima), radiación de onda larga, humedad específica, humedad superficial del suelo y precipitación corregida. Son datos de modelos y satélite promediados sobre una región, no de un sensor en el campo, por eso se usan como referencia y no como verdad.

## Datos de prueba

Están en `datos/demo/` y sirven para comprobar que la auditoría detecta lo que tiene que detectar.

| Archivo | Contenido |
|---|---|
| `telemetria_simulador_manipulada.log` | Tres días de mensajes de tres nodos IoT, en el formato del simulador MQTT de la materia, con fallas y ataques conocidos |
| `clave_manipulaciones.txt` | Lista de lo que se alteró y la categoría esperada |
| `perfil_demostracion.json` | Perfil de reglas para importar en la app |
| `captura_simulador_websocket.log` | Captura real del simulador por WebSocket (29 lecturas sin errores) |

## Integridad de los archivos

La app calcula el SHA-256 de cada archivo antes y después de auditarlo. Si cambia, lo informa. Huellas de los archivos de ejemplo:

| Archivo | SHA-256 |
|---|---|
| `nasa_power_santa_fe_diario.csv` | `79d66a914e1f3927654c5482fe640c5de0b1d8eb8b034203ff99f999541967e4` |
| `inta_A872863_san_jorge.xls` | `96531f9f37f20a893612a5f71ba3a809003cbf7e92c4e9fd83fcccb54c804e41` |
| `inta_A872865_reconquista.xls` | `5962de8e2bb020981f7c632926de3e5812b0ab5ccc4abbc6141cec7d1c2b1b9e` |

## Licencias y citas

- NASA POWER: datos de uso libre. Cita: *These data were obtained from the NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program.*
- INTA: datos descargados del sistema de información de estaciones meteorológicas del INTA (SIGA). Antes de publicar el repositorio conviene revisar las condiciones de uso del sitio y citar la fuente.

## Etapas del proyecto

| Etapa | Dónde está |
|---|---|
| 1. Problema y datos | Este documento |
| 2. Preparación y limpieza | [02_preparacion_de_datos.md](02_preparacion_de_datos.md) y la app |
| Modelo de datos y SQL | [03_modelo_de_datos.md](03_modelo_de_datos.md), [04_consultas_sql.md](04_consultas_sql.md) |
| 3 y 4. Análisis exploratorio y decisiones | [05_analisis_exploratorio.md](05_analisis_exploratorio.md) y `analisis/analisis_exploratorio.ipynb` |
| 5. Tablero | [06_guia_tablero.md](06_guia_tablero.md) |
| 6. Presentación final | [07_informe_final.md](07_informe_final.md) |
