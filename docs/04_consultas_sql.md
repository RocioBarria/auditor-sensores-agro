# 4. Consultas SQL

Las consultas están en [`sql/consultas.sql`](../sql/consultas.sql). Se ejecutan sobre `resultados_auditoria/auditoria_sensores.db` con DB Browser for SQLite, DBeaver o la consola `sqlite3`.

Los resultados de abajo salen de una base con cinco auditorías:

1. NASA POWER
2. INTA San Jorge
3. INTA Reconquista
4. Auditoría conjunta de las dos estaciones INTA
5. Telemetría de prueba del simulador

Además se registraron dos dictámenes. Si se arma la base de nuevo, los números de auditoría y las fechas pueden cambiar.

## Qué se practica en cada consulta

| N.º | Pregunta | Elementos de SQL |
|---|---|---|
| 1 | Auditorías e integridad | SELECT, CASE, ORDER BY |
| 2 | Porcentaje por nivel de calidad | JOIN, GROUP BY, COUNT, cálculo de porcentaje |
| 3 | Hallazgos más frecuentes | SUM, WHERE con NOT IN, GROUP BY |
| 4 | Variables con menos datos aptos | JOIN, filtro con LIKE, LIMIT |
| 5 | Período del barómetro con fallas | JOIN de 3 tablas, MIN, MAX, AVG |
| 6 | Promedio crudo y depurado | AVG con CASE dentro (promedio condicional) |
| 7 | Días sin datos por año | SUBSTR sobre fechas, GROUP BY de dos campos |
| 8 | Completitud de cada sensor | JOIN, ORDER BY |
| 9 | Distancia entre estaciones | JOIN, CASE |
| 10 | Dictámenes emitidos | JOIN de 3 tablas |
| 11 | Archivos y huellas | comparación de campos con CASE |
| 12 | Ficha de las estaciones | pivote con MAX(CASE ...), CAST, subconsulta |
| 13 | Alertas de transmisión por nodo IoT | IN, GROUP BY |
| 14 | Lluvia mensual de la campaña | SUM, filtro por rango de fechas |
| 15 | Heladas por año | COUNT, MIN, filtro por valor |

## Resultados

### 1. ¿Qué auditorías se realizaron y se mantuvo la integridad del archivo original?

| id | archivo | registros | integridad |
|---|---|---|---|
| 1 | nasa_power_santa_fe_diario.csv | 730 | Verificada |
| 2 | inta_A872863_san_jorge.xls | 4136 | Verificada |
| 3 | inta_A872865_reconquista.xls | 3030 | Verificada |
| 4 | Conjunto (2): San Jorge y Reconquista | 7166 | Verificada |
| 5 | telemetria_simulador_manipulada.log | 2621 | Verificada |

Ningún archivo original cambió durante la auditoría.

### 2. ¿Qué porcentaje de registros quedó en cada nivel de calidad?

| archivo | calidad | registros | % |
|---|---|---|---|
| NASA POWER | APTO | 729 | 99,86 |
| NASA POWER | REVISAR | 1 | 0,14 |
| San Jorge | APTO | 2731 | 66,03 |
| San Jorge | SIN_DATOS | 819 | 19,80 |
| San Jorge | APTO_PARCIAL | 547 | 13,23 |
| San Jorge | REVISAR | 39 | 0,94 |
| Reconquista | APTO_PARCIAL | 2383 | 78,65 |
| Reconquista | APTO | 293 | 9,67 |
| Reconquista | SIN_DATOS | 186 | 6,14 |
| Reconquista | REVISAR | 168 | 5,54 |
| Telemetría | APTO | 2307 | 88,02 |
| Telemetría | REVISAR | 280 | 10,68 |
| Telemetría | NO_APTO | 34 | 1,30 |

La auditoría conjunta da el mismo resultado que la suma de las dos estaciones por separado (3024 aptos, 2930 aptos parciales, 1005 sin datos y 207 a revisar).

### 3. ¿Cuáles son los hallazgos más frecuentes?

| categoría | registros |
|---|---|
| DATO_INCOMPLETO | 5860 |
| DATO_FALTANTE | 2010 |
| VALOR_INUSUAL | 331 |
| VALOR_CONGELADO | 180 |
| DISCREPANTE | 100 |
| INCOHERENTE | 78 |
| DUPLICADO_O_REPLAY | 29 |
| SALTO_ANOMALO | 6 |
| ERROR_TIMESTAMP | 3 |
| FUERA_DE_RANGO | 1 |
| ERROR_FORMATO | 1 |

