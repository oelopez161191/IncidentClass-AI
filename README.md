# IncidentClass AI

Proyecto académico de Inteligencia Artificial de la Universidad Salvadoreña Alberto Masferrer. Clasifica descripciones de soporte técnico en **Redes, Software, Hardware, Seguridad y Base de datos** para apoyar su categorización inicial.

Es un sistema especializado de aprendizaje supervisado. Scikit-learn representa el texto con TF-IDF y estima las probabilidades mediante regresión logística. El modelo se ajusta a ejemplos etiquetados. La aplicación funciona en el equipo local con Streamlit.

## Instalación en Windows

Desde la raíz del proyecto, con Python 3.12 disponible como `python` en PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.train
.\.venv\Scripts\python.exe -m src.train_severity
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Abre `http://127.0.0.1:8501`. La instalación descarga las dependencias. El entrenamiento y la aplicación pueden ejecutarse sin conexión una vez instaladas. Si el puerto está ocupado, usa `--server.port 8502` en el último comando y abre el nuevo puerto. El entorno se verificó con Python 3.12.6.

## Arquitectura

- `src/dataset.py` lee y valida el CSV y separa los ejemplos.
- `src/train.py` construye y ajusta el pipeline de TF-IDF y regresión logística. Publica el modelo local y los informes.
- `src/evaluation.py` calcula las métricas, genera los informes y guarda la matriz de confusión.
- `src/classifier.py` valida el texto y recibe una dependencia de predicción con probabilidades. Se puede probar sin Streamlit ni entrenamiento.
- `app.py` presenta las predicciones y los resultados de evaluación. Carga el artefacto en caché y vuelve a cargarlo al detectar un cambio de archivo.

```mermaid
flowchart LR
    A[CSV sintético] --> B[Validación y separación por grupos]
    B --> C[Entrenamiento TF-IDF y regresión logística]
    B --> D[Evaluación con grupos reservados]
    C --> D
    C --> E[Modelo local]
    D --> F[Reportes]
    E --> G[Servicio de inferencia]
    G --> H[Streamlit]
    F --> H
```

## Datos y evaluación

El CSV contiene 500 ejemplos sintéticos, 100 por categoría. La división se realiza por grupos temáticos con semilla 42. Los unigramas y bigramas se ajustan con los datos de entrenamiento. La evaluación usa la partición reservada. Consulta [el origen de los datos](data/README.md).

La ejecución inicial usó 400 ejemplos para entrenamiento y 100 para evaluación, con 80 y 20 por categoría respectivamente. Alcanzó **73,00 % de exactitud** y **0,7221 de F1 macro** en la partición reservada.

En la comprobación manual, el modelo acertó los 15 casos claros y solicitó revisión en los 20 casos, incluidos los ambiguos y fuera de dominio. El umbral se conservó en 60 %. Los resultados están en `reports/manual_predictions.csv` en la entrega local inicial.

El comando de entrenamiento genera `models/incident_classifier.joblib` y los siguientes archivos en `reports/`:

| Archivo | Contenido |
| --- | --- |
| `metrics.json` | Esquema 1. Fecha UTC, semilla, procedencia, divisiones y distribuciones por categoría, versiones de Python y Scikit-learn, hiperparámetros, huellas SHA-256, exactitud, F1 macro, métricas por categoría y matriz de confusión. |
| `classification_report.txt` | Informe legible con precisión, exhaustividad, F1 y soporte. |
| `confusion_matrix.png` | Matriz con categorías reales en filas y predichas en columnas. |
| `test_predictions.csv` | Resultados por descripción de la partición reservada. |

Para cambiar la ruta de datos, el modelo, la carpeta de reportes o la semilla, consulta `python -m src.train --help`. Para que la interfaz vea los resultados, usa las rutas predeterminadas. Git excluye los artefactos generados. Vuelve a ejecutar el entrenamiento después de clonar el proyecto.

## Seguridad y límites

La aplicación escucha en la interfaz local, mantiene las protecciones CORS y XSRF de Streamlit, y desactiva sus estadísticas de uso. Acepta entre 10 y 3.000 caracteres. El clasificador independiente no guarda ni registra las descripciones introducidas. Al crear un ticket, su descripción se guarda en MySQL. Introduce únicamente ejemplos ficticios. La interfaz usa el archivo Joblib local generado por el entrenamiento. Joblib deserializa código, por lo que debes conservar el control del archivo y regenerarlo desde el código del proyecto si su procedencia es incierta.

El umbral del 60 % solicita revisión manual cuando la probabilidad máxima es inferior a ese valor. Las probabilidades son estimaciones, y el modelo asigna alguna de las cinco categorías incluso a textos fuera de dominio. Los resultados con datos sintéticos no acreditan rendimiento en incidentes reales.

## Modelo de gravedad

