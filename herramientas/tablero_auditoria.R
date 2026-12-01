# Tablero de auditoría de sensores (R + Shiny)
#
# Lee el «Modelo para Power BI» exportado por el Auditor de sensores IoT (carpeta con
# hechos_mediciones.csv y las tablas dim_*) y compara datos crudos y depurados.
#
# Requisitos (una sola vez, con conexión a internet):
#   install.packages(c("shiny", "ggplot2", "dplyr"))
#
# Uso en RStudio: abrir este archivo, indicar la carpeta en CARPETA_MODELO y presionar «Run App».

library(shiny)
library(ggplot2)
library(dplyr)

# Carpeta del modelo exportado (ejemplo: "C:/Users/usuario/Desktop/auditoria_3_modelo_20261130_210000").
# Si se deja vacía, la aplicación solicita la carpeta al iniciar.
CARPETA_MODELO <- Sys.getenv("CARPETA_MODELO", "")

COLORES <- c(APTO = "#000000", REVISAR = "#b9770e", NO_APTO = "#a63a3a", SIN_DATOS = "#a3a3a3", SIN_EVALUAR = "#cfcfcf")
NOMBRES <- c(APTO = "Apto", REVISAR = "Requiere revisión", NO_APTO = "No apto", SIN_DATOS = "Sin datos", SIN_EVALUAR = "No evaluado")

# Mínimo y máximo que devuelven NA (y no Inf) cuando no hay datos.
minimo <- function(x) if (all(is.na(x))) NA_real_ else min(x, na.rm = TRUE)
maximo <- function(x) if (all(is.na(x))) NA_real_ else max(x, na.rm = TRUE)
promedio <- function(x) if (all(is.na(x))) NA_real_ else mean(x, na.rm = TRUE)

leer <- function(carpeta, archivo) {
  read.csv(file.path(carpeta, archivo), fileEncoding = "UTF-8-BOM", stringsAsFactors = FALSE, na.strings = c("", "NA"))
}

cargar_modelo <- function(carpeta) {
  hechos <- leer(carpeta, "hechos_mediciones.csv")
  hechos$fecha <- as.Date(hechos$fecha)
  hechos$aptitud_final <- factor(hechos$aptitud_final, levels = names(COLORES))
  list(
    hechos = hechos,
    sensores = leer(carpeta, "dim_sensores.csv"),
    variables = leer(carpeta, "dim_variables.csv"),
    categorias = leer(carpeta, "dim_categorias.csv"),
    auditoria = leer(carpeta, "auditoria.csv")
  )
}

if (!nzchar(CARPETA_MODELO) || !file.exists(file.path(CARPETA_MODELO, "hechos_mediciones.csv"))) {
  CARPETA_MODELO <- if (interactive()) choose.dir(caption = "Seleccionar la carpeta del modelo exportado") else NA
}
stopifnot("No se encontró hechos_mediciones.csv en la carpeta indicada" =
            !is.na(CARPETA_MODELO) && file.exists(file.path(CARPETA_MODELO, "hechos_mediciones.csv")))
modelo <- cargar_modelo(CARPETA_MODELO)
hechos <- modelo$hechos

# Variable inicial: la continua (con variación máxima definida) que tiene más mediciones aptas.
continuas <- modelo$variables$variable[modelo$variables$continua %in% 1]
candidatas <- if (length(continuas)) hechos[hechos$variable %in% continuas, ] else hechos
VARIABLE_INICIAL <- names(which.max(tapply(!is.na(candidatas$valor_validado), candidatas$variable, sum)))

# Corta la línea donde faltan lecturas: unir dos períodos lejanos con una recta inventaría datos.
tramos <- function(fecha) {
  pasos <- as.numeric(diff(fecha))
  habitual <- if (length(pasos)) stats::median(pasos[pasos > 0]) else 1
  cumsum(c(TRUE, pasos > 3 * habitual))
}

tema <- theme_minimal(base_size = 12) +
  theme(panel.grid.minor = element_blank(), plot.title = element_text(face = "bold"), legend.position = "bottom")