Lo más común es que falten datos, no que los datos estén mal. Las estaciones INTA tienen variables que se dejan de medir por períodos largos.

### 4. ¿Qué variables tienen menor proporción de datos aptos?

| sensor | variable | total | aptos | revisar | sin datos | % apto |
|---|---|---|---|---|---|---|
| A872865 | Duracion_Follaje_Mojado | 3030 | 941 | 0 | 2089 | 31,06 |
| A872865 | Presion_Media | 3030 | 1157 | 149 | 1724 | 38,18 |
| A872865 | Heliofania_Relativa | 3030 | 1163 | 0 | 1867 | 38,38 |
| A872865 | Heliofania_Efectiva | 3030 | 1164 | 0 | 1866 | 38,42 |
| A872865 | Radiacion_Global | 3030 | 1387 | 0 | 1643 | 45,78 |
| A872865 | Velocidad_Viento_200cm_Media | 3030 | 1949 | 0 | 1081 | 64,32 |
| A872865 | Velocidad_Viento_1000cm_Media | 3030 | 1949 | 0 | 1081 | 64,32 |
| A872865 | Velocidad_Viento_Maxima | 3030 | 1988 | 0 | 1042 | 65,61 |
| A872863 | Precipitacion_Pluviometrica | 4136 | 3000 | 0 | 1136 | 72,53 |
| A872863 | Precipitacion_Cronologica | 4136 | 3004 | 7 | 1125 | 72,63 |

La presión de Reconquista es la única variable con muchos valores a revisar.

### 5. ¿En qué período registró valores atípicos el barómetro de Reconquista?

| sensor | desde | hasta | días | presión media registrada |
|---|---|---|---|---|
| A872865 | 23/04/2026 | 17/11/2026 | 149 | 606,2 hPa |

Una presión de 600 hPa corresponde a unos 4000 m de altura. Reconquista está casi al nivel del mar: es una falla del barómetro.

### 6. ¿Cuánto cambia el promedio de cada variable al depurar los datos?

| sensor | variable | crudo | depurado | diferencia |
|---|---|---|---|---|
| A872863 | Humedad_Media | 74,00 | 74,00 | 0,00 |
| A872863 | Temperatura_Abrigo_150cm | 18,26 | 18,25 | 0,00 |
| A872863 | Temperatura_Suelo_10cm_Media | 19,85 | 19,81 | 0,05 |
| A872865 | Humedad_Media | 77,43 | 77,43 | 0,00 |
| A872865 | Presion_Media | 951,54 | 996,01 | -44,47 |
| A872865 | Temperatura_Abrigo_150cm | 20,74 | 20,75 | -0,01 |
| A872865 | Temperatura_Suelo_10cm_Media | 21,04 | 21,05 | -0,01 |

### 7. ¿Cuántos días sin datos tuvo cada estación por año?

San Jorge tuvo sus peores años en 2015 (247 días sin datos) y 2016 (328). Reconquista, en 2017 (66) y 2019 (59). Desde 2020 las dos estaciones tienen pocos días sin datos, salvo San Jorge en 2025 (26) y Reconquista en 2023 (27). La tabla completa sale al ejecutar la consulta.

### 8. ¿Qué porcentaje de las lecturas esperadas llegó de cada sensor?

| archivo | sensor | desde | hasta | esperadas | recibidas | % |
|---|---|---|---|---|---|---|
| Reconquista | A872865 | 19/12/2006 | 22/11/2026 | 7279 | 3030 | 41,63 |
| San Jorge | A872863 | 22/07/2013 | 22/11/2026 | 4872 | 4136 | 84,89 |
| NASA POWER | SIN_ID | 01/07/2024 | 30/06/2026 | 730 | 730 | 100,00 |
| Telemetría | NODO-01 / 02 / 03 | 20/11/2026 | 23/11/2026 | 456 / 432 / 432 | igual | 100,00 |

Reconquista empieza en 2006 pero tiene años enteros sin registros: llegó el 42 % de los días esperados.

### 9. ¿Qué distancia separa a las estaciones y son comparables?

| sensor A | sensor B | km | comparables |
|---|---|---|---|
| A872863 | A872865 | 361 | No |

