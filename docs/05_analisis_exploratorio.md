# 5. Análisis exploratorio

El análisis completo, con el código y los gráficos, está en [`analisis/analisis_exploratorio.ipynb`](../analisis/analisis_exploratorio.ipynb). Este documento resume lo que se encontró.

**Pregunta:** ¿qué tan confiables son los datos climáticos públicos de estaciones del centro y norte de Santa Fe para analizar la campaña 2025/26, y cuánto cambia el diagnóstico si se usan sin depurar?

## Cómo ejecutar el notebook

```
uv sync --group analisis
```

Abrir `analisis/analisis_exploratorio.ipynb` en VS Code (extensión Jupyter) o en Jupyter, con el entorno `.venv`, y ejecutar todas las celdas. También se puede ejecutar desde la terminal:

```
uv run --group analisis jupyter nbconvert --to notebook --execute --inplace analisis/analisis_exploratorio.ipynb
```

El notebook audita los archivos de `datos/ejemplos/` con el auditor y exporta el modelo estrella en `analisis/salida/`. No necesita haber usado la app antes. Tarda alrededor de un minuto.

## 5.1 Calidad de los datos

![Nivel de calidad por estación](imagenes/calidad_por_estacion.png)

| Estación | Apto | Apto parcial | Revisar | Sin datos |
|---|---|---|---|---|
| San Jorge | 66,0 % | 13,2 % | 0,9 % | 19,8 % |
| Reconquista | 9,7 % | 78,6 % | 5,5 % | 6,1 % |

San Jorge tiene más días completos, pero también más días sin ningún dato (sobre todo en 2015 y 2016). En Reconquista casi todos los días tienen alguna variable sin medir (heliofanía, radiación, presión), por eso la mayoría queda como apto parcial.

Hallazgos por categoría:

| Estación | Dato faltante | Incoherencia | Variación anómala | Valor atípico |
|---|---|---|---|---|
| Reconquista | 186 | 14 | 2 | 152 |
| San Jorge | 819 | 25 | 1 | 13 |

Las incoherencias son días con punto de rocío mayor que la temperatura, o con lluvia en 30 minutos mayor que la lluvia del día. Las dos cosas son físicamente imposibles.

## 5.2 Efecto de la depuración

![Presión media en Reconquista](imagenes/presion_reconquista.png)

El barómetro de Reconquista registró valores cercanos a 600 hPa durante 149 días, entre abril y noviembre de 2026. En gris se ven esos valores crudos; la auditoría los marcó como atípicos y quedan fuera del dato depurado.

| Variable | Estación | Media cruda | Media depurada |
|---|---|---|---|
| Presión media (hPa) | Reconquista | 951,54 | 996,01 |
| Temperatura media (°C) | Reconquista | 20,74 | 20,75 |
| Temperatura media (°C) | San Jorge | 18,26 | 18,25 |
| Humedad media (%) | Reconquista | 77,43 | 77,43 |

En la presión, usar el dato crudo da un error de 44 hPa en el promedio. En temperatura y humedad casi no hay diferencia porque los errores son pocos y aislados.

## 5.3 Estadística descriptiva

Con datos depurados:

| Variable | Estación | n | Media | Mediana | Desvío | Mínimo |
|---|---|---|---|---|---|---|
| Temperatura media (°C) | Reconquista | 2790 | 20,75 | 21,45 | 5,91 | 3,73 |
| Temperatura media (°C) | San Jorge | 3071 | 18,25 | 18,81 | 6,16 | 1,34 |
| Humedad relativa (%) | Reconquista | 2788 | 77,43 | 78,00 | 12,82 | 34,00 |
| Humedad relativa (%) | San Jorge | 3079 | 74,00 | 75,00 | 15,32 | 0,00 |
| Precipitación diaria (mm) | Reconquista | 2713 | 2,29 | 0,00 | 9,52 | 0,00 |
| Precipitación diaria (mm) | San Jorge | 3000 | 2,05 | 0,00 | 8,62 | 0,00 |

![Histograma de temperatura media](imagenes/histograma_temperatura.png)

Reconquista es en promedio 2,5 °C más cálida y más húmeda que San Jorge, lo que corresponde a su ubicación más al norte. La lluvia diaria tiene mediana 0: la mayoría de los días no llueve y unos pocos días concentran casi toda la lluvia, por eso la media no la representa bien.

