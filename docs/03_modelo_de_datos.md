# 3. Modelo de datos

El proyecto usa dos modelos:

- **Modelo relacional** (base `resultados_auditoria/auditoria_sensores.db`, SQLite): guarda todas las auditorías, sus resultados y los dictámenes. Es la base de trabajo de la app.
- **Modelo estrella** (exportación para Power BI o R): una tabla de hechos con las mediciones y tablas de dimensiones. Es el insumo del tablero.

Los diagramas editables están en `docs/diagramas/` (abrir con [draw.io](https://app.diagrams.net)).

## 3.1 Modelo entidad-relación

Entidades principales:

| Entidad | Qué representa |
|---|---|
| Auditoría (`ejecuciones_auditoria`) | Cada vez que se audita un archivo o un conjunto de archivos |
| Archivo auditado (`archivos_auditados`) | Archivo original que intervino en una auditoría, con su huella SHA-256 |
| Lectura (`lecturas_auditadas`) | Una fila del archivo original: un momento de un sensor |
| Medición (`mediciones_auditadas`) | Una variable de una lectura (por ejemplo, la temperatura de ese día) |
| Dictamen (`decisiones_analista`) | Decisión del especialista sobre una lectura |

Entidades de resumen, que dependen de la auditoría: resumen por categoría, resumen por variable, completitud por sensor, comparación entre sensores, distancia entre sensores y metadatos de la fuente (ficha de la estación).

Relaciones:

- Una auditoría tiene muchas lecturas; cada lectura pertenece a una sola auditoría (1:N).
- Una lectura tiene muchas mediciones (1:N).
- Una lectura puede tener varios dictámenes a lo largo del tiempo; se usa el último (1:N).
- **Auditoría y archivo es una relación N:M**: una auditoría conjunta usa varios archivos y un mismo archivo puede auditarse muchas veces. Se resuelve con la tabla intermedia `archivos_auditados`, que además guarda el hash, el origen y la licencia de cada archivo en esa auditoría.
- **Sensor con sensor también es N:M** (cada estación se compara con varias). Se resuelve con `distancias_sensores`, que guarda cada par una sola vez.

```mermaid
erDiagram
    ejecuciones_auditoria ||--o{ lecturas_auditadas : "tiene"
    ejecuciones_auditoria ||--|{ archivos_auditados : "usa"
    lecturas_auditadas ||--o{ mediciones_auditadas : "tiene"
    lecturas_auditadas ||--o{ decisiones_analista : "recibe"
    ejecuciones_auditoria ||--o{ resumen_anomalias : "resume"
    ejecuciones_auditoria ||--o{ resumen_variables : "resume"
    ejecuciones_auditoria ||--o{ completitud_sensores : "mide"
    ejecuciones_auditoria ||--o{ comparacion_sensores : "compara"
    ejecuciones_auditoria ||--o{ distancias_sensores : "calcula"
    ejecuciones_auditoria ||--o{ metadatos_fuente : "describe"

    ejecuciones_auditoria {
        INTEGER id_ejecucion PK
        TEXT fecha_hora
        TEXT archivo
        TEXT sha256_inicial
        TEXT sha256_final
        INTEGER integridad_ok
        TEXT perfil
        INTEGER total_filas
        TEXT analista
    }
    archivos_auditados {
        INTEGER id_archivo PK
        INTEGER id_ejecucion FK
        TEXT archivo
        TEXT sha256_inicial
        TEXT sha256_final
        TEXT fuente
        TEXT licencia
    }
    lecturas_auditadas {
        INTEGER id_lectura PK
        INTEGER id_ejecucion FK
        INTEGER numero_fila
        TEXT timestamp
        TEXT id_sensor
        TEXT categoria
        TEXT motivo
        TEXT calidad
    }
    mediciones_auditadas {
        INTEGER id_medicion PK
        INTEGER id_lectura FK
        TEXT variable
        TEXT valor_original
        REAL valor_numerico
        TEXT categoria
        TEXT motivo
        TEXT calidad
    }
    decisiones_analista {
        INTEGER id_decision PK
        INTEGER id_lectura FK
        TEXT fecha_hora
        TEXT analista
        TEXT decision
        TEXT comentario
    }
    resumen_anomalias {
        INTEGER id_resumen PK
        INTEGER id_ejecucion FK
        TEXT categoria
        INTEGER cantidad
        REAL porcentaje
    }
    resumen_variables {
        INTEGER id_resumen_variable PK
        INTEGER id_ejecucion FK
        TEXT id_sensor
        TEXT variable
        INTEGER total
        INTEGER apto
        REAL porcentaje_apto
    }
    completitud_sensores {
        INTEGER id_completitud PK
        INTEGER id_ejecucion FK
        TEXT id_sensor
        INTEGER esperadas
        INTEGER recibidas
        REAL porcentaje
    }
    comparacion_sensores {
        INTEGER id_comparacion PK
        INTEGER id_ejecucion FK
        TEXT id_sensor
        TEXT variable
        REAL desvio
        REAL deriva
    }
    distancias_sensores {
        INTEGER id_distancia PK
        INTEGER id_ejecucion FK
        TEXT sensor_a
        TEXT sensor_b
        REAL km
        INTEGER comparable
    }
    metadatos_fuente {
        INTEGER id_metadato PK
        INTEGER id_ejecucion FK
        TEXT id_sensor
        TEXT clave
        TEXT valor
    }
```

## 3.2 Modelo relacional

Convenciones: **PK** clave primaria, **FK** clave foránea, **Oblig.** el campo no puede quedar vacío (`NOT NULL`). Todas las claves primarias son enteros autoincrementales, por lo tanto únicas.

### ejecuciones_auditoria

| Campo | Tipo | Clave | Oblig. | Descripción |
|---|---|---|---|---|
| id_ejecucion | INTEGER | PK | Sí | Número de auditoría |
| fecha_hora | TEXT | | Sí | Fecha y hora ISO 8601 |
| archivo | TEXT | | Sí | Nombre del archivo o del conjunto |
| tabla | TEXT | | Sí | Hoja o tabla auditada |
| sha256_inicial | TEXT | | Sí | Huella antes de auditar |
| sha256_final | TEXT | | Sí | Huella después de auditar |
| integridad_ok | INTEGER | | Sí | 1 si las huellas coinciden (CHECK 0 o 1) |
| perfil | TEXT | | Sí | Perfil de reglas usado |
| sha256_config | TEXT | | Sí | Huella de las reglas usadas |
| fuente_declarada | TEXT | | No | Origen declarado por quien carga |
| licencia_declarada | TEXT | | No | Permiso de uso declarado |
| total_filas | INTEGER | | Sí | Registros auditados |
| carpeta | TEXT | | No | Carpeta de resultados |
| analista | TEXT | | No | Responsable |
| sha256_manifiesto | TEXT | | No | Huella del manifiesto de resultados |

### archivos_auditados

| Campo | Tipo | Clave | Oblig. | Descripción |
|---|---|---|---|---|
| id_archivo | INTEGER | PK | Sí | |
| id_ejecucion | INTEGER | FK → ejecuciones_auditoria | Sí | |
| archivo | TEXT | | Sí | Nombre del archivo original |
| sha256_inicial | TEXT | | Sí | |
| sha256_final | TEXT | | Sí | |
| fuente | TEXT | | No | |
| licencia | TEXT | | No | |

### lecturas_auditadas

| Campo | Tipo | Clave | Oblig. | Descripción |
|---|---|---|---|---|
| id_lectura | INTEGER | PK | Sí | |
| id_ejecucion | INTEGER | FK → ejecuciones_auditoria | Sí | |
| numero_fila | INTEGER | | Sí | Fila en el archivo original |
| timestamp | TEXT | | No | Vacío si la fecha no se pudo leer |
| id_sensor | TEXT | | Sí | Sensor o estación |
| categoria | TEXT | | Sí | Categoría del registro |
| motivo | TEXT | | Sí | Explicación |
| calidad | TEXT | | No | Nivel de calidad |

### mediciones_auditadas

| Campo | Tipo | Clave | Oblig. | Descripción |
|---|---|---|---|---|
| id_medicion | INTEGER | PK | Sí | |
| id_lectura | INTEGER | FK → lecturas_auditadas | Sí | |
| variable | TEXT | | Sí | Nombre de la columna |
| valor_original | TEXT | | No | Valor tal como venía |
| valor_numerico | REAL | | No | Valor convertido a número |
| categoria | TEXT | | Sí | Categoría de la medición |
| motivo | TEXT | | Sí | |
| calidad | TEXT | | No | |

### decisiones_analista

| Campo | Tipo | Clave | Oblig. | Descripción |
|---|---|---|---|---|
| id_decision | INTEGER | PK | Sí | |
| id_lectura | INTEGER | FK → lecturas_auditadas | Sí | |
| fecha_hora | TEXT | | Sí | |
| analista | TEXT | | Sí | Quién decide |
| decision | TEXT | | Sí | `EVENTO_REAL`, `PROBLEMA_CONFIRMADO` o `PENDIENTE` (CHECK) |
| comentario | TEXT | | No | Fundamento |

### Tablas de resumen

Todas tienen PK propia y FK `id_ejecucion` → `ejecuciones_auditoria`.

| Tabla | Campos | Uso |
|---|---|---|
| resumen_anomalias | categoria, cantidad, porcentaje | Cantidad de registros por categoría |
| resumen_variables | id_sensor, variable, total, apto, revisar, no_apto, sin_evaluar, faltante, porcentaje_apto, minimo, media, maximo | Calidad por variable y sensor |
| completitud_sensores | id_sensor, desde, hasta, frecuencia_minutos, esperadas, recibidas, porcentaje | Lecturas recibidas sobre las esperadas |
| comparacion_sensores | id_sensor, variable, comparaciones, desvio, deriva, limite, posible_deriva, referencia | Comparación con vecinos |
| distancias_sensores | sensor_a, sensor_b, km, comparable | Distancia entre estaciones |
| metadatos_fuente | id_sensor, clave, valor | Ficha de la estación (formato clave-valor) |

### Decisiones de diseño

- `id_sensor` se guarda como texto en cada lectura y no como tabla aparte: los archivos traen sensores que no se conocen de antemano. La tabla de sensores aparece en el modelo estrella (`dim_sensores`), armada con la ficha de la estación.
- La ficha de la estación se guarda como clave-valor porque cada fuente trae campos distintos. La consulta 12 de `sql/consultas.sql` la pasa a formato de tabla.
- Lectura y medición están separadas para poder juzgar cada variable por separado: un día puede tener la temperatura bien y la presión mal.
- Las fechas se guardan como texto ISO 8601 (`2026-04-23T00:00:00`), que en SQLite se ordena y se compara bien.
- Índices en las FK más consultadas: `lecturas_auditadas(id_ejecucion)`, `mediciones_auditadas(id_lectura)` y `decisiones_analista(id_lectura)`.

El script de creación completo está en `auditor/salidas.py` (variable `ESQUEMA`).

## 3.3 Modelo estrella (exportación)

Se genera desde **Resultados > Exportar datos > Modelo para Power BI**, en CSV o Excel. Tabla de hechos: una fila por medición. Las dimensiones describen el sensor, la variable, la categoría y la auditoría.

```mermaid
erDiagram
    dim_sensores ||--o{ hechos_mediciones : "id_sensor"
    dim_variables ||--o{ hechos_mediciones : "variable"
    dim_categorias ||--o{ hechos_mediciones : "categoria_hallazgo"
    auditoria ||--o{ hechos_mediciones : "id_auditoria"

    hechos_mediciones {
        int id_auditoria FK
        int fila_origen
        datetime marca_temporal
        date fecha
        text id_sensor FK
        text variable FK
        text categoria_hallazgo FK
        text valor_original
        real valor_numerico
        real valor_validado
        real valor_imputado
        int imputado
        text aptitud
        text dictamen
        text aptitud_final
    }
    dim_sensores {
        text id_sensor PK
        text nombre
        text localidad
        text provincia
        real latitud
        real longitud
        real altitud
    }
    dim_variables {
        text variable PK
        text unidad
        real limite_fisico_inferior
        real limite_fisico_superior
        real limite_agronomico_inferior
        real limite_agronomico_superior
        real variacion_maxima
        text referencia_tecnica
        int continua
    }
    dim_categorias {
        text categoria_hallazgo PK
        text denominacion
        text aptitud
        text descripcion
        text accion_recomendada
    }
    auditoria {
        int id_auditoria PK
        text fecha_hora
        text archivo
        text perfil
        text analista
        text sha256_inicial
        int integridad_ok
    }
```

Columnas clave para comparar crudo y depurado:

- `valor_numerico`: dato crudo, tal como lo registró la fuente.
- `valor_validado`: dato depurado; vacío si la medición no es apta.
- `valor_imputado`: depurado y completado por interpolación (solo para graficar).
- `aptitud_final`: calidad considerando el dictamen del especialista.

Para filtrar por fecha en Power BI se agrega una tabla calendario relacionada con `hechos_mediciones[fecha]` (ver [06_guia_tablero.md](06_guia_tablero.md)).

Cada exportación incluye `diccionario_datos.md` con la descripción de cada columna y medidas DAX sugeridas.