Están a más de 50 km, por eso la app no las usa para marcar errores entre sí: las diferencias son de clima.

### 10. ¿Qué dictámenes se emitieron?

| archivo | fila | fecha | categoría | decisión | comentario |
|---|---|---|---|---|---|
| telemetria_simulador_manipulada.log | 604 | 20/11/2026 16:40 | DUPLICADO_O_REPLAY | PROBLEMA_CONFIRMADO | Retransmisión del broker remoto |
| inta_A872865_reconquista.xls | 2821 | 23/04/2026 | VALOR_INUSUAL | PROBLEMA_CONFIRMADO | Barómetro fuera de servicio |

### 11. ¿Qué archivos intervinieron en cada auditoría y cuál es su huella?

| auditoría | archivo | fuente | SHA-256 (inicio) | estado |
|---|---|---|---|---|
| 1 | nasa_power_santa_fe_diario.csv | NASA POWER | 79d66a914e1f3927 | Sin cambios |
| 2 | inta_A872863_san_jorge.xls | INTA | 96531f9f37f20a89 | Sin cambios |
| 3 | inta_A872865_reconquista.xls | INTA | 5962de8e2bb02098 | Sin cambios |
| 4 | inta_A872863_san_jorge.xls | INTA | 96531f9f37f20a89 | Sin cambios |
| 4 | inta_A872865_reconquista.xls | INTA | 5962de8e2bb02098 | Sin cambios |
| 5 | telemetria_simulador_manipulada.log | Simulador IoT | 7affb34e29b84c99 | Sin cambios |

La auditoría 4 tiene dos archivos: es el caso de la relación N:M entre auditoría y archivo.

### 12. ¿Dónde está cada estación?

| sensor | nombre | localidad | latitud | longitud |
|---|---|---|---|---|
| A872863 | San Jorge - EEA Rafaela | San Jorge | -31,95 | -61,83 |
| A872865 | Reconquista - EEA Reconquista | Reconquista | -29,2628 | -59,7127 |

### 13. ¿Qué alertas de transmisión registró cada nodo IoT?

| nodo | categoría | registros |
|---|---|---|
| (sin identificar) | ERROR_FORMATO | 1 |
| NODO-01 | DUPLICADO_O_REPLAY | 27 |
| NODO-01 | ERROR_TIMESTAMP | 2 |
| NODO-01 | FUERA_DE_RANGO | 1 |
| NODO-02 | VALOR_CONGELADO | 180 |
| NODO-02 | DUPLICADO_O_REPLAY | 2 |
| NODO-02 | ERROR_TIMESTAMP | 1 |
| NODO-03 | DISCREPANTE | 100 |

Coincide con la clave de manipulaciones (`datos/demo/clave_manipulaciones.txt`). El mensaje truncado no tiene sensor porque se cortó antes de ese campo.

### 14. ¿Cuánto llovió por mes en la campaña 2025/26, solo con datos aptos?

| mes | San Jorge (mm) | Reconquista (mm) |
|---|---|---|
| 2025-07 | 86,0 | 33,5 |
| 2025-08 | 122,8 | 79,8 |
| 2025-09 | 25,3 | 79,8 |
| 2025-10 | 88,3 | **0,0** |
| 2025-11 | 89,3 | **0,0** |
| 2025-12 | 82,5 | **0,0** |
| 2026-01 | 81,8 | 158,5 |
| 2026-02 | 151,3 | 2,3 |
| 2026-03 | 177,5 | 21,0 |
| 2026-04 | 126,8 | 0,8 |
| 2026-05 | 3,8 | 0,0 |
| 2026-06 | 52,0 | 0,0 |

Reconquista tiene tres meses seguidos en cero en plena primavera, con datos todos los días, y casi nada de lluvia entre febrero y abril de 2026. Es muy probable que el pluviómetro haya fallado. La auditoría no lo marca porque un 0 en lluvia es válido; se descubre al comparar con otra estación (ver [05_analisis_exploratorio.md](05_analisis_exploratorio.md)).

### 15. ¿Cuántos días con helada hubo por año en cada estación?

En San Jorge hubo entre 1 y 27 días con helada por año (27 en 2018) y la mínima más baja fue -7,4 °C en 2025. En Reconquista, que está más al norte, hubo como máximo 7 días por año y la mínima más baja fue -4,1 °C en 2012.