En San Jorge aparece una humedad mínima de 0 %, que no es creíble para un promedio diario. No supera el rango físico (0 a 100) y por eso pasa como apta. Es un ejemplo de por qué conviene cargar límites agronómicos en el perfil.

## 5.4 Campaña 2025/26 (julio 2025 a junio 2026)

| Estación | Días con helada | Mínima absoluta | Días > 35 °C | Máxima absoluta |
|---|---|---|---|---|
| Reconquista | 3 | -2,2 °C | 32 | 41,3 °C |
| San Jorge | 13 | -5,8 °C | 27 | 38,5 °C |

![Precipitación mensual de la campaña](imagenes/lluvia_campana.png)

| | Reconquista | San Jorge | NASA POWER (Santa Fe) |
|---|---|---|---|
| Lluvia de la campaña | 375,5 mm | 1087,0 mm | 1190,1 mm |

### La lluvia de Reconquista

Reconquista marca 0 mm en octubre, noviembre y diciembre de 2025, con dato todos los días, y solo 24 mm entre febrero y abril de 2026. En esos mismos meses San Jorge registró 456 mm y NASA POWER 542 mm.

| Mes | Reconquista | San Jorge | NASA POWER |
|---|---|---|---|
| 2025-10 | 0,0 | 88,2 | 9,4 |
| 2025-11 | 0,0 | 89,2 | 124,3 |
| 2025-12 | 0,0 | 82,5 | 117,8 |
| 2026-02 | 2,2 | 151,2 | 161,6 |
| 2026-03 | 21,0 | 177,5 | 160,5 |
| 2026-04 | 0,8 | 126,8 | 219,9 |

Las estaciones están a 361 km y parte de la diferencia puede ser climática, pero meses enteros sin lluvia en primavera y verano en el noreste santafesino son un indicio fuerte de falla del pluviómetro.

**La auditoría no lo detecta.** Un 0 en lluvia es un valor válido y la repetición de ceros es normal, por eso la lluvia no tiene control de señal congelada. Este caso muestra que las reglas automáticas no reemplazan la comparación con otra fuente.

## 5.5 Correlación

![Matriz de correlación](imagenes/correlacion.png)

Correlación de Pearson entre variables diarias de Reconquista (datos aptos):

- Radiación y heliofanía: **0,88**. Más horas de sol, más radiación.
- Humedad y radiación: **-0,77**. Los días húmedos suelen ser nublados.
- Punto de rocío y temperatura mínima: **0,92**. La mínima nocturna queda cerca del punto de rocío.
- Viento: casi sin relación con las demás variables.

Correlación no significa causa: la humedad no baja la radiación, las dos dependen de la nubosidad.

## 5.6 Regresión lineal simple

![Regresión de radiación en función de heliofanía](imagenes/regresion_radiacion.png)

```
Radiación global (MJ/m²) = 1,885 x Heliofanía efectiva (h) + 3,285
R² = 0,778   (1164 días)
```

Cada hora más de sol suma en promedio 1,9 MJ/m² de radiación. La recta explica el 78 % de la variación. El resto depende de la época del año (en verano el sol está más alto y cada hora aporta más). Sirve para estimar la radiación de los días en que solo se registró la heliofanía.

## 5.7 Conclusiones

1. Los datos públicos sirven para analizar la campaña, pero **no sin depurar**. La falla del barómetro de Reconquista cambia el promedio de presión en 44 hPa.
2. El problema más frecuente es la falta de datos, no el dato erróneo. Antes de comparar estaciones hay que revisar qué variables y qué períodos tienen datos en las dos.
3. La campaña 2025/26 tuvo más heladas en San Jorge (13 días) y más días de calor extremo en Reconquista (32 días sobre 35 °C).
4. La lluvia de Reconquista de la campaña no es confiable. Para esa estación conviene usar como referencia San Jorge o NASA POWER hasta confirmar el estado del pluviómetro con el INTA.
5. La heliofanía permite estimar la radiación con un error aceptable (R² = 0,78).
6. El control cruzado entre fuentes tiene que formar parte del análisis: algunas fallas, como la lluvia en cero, no se ven mirando una sola serie.
