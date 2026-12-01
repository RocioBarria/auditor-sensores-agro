# 7. Informe final y presentación

## Resumen

Se desarrolló un auditor de datos de sensores para el agro y se lo aplicó a dos estaciones meteorológicas del INTA (San Jorge y Reconquista) y a la serie de NASA POWER de Santa Fe. El auditor clasifica cada dato sin borrarlo, guarda todo en una base relacional y exporta un modelo estrella para el tablero.

La respuesta a la pregunta del proyecto es que **los datos públicos sirven para analizar la campaña 2025/26, pero no sin depurar y no sin comparar fuentes**.

## De la pregunta a la decisión

| Pregunta | Dato | Visual | Decisión |
|---|---|---|---|
| ¿Se puede confiar en la presión de Reconquista? | 149 días cerca de 600 hPa; el promedio cambia 44 hPa | Serie de presión, cruda en gris y depurada en negro | Usar solo el dato depurado. Avisar al INTA del barómetro |
| ¿Cuánto llovió en la campaña? | Reconquista 375 mm, San Jorge 1087 mm, NASA 1190 mm; Reconquista con 3 meses en cero | Barras de lluvia mensual por estación | No usar la lluvia de Reconquista de la campaña. Tomar San Jorge o NASA como referencia hasta confirmar |
| ¿Hubo más riesgo de helada o de calor? | San Jorge 13 días con helada; Reconquista 32 días sobre 35 °C | Tarjetas por estación | En San Jorge, considerar la fecha de siembra según el riesgo de helada; en Reconquista, el estrés por calor |
| ¿Qué estaciones tienen datos suficientes? | San Jorge 85 % de días recibidos; Reconquista 42 % | Barras de completitud y calidad por variable | Antes de comparar, revisar qué variables y períodos tienen datos en las dos |
| ¿Se puede estimar la radiación si falta? | Radiación = 1,885 x Heliofanía + 3,285 (R² = 0,78) | Dispersión con recta | Usar la heliofanía para estimar la radiación de los días sin ese dato, indicando que es estimada |

## Criterios de diseño del tablero

Se aplicaron los criterios vistos en la materia de storytelling y diseño de tableros:

- **Partir de una pregunta concreta.** Cada página responde una sola pregunta (resumen de calidad, crudo y depurado, calidad por variable, hallazgos, estaciones).
- **Orden de lectura en Z.** Arriba a la izquierda las tarjetas con los números principales, a la derecha los filtros, abajo el gráfico de detalle.
- **Pocos colores y con significado.** Negro para el dato apto o depurado, gris para el crudo o sin datos, ámbar para revisar y rojo para no apto. No se usan escalas arcoíris.
- **Doble codificación.** El estado del dato no depende solo del color: también se indica con el nombre de la categoría, el tipo de línea o la posición, para personas con daltonismo.
- **Contraste suficiente (WCAG).** Texto negro sobre fondo blanco; el gris del dato crudo se usa solo para líneas y puntos, no para texto.
- **Una variable por vez.** Los promedios se calculan con un solo filtro de variable porque cada una tiene su unidad.
- **Mostrar lo que se descartó.** El gráfico principal superpone crudo y depurado para que se vea qué quitó la auditoría y por qué.

## Guion de la presentación

Duración sugerida: 10 a 15 minutos.

1. **El problema** (1 min). Las decisiones del agro dependen de datos de sensores que tienen errores que no se ven.
2. **La pregunta** (1 min). ¿Qué tan confiables son los datos públicos de Santa Fe para analizar la campaña 2025/26?
3. **Los datos** (1 min). Dos estaciones INTA y NASA POWER. Qué variables tienen y de qué período son.
4. **El auditor en funcionamiento** (4 min). Demostración en vivo:
   - cargar los dos archivos INTA y marcar la auditoría conjunta;
   - mostrar cómo entendió las columnas;
   - ver el resultado, la calidad por variable y un hallazgo (el barómetro de Reconquista);
   - emitir un dictamen;
   - exportar el modelo para Power BI.
5. **El modelo de datos** (1 min). Diagrama relacional y modelo estrella.
6. **El tablero** (3 min). Crudo y depurado de la presión; lluvia de la campaña; heladas y calor.
7. **Hallazgos y decisiones** (2 min). La tabla "De la pregunta a la decisión".
8. **Límites y próximos pasos** (1 min). Ver abajo.

Material para la demostración: los archivos de `datos/ejemplos/` y, para mostrar fallas de IoT, `datos/demo/telemetria_simulador_manipulada.log` con el perfil `datos/demo/perfil_demostracion.json`.

## Límites

- Los umbrales del catálogo son provisorios. Para un uso formal hay que cargarlos con fuente (SMN, INTA, bibliografía) desde la pestaña Reglas.
- La auditoría marca indicios; la decisión final es del especialista.
- Algunas fallas no se detectan mirando una sola serie, como la lluvia en cero de Reconquista.
- San Jorge y Reconquista están a 361 km: no sirven para validarse entre sí. La comparación entre sensores vecinos necesita estaciones cercanas (menos de 50 km).
- NASA POWER es un dato de modelo y satélite promediado sobre una región, no una medición en el lugar.

## Próximos pasos

- Cargar umbrales con fuente para las variables principales de la región.
- Incorporar estaciones cercanas entre sí para habilitar la comparación entre vecinos.
- Agregar un control que compare la lluvia mensual con una fuente de referencia, para detectar casos como el de Reconquista.
- Probar la versión portable en Linux.
