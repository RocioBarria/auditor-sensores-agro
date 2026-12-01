-- Consultas sobre la base resultados_auditoria/auditoria_sensores.db
-- Se pueden ejecutar con DB Browser for SQLite, DBeaver o la consola sqlite3.
-- Las consultas 4 a 9, 12, 14 y 15 usan la auditoría conjunta de las estaciones INTA.
-- La 13 usa la telemetría de prueba (datos/demo).


-- 1. ¿Qué auditorías se realizaron y se mantuvo la integridad del archivo original?
SELECT id_ejecucion, fecha_hora, archivo, total_filas AS registros,
       CASE integridad_ok WHEN 1 THEN 'Verificada' ELSE 'Alterada' END AS integridad
FROM ejecuciones_auditoria
ORDER BY id_ejecucion;


-- 2. ¿Qué porcentaje de registros quedó en cada nivel de calidad?
SELECT e.archivo, l.calidad, COUNT(*) AS registros,
       ROUND(100.0 * COUNT(*) / e.total_filas, 2) AS porcentaje
FROM lecturas_auditadas l
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
GROUP BY e.id_ejecucion, l.calidad
ORDER BY e.id_ejecucion, registros DESC;


-- 3. ¿Cuáles son los hallazgos más frecuentes en todas las auditorías?
SELECT categoria, SUM(cantidad) AS registros
FROM resumen_anomalias
WHERE categoria NOT IN ('OK', 'NO_EVALUADO') AND cantidad > 0
GROUP BY categoria
ORDER BY registros DESC;


-- 4. ¿Qué variables tienen menor proporción de datos aptos? (se excluyen las que la estación nunca midió)
SELECT r.id_sensor, r.variable, r.total, r.apto, r.revisar, r.no_apto, r.faltante AS sin_datos, r.porcentaje_apto
FROM resumen_variables r
JOIN ejecuciones_auditoria e ON e.id_ejecucion = r.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%' AND r.sin_evaluar = 0 AND r.faltante < r.total
ORDER BY r.porcentaje_apto
LIMIT 10;


-- 5. ¿En qué período registró valores atípicos el barómetro de Reconquista?
SELECT l.id_sensor, MIN(l.timestamp) AS desde, MAX(l.timestamp) AS hasta, COUNT(*) AS dias,
       ROUND(AVG(m.valor_numerico), 1) AS presion_media_registrada
FROM mediciones_auditadas m
JOIN lecturas_auditadas l ON l.id_lectura = m.id_lectura
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%' AND m.variable = 'Presion_Media' AND m.categoria = 'VALOR_INUSUAL'
GROUP BY l.id_sensor;


-- 6. ¿Cuánto cambia el promedio de cada variable al depurar los datos?
SELECT l.id_sensor, m.variable,
       ROUND(AVG(m.valor_numerico), 2) AS promedio_crudo,
       ROUND(AVG(CASE WHEN m.calidad = 'APTO' THEN m.valor_numerico END), 2) AS promedio_depurado,
       ROUND(AVG(m.valor_numerico) - AVG(CASE WHEN m.calidad = 'APTO' THEN m.valor_numerico END), 2) AS diferencia
FROM mediciones_auditadas m
JOIN lecturas_auditadas l ON l.id_lectura = m.id_lectura
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%'
  AND m.variable IN ('Temperatura_Abrigo_150cm', 'Temperatura_Suelo_10cm_Media', 'Presion_Media', 'Humedad_Media')
GROUP BY l.id_sensor, m.variable
ORDER BY l.id_sensor, m.variable;


-- 7. ¿Cuántos días sin datos tuvo cada estación por año?
SELECT l.id_sensor, SUBSTR(l.timestamp, 1, 4) AS anio, COUNT(*) AS dias_sin_datos
FROM lecturas_auditadas l
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%' AND l.calidad = 'SIN_DATOS'
GROUP BY l.id_sensor, anio
ORDER BY l.id_sensor, anio;


-- 8. ¿Qué porcentaje de las lecturas esperadas llegó de cada sensor?
SELECT e.archivo, c.id_sensor, c.desde, c.hasta, c.esperadas, c.recibidas, c.porcentaje
FROM completitud_sensores c
JOIN ejecuciones_auditoria e ON e.id_ejecucion = c.id_ejecucion
ORDER BY c.porcentaje;


