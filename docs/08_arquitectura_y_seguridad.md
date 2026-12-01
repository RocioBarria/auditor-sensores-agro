# 8. Arquitectura y seguridad

## Requisitos

- Funciona en la computadora del usuario, sin internet y sin servidor.
- Nunca modifica ni borra los archivos originales.
- Clasifica, no borra: todo registro queda en el resultado con su motivo.
- Se puede usar sin terminal (ventana) y sin instalar Python (versión portable).
- Las reglas se adaptan sin programar.

## Flujo

```mermaid
flowchart LR
    A[Archivo original] -->|solo lectura + SHA-256| B[Ingesta]
    B --> C[Mapeo de columnas]
    C --> D[Controles]
    D --> E[Clasificación]
    E --> F[(SQLite)]
    E --> G[CSV etiquetado y reporte]
    F --> H[Exportación: completo, depurado, modelo estrella]
    H --> I[Power BI / R]
    A -->|SHA-256 final| J{¿Coincide?}
```

## Tecnologías

| Uso | Herramienta |
|---|---|
| Lenguaje | Python 3.11 o superior |
| Datos | pandas |
| Base de datos | SQLite (`sqlite3`, incluido en Python) |
| Lectura de Excel | openpyxl (`.xlsx`) y xlrd (`.xls`) |
| XML seguro | defusedxml |
| Informe PDF | fpdf2 |
| Ventana | tkinter (incluido en Python) |
| Versión portable | PyInstaller |
| Entorno y dependencias | uv |
| Análisis | Jupyter, matplotlib |
| Tablero | Power BI Desktop o R + Shiny |

## Estructura del código

| Archivo | Qué hace |
|---|---|
| `app.py` | Abre la ventana. Es lo que se empaqueta en el portable |
| `config_reglas.json` | Catálogo base de variables y perfiles de referencia |
| `auditor/rutas.py` | Dónde están las reglas, los perfiles y los resultados |
| `auditor/integridad.py` | Lectura en modo solo lectura y SHA-256 |
| `auditor/seguridad.py` | Límites de tamaño, limpieza de texto, escritura segura |
| `auditor/ingesta.py` | Lee cada formato y lo pasa a una tabla de texto |
| `auditor/reglas.py` | Carga las reglas, reconoce columnas, convierte números y fechas |
| `auditor/controles.py` | Controles de calidad (congelado, coherencia, vecinos, completitud) |
| `auditor/clasificador.py` | Asigna categoría y calidad a cada registro y medición |
| `auditor/perfiles.py` | Perfiles propios: validar, guardar, importar |
| `auditor/proceso.py` | Une los pasos: auditar un archivo o un conjunto |
| `auditor/salidas.py` | Base SQLite, CSV, reporte y manifiesto |
| `auditor/consultas.py` | Consultas a la base, dictámenes y verificación |
| `auditor/exportar.py` | Dataset completo, depurado y modelo estrella |
| `auditor/informe.py` | Informe en HTML y PDF |
| `auditor/interfaz.py` | Ventana principal |
| `auditor/vista_resultados.py`, `vista_reglas.py`, `ventana_columnas.py` | Pantallas de resultados, reglas y columnas |
| `auditor/campos.py`, `estilo.py` | Campos con botón de ayuda y colores |

La ventana corre la auditoría en otro hilo para no congelarse, con barra de progreso.

## Seguridad

Los archivos de datos pueden venir de cualquier lado, por eso se tratan como no confiables.

| Riesgo | Medida |
|---|---|
| Modificar el original | Se abre en modo lectura; SHA-256 antes y después |
| Archivo enorme o "bomba" de Excel | Límites: 200 MB por archivo, 250 MB descomprimido, 2.000.000 de filas, 500 columnas |
| XML malicioso dentro de un Excel | defusedxml |
| Macros | No se ejecutan: solo se leen valores |
| Fórmulas en celdas (inyección en CSV) | En los CSV de salida se antepone un apóstrofo a las celdas que empiezan con `=`, `@`, `+` o `-` (salvo los números con signo) |
| Caracteres de control | Se limpian antes de mostrarlos o guardarlos |
| SQL | Consultas con parámetros; los nombres de tablas y columnas son fijos del código |
| Perfil importado de otra persona | Es JSON, no código. Se aceptan solo campos conocidos, con tipos y largos validados |
| Rutas alteradas en la base | Se valida que la carpeta esté dentro de `resultados_auditoria/` |
| Resultados modificados después | Manifiesto SHA-256 de cada auditoría y botón "Verificar integridad" |
| Escritura cortada a la mitad | Escritura atómica (archivo temporal y renombre) |
| Envío de datos a internet | La auditoría no usa red. Una prueba automática falla si lo intenta |

Revisión de dependencias con `pip-audit`: sin vulnerabilidades conocidas. Revisión con `bandit`: sin avisos graves.

Límites de seguridad:

- El hash prueba que el archivo no cambió durante la auditoría, no que fuera auténtico antes. Si la fuente publica un hash, conviene compararlo.
- Quien pueda modificar la base también podría rehacer el manifiesto. Guardar el hash del manifiesto en otro lugar reduce ese riesgo.
- El `.exe` portable no tiene firma digital; Windows puede advertir al abrirlo. Junto al `.zip` se publica su SHA-256.
- La licencia de cada dataset la declara quien lo carga. La app la registra, no la verifica.

## Seguridad en IoT

La telemetría de prueba reproduce problemas reales del simulador MQTT de la materia:

- **Mensajes duplicados:** el sensor publica en dos brokers y el receptor escucha ambos.
- **Replay:** un bloque de lecturas reenviado con fechas nuevas.
- **Marca temporal falsa:** fechas futuras o imposibles.
- **Mensaje truncado:** se corta en la transmisión.
- **Sensor no autenticado:** el `sensor_id` es texto libre; cualquiera puede publicar con ese nombre en un broker público.

El auditor detecta los cuatro primeros. El último no se puede detectar en los datos: se resuelve en el dispositivo y el broker (TLS, usuario y contraseña, tópicos privados).

## Diseño de la interfaz

- Fondo blanco y detalles en negro. El ámbar y el rojo se usan solo para el estado del dato.
- Cada campo tiene un botón **?** que explica qué poner y para qué sirve.
- Textos técnicos e impersonales.
- El color nunca es la única señal: siempre va con un texto o una forma.
- Pantalla de carga en tres pasos; se avisa por qué no se puede auditar todavía.

## Pruebas

```
uv run -m unittest discover pruebas
```

83 pruebas automáticas: lectura de formatos, cada control y categoría, perfiles, seguridad (archivos dañados, fórmulas, rutas, sin red), exportación, informe, interfaz y tono de los textos.

Pruebas adicionales:

| Prueba | Resultado |
|---|---|
| NASA POWER original | 729 aptos y 1 a revisar; hash sin cambios |
| 30 copias de NASA con errores sembrados (`pruebas/apoyo/sembrar_errores.py`) | 987 de 987 errores detectados |
| Telemetría con manipulaciones (`pruebas/apoyo/generar_demo.py`) | 9 de 9 manipulaciones detectadas |
| Captura real del simulador por WebSocket | 29 de 29 conformes |
| 300 archivos dañados al azar en 4 formatos y 60 `.xls` dañados | Ninguna caída |
| Python 3.11 con pandas 2.2 y Python 3.12 con pandas 3.1 | Correcto |

Los errores sembrados se crearon conociendo las reglas: no miden la eficacia ante un ataque real.