ui <- fluidPage(
  tags$head(tags$style(HTML("
    body { background: #ffffff; color: #1a1a1a; font-family: 'Segoe UI', Arial, sans-serif; }
    h2 { font-weight: 700; border-bottom: 3px solid #000; padding-bottom: 6px; }
    .indicador { border: 1px solid #dcdcdc; padding: 12px 16px; margin-bottom: 12px; }
    .indicador .valor { font-size: 26px; font-weight: 700; }
    .indicador .rotulo { color: #5f5f5f; font-size: 12px; }
    .nav-tabs > li.active > a { border-top: 3px solid #000; font-weight: 700; }
  "))),
  h2("Tablero de auditoría de sensores"),
  p(sprintf("Auditoría n.º %s · %s · Perfil: %s", modelo$auditoria$id_auditoria[1], modelo$auditoria$archivo[1], modelo$auditoria$perfil[1]),
    style = "color:#5f5f5f"),
  sidebarLayout(
    sidebarPanel(width = 3,
      selectInput("variable", "Variable", choices = sort(unique(hechos$variable)), selected = VARIABLE_INICIAL),
      checkboxGroupInput("sensores", "Sensores o estaciones", choices = sort(unique(hechos$id_sensor)),
                         selected = sort(unique(hechos$id_sensor))),
      dateRangeInput("periodo", "Período", start = min(hechos$fecha, na.rm = TRUE), end = max(hechos$fecha, na.rm = TRUE),
                     language = "es", separator = "a"),
      checkboxInput("imputado", "Mostrar valores imputados en la serie depurada", value = FALSE),
      helpText("Valor crudo: tal como lo registró la fuente. Valor depurado: solo mediciones aptas según la auditoría y los dictámenes.")
    ),
    mainPanel(width = 9,
      tabsetPanel(
        tabPanel("Resumen", br(), uiOutput("indicadores"), plotOutput("grafico_aptitud", height = 320)),
        tabPanel("Crudo y depurado", br(), plotOutput("grafico_series", height = 420), tableOutput("tabla_comparacion")),
        tabPanel("Calidad por variable", br(), plotOutput("grafico_variables", height = 520)),
        tabPanel("Hallazgos", br(), plotOutput("grafico_categorias", height = 320), tableOutput("tabla_hallazgos")),
        tabPanel("Estaciones", br(), plotOutput("grafico_estaciones", height = 420), tableOutput("tabla_estaciones"))
      )
    )
  )
)

server <- function(input, output, session) {
  filtrado <- reactive({
    hechos |>
      filter(variable == input$variable, id_sensor %in% input$sensores,
             is.na(fecha) | (fecha >= input$periodo[1] & fecha <= input$periodo[2]))
  })

  output$indicadores <- renderUI({
    d <- filtrado()
    medidas <- sum(!is.na(d$valor_numerico))
    aptas <- sum(!is.na(d$valor_validado))
    tarjeta <- function(valor, rotulo) column(3, div(class = "indicador", div(class = "valor", valor), div(class = "rotulo", rotulo)))
    fluidRow(
      tarjeta(format(nrow(d), big.mark = ".", decimal.mark = ","), "Registros de la variable"),
      tarjeta(sprintf("%.1f %%", 100 * aptas / max(1, medidas)), "Datos medidos conservados"),
      tarjeta(format(sum(d$aptitud_final == "SIN_DATOS", na.rm = TRUE), big.mark = ".", decimal.mark = ","), "Sin datos (no reportados)"),
      tarjeta(format(sum(d$aptitud_final %in% c("NO_APTO", "REVISAR"), na.rm = TRUE), big.mark = ".", decimal.mark = ","), "No aptos o en revisión")
    )
  })

  output$grafico_aptitud <- renderPlot({
    filtrado() |>
      count(id_sensor, aptitud_final) |>
      ggplot(aes(x = id_sensor, y = n, fill = aptitud_final)) +
      geom_col(position = "fill") +
      scale_fill_manual(values = COLORES, labels = NOMBRES, drop = FALSE, name = NULL) +
      scale_y_continuous(labels = function(x) paste0(round(100 * x), " %")) +
      coord_flip() + labs(title = "Aptitud de las mediciones", x = NULL, y = NULL) + tema
  })

  output$grafico_series <- renderPlot({
    d <- filtrado() |> filter(!is.na(fecha))
    columna <- if (input$imputado) "valor_imputado" else "valor_validado"
    largo <- bind_rows(
      transmute(d, fecha, id_sensor, serie = "Crudo", valor = valor_numerico),
      transmute(d, fecha, id_sensor, serie = "Depurado", valor = .data[[columna]])
    ) |> filter(!is.na(valor)) |> arrange(id_sensor, serie, fecha) |>
      group_by(id_sensor, serie) |> mutate(tramo = paste(serie, tramos(fecha))) |> ungroup()
    unidad <- modelo$variables$unidad[match(input$variable, modelo$variables$variable)]
    ggplot(largo, aes(x = fecha, y = valor, colour = serie, group = tramo)) +
      geom_line(linewidth = 0.35, alpha = 0.9) +
      facet_wrap(~ id_sensor, ncol = 1) +
      scale_colour_manual(values = c(Crudo = "#b0b0b0", Depurado = "#000000"), name = NULL) +
      labs(title = paste("Serie cruda y depurada:", input$variable), x = NULL, y = ifelse(is.na(unidad), NULL, unidad)) + tema
  })

  output$tabla_comparacion <- renderTable({
    filtrado() |>
      group_by(Sensor = id_sensor) |>
      summarise(`Promedio crudo` = promedio(valor_numerico), `Promedio depurado` = promedio(valor_validado),
                `Mínimo crudo` = minimo(valor_numerico), `Mínimo depurado` = minimo(valor_validado),
                `Máximo crudo` = maximo(valor_numerico), `Máximo depurado` = maximo(valor_validado),
                `Conservado (%)` = 100 * sum(!is.na(valor_validado)) / max(1, sum(!is.na(valor_numerico))), .groups = "drop") |>
      mutate(`Diferencia de promedios` = `Promedio crudo` - `Promedio depurado`)
  }, digits = 2)

  output$grafico_variables <- renderPlot({
    hechos |>
      filter(id_sensor %in% input$sensores) |>
      count(variable, aptitud_final) |>
      ggplot(aes(x = reorder(variable, n), y = n, fill = aptitud_final)) +
      geom_col(position = "fill") +
      scale_fill_manual(values = COLORES, labels = NOMBRES, drop = FALSE, name = NULL) +
      scale_y_continuous(labels = function(x) paste0(round(100 * x), " %")) +
      coord_flip() + labs(title = "Aptitud por variable", x = NULL, y = NULL) + tema
  })

  output$grafico_categorias <- renderPlot({
    filtrado() |>
      filter(!categoria_hallazgo %in% c("OK", "NO_EVALUADO")) |>
      count(denominacion_hallazgo) |>
      ggplot(aes(x = reorder(denominacion_hallazgo, n), y = n)) +
      geom_col(fill = "#000000", width = 0.6) + coord_flip() +
      labs(title = "Hallazgos de la variable seleccionada", x = NULL, y = "Mediciones") + tema
  })

  output$tabla_hallazgos <- renderTable({
    filtrado() |>
      filter(!categoria_hallazgo %in% c("OK", "NO_EVALUADO", "DATO_FALTANTE")) |>
      transmute(Fecha = format(fecha), Sensor = id_sensor, `Valor crudo` = valor_numerico, Hallazgo = denominacion_hallazgo,
                Dictamen = dictamen) |>
      head(200)
  }, digits = 2)

  output$grafico_estaciones <- renderPlot({
    s <- modelo$sensores |> filter(!is.na(latitud), !is.na(longitud))
    validate(need(nrow(s) > 0, "Las fichas de los sensores no incluyen coordenadas."))
    resumen <- hechos |> group_by(id_sensor) |>
      summarise(conservado = 100 * sum(!is.na(valor_validado)) / max(1, sum(!is.na(valor_numerico))), .groups = "drop")
    s <- left_join(s, resumen, by = "id_sensor")
    ggplot(s, aes(x = longitud, y = latitud)) +
      geom_point(aes(size = conservado), colour = "#000000") +
      geom_text(aes(label = ifelse(is.na(nombre), id_sensor, nombre)), vjust = -1.2, size = 3.6) +
      coord_quickmap() + scale_size_continuous(name = "% conservado", range = c(3, 9)) +
      labs(title = "Ubicación de las estaciones", x = "Longitud", y = "Latitud") + tema
  })

  output$tabla_estaciones <- renderTable(modelo$sensores, digits = 4)
}

shinyApp(ui, server)