El modelo de categorías analiza primero la descripción. Un segundo modelo de regresión logística combina el texto con la categoría resultante para sugerir gravedad **crítica**, **alta**, **media** o **baja**. Se entrenó con 120 incidentes sintéticos y se evaluó con 40 de grupos reservados. Con la categoría predicha, acertó 37 de 40 casos (92,5 % de exactitud y 0,925 de F1 macro). El modelo de categorías acertó 20 de 40 categorías en ese conjunto. Estas cifras corresponden al conjunto sintético, cuyo lenguaje explicita el impacto del incidente.

El clasificador muestra la sugerencia. En Tickets, selecciona **Analizar incidente** y después confirma o cambia la **Prioridad del ticket**. La cola usa la prioridad confirmada y el historial registra tanto esa decisión como la sugerencia de IA. Si el modelo de gravedad aún no se ha entrenado, puedes elegir la prioridad directamente después de la clasificación.

Vuelve a ejecutar `python -m src.train_severity` después de regenerar el modelo de categorías para actualizar la evaluación de ambos en conjunto. La salida local queda en `models/severity_classifier.joblib`, `reports/severity_metrics.json` y `reports/severity_predictions.csv`.

## Tickets en MySQL

Con MySQL accesible en `127.0.0.1:3306` y las dependencias instaladas, configura la base una sola vez desde la raíz del proyecto:

```powershell
.\.venv\Scripts\python.exe -m src.setup_tickets
```

El comando solicita la contraseña local de `root` con entrada oculta. Crea la base `incidentclass_ai`, la tabla `tickets` y la cuenta local `incidentclass_tickets`. La aplicación usa esta cuenta con permisos para leer tickets, crearlos y actualizar su estado. Su contraseña generada queda en `.streamlit/secrets.toml`, excluido de Git.

Para habilitar los dos perfiles, aplica la migración de acceso y registra las cuentas con correo `@empresa.com`:

```powershell
.\.venv\Scripts\python.exe -m src.setup_ticket_access --role soporte
.\.venv\Scripts\python.exe -m src.setup_ticket_access --role usuario
```

Cada comando aplica los cambios de esquema pendientes y solicita el correo y una contraseña de 12 a 128 caracteres. Para una instalación de demostración, la opción `--demo-output` crea un acceso por perfil y entrega las claves generadas en un archivo local nuevo. Elige una ruta fuera del repositorio. MySQL guarda hashes scrypt con sal, bloquea temporalmente los intentos repetidos y nunca recibe la contraseña de una cuenta de tickets en texto plano. La sesión de Streamlit expira tras 30 minutos de inactividad.

En Streamlit abre **Tickets**. La persona que reporta el incidente elige la prioridad según su impacto. La aplicación asigna la cola de atención, clasifica el texto con el modelo local y guarda el ticket. Si la probabilidad es inferior al 60 %, va a revisión manual con la misma prioridad.

| Prioridad | Cola |
| --- | --- |
| Crítica | Atención inmediata |
| Alta | Atención prioritaria |
| Media | Atención regular |
| Baja | Atención programada |

El formulario de acceso solicita el correo corporativo y la contraseña. El perfil de la cuenta registrado en MySQL determina qué vista se abre.

Los **usuarios** crean tickets y consultan exclusivamente los suyos. **Soporte** ve la bandeja completa, incluidos los tickets anteriores a la incorporación de cuentas. La bandeja muestra primero la prioridad más alta y, a igual prioridad, el ticket más antiguo.

Un ticket abre en estado **Abierto**, avanza a **En curso** y después a **Resuelto**. Soporte puede reabrirlo y reasignarlo a otra área. La reasignación conserva la prioridad, la categoría sugerida y la probabilidad del modelo. MySQL guarda quién hizo la última reasignación y cuándo.

### Administración e historial

Para una instalación nueva, crea primero una cuenta de soporte y ejecuta:

```powershell
.\.venv\Scripts\python.exe -m src.setup_ticket_beta
```

La migración conserva los tickets y sus asignaciones, inicia el historial de tickets anteriores con el estado conocido y habilita **Administración** para la primera cuenta de soporte activa. Si el historial anterior no existía, la pantalla muestra el registro de incorporación.

- **Cuentas.** La cuenta administradora puede crear cuentas de usuario o soporte, desactivarlas, reactivarlas y emitir contraseñas temporales. Las contraseñas temporales se muestran al generarse y exigen un cambio en el primer acceso. Desactivar una cuenta o restablecer su contraseña invalida las sesiones anteriores.
- **Categorías.** El catálogo de áreas está separado en `ticket_categories` y el ticket referencia su categoría asignada mediante una clave foránea. Las categorías se pueden crear, renombrar y desactivar. La clasificación usa las cinco clases del modelo. Si el área asociada está inactiva, el ticket nuevo se dirige a revisión. Los tickets existentes conservan su referencia, aunque se desactive el área.
- **Historial.** La creación, los cambios de estado, las reasignaciones y los comentarios se registran en `ticket_history`. El solicitante puede ver y comentar únicamente sus propios tickets. Soporte puede responder desde la bandeja.