-- 9. ¿Qué distancia separa a las estaciones y son comparables?
SELECT d.sensor_a, d.sensor_b, d.km,
       CASE d.comparable WHEN 1 THEN 'Sí' ELSE 'No' END AS comparables
FROM distancias_sensores d
JOIN ejecuciones_auditoria e ON e.id_ejecucion = d.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%';


-- 10. ¿Qué dictámenes se emitieron, quién los emitió y con qué fundamento?
SELECT e.archivo, l.numero_fila, l.timestamp, l.categoria, d.decision, d.analista, d.comentario, d.fecha_hora
FROM decisiones_analista d
JOIN lecturas_auditadas l ON l.id_lectura = d.id_lectura
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
ORDER BY d.fecha_hora;


-- 11. ¿Qué archivos originales intervinieron en cada auditoría y cuál es su huella?
SELECT a.id_ejecucion, a.archivo, a.fuente, a.licencia, SUBSTR(a.sha256_inicial, 1, 16) AS sha256_inicio,
       CASE WHEN a.sha256_inicial = a.sha256_final THEN 'Sin cambios' ELSE 'Modificado' END AS estado
FROM archivos_auditados a
ORDER BY a.id_ejecucion;


-- 12. ¿Dónde está cada estación? (ficha de metadatos en formato de tabla)
SELECT id_sensor,
       MAX(CASE WHEN clave = 'Nombre' THEN valor END) AS nombre,
       MAX(CASE WHEN clave = 'Localidad' THEN valor END) AS localidad,
       ROUND(MAX(CASE WHEN clave = 'Latitud' THEN CAST(valor AS REAL) END), 4) AS latitud,
       ROUND(MAX(CASE WHEN clave = 'Longitud' THEN CAST(valor AS REAL) END), 4) AS longitud
FROM metadatos_fuente
WHERE id_ejecucion = (SELECT MAX(id_ejecucion) FROM ejecuciones_auditoria WHERE tabla LIKE 'Conjunto%')
GROUP BY id_sensor;


-- 13. ¿Qué alertas de integridad de transmisión registró cada nodo IoT?
SELECT l.id_sensor, l.categoria, COUNT(*) AS registros
FROM lecturas_auditadas l
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
WHERE e.archivo LIKE 'telemetria%'
  AND l.categoria IN ('DUPLICADO_O_REPLAY', 'ERROR_TIMESTAMP', 'ERROR_FORMATO', 'VALOR_CONGELADO', 'DISCREPANTE', 'FUERA_DE_RANGO')
GROUP BY l.id_sensor, l.categoria
ORDER BY l.id_sensor, registros DESC;


-- 14. ¿Cuánto llovió por mes en la campaña 2025/26, solo con datos aptos?
SELECT l.id_sensor, SUBSTR(l.timestamp, 1, 7) AS mes, ROUND(SUM(m.valor_numerico), 1) AS lluvia_mm, COUNT(*) AS dias_con_dato
FROM mediciones_auditadas m
JOIN lecturas_auditadas l ON l.id_lectura = m.id_lectura
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%' AND m.variable = 'Precipitacion_Pluviometrica' AND m.calidad = 'APTO'
  AND l.timestamp >= '2025-07-01' AND l.timestamp < '2026-07-01'
GROUP BY l.id_sensor, mes
ORDER BY l.id_sensor, mes;


-- 15. ¿Cuántos días con helada (mínima bajo 0 °C) hubo por año en cada estación?
SELECT l.id_sensor, SUBSTR(l.timestamp, 1, 4) AS anio, COUNT(*) AS dias_con_helada, MIN(m.valor_numerico) AS minima_absoluta
FROM mediciones_auditadas m
JOIN lecturas_auditadas l ON l.id_lectura = m.id_lectura
JOIN ejecuciones_auditoria e ON e.id_ejecucion = l.id_ejecucion
WHERE e.tabla LIKE 'Conjunto%' AND m.variable = 'Temperatura_Abrigo_150cm_Minima'
  AND m.calidad = 'APTO' AND m.valor_numerico < 0
GROUP BY l.id_sensor, anio
ORDER BY l.id_sensor, anio;
