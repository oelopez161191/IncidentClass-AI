# Datos de IncidentClass AI

`incidents.csv` contiene 500 descripciones ficticias en español, 100 por categoría. Fueron redactadas para representar problemas de soporte técnico sin utilizar credenciales, datos personales ni registros institucionales. Las columnas son `descripcion`, `categoria` y `grupo`. Hay 20 grupos temáticos por categoría, con cinco descripciones por grupo. El entrenamiento reserva grupos completos para evaluación e informa la distribución que realmente obtuvo.

El validador comprueba categorías, descripciones, grupos y duplicados normalizados. Los duplicados con etiquetas o grupos contradictorios detienen el entrenamiento.

`manual_test_cases.csv` contiene 20 descripciones independientes, con casos claros, ambiguos y fuera de dominio. La columna `categoria_esperada` queda vacía cuando el texto no permite establecer una categoría de referencia. Estos casos no forman parte del entrenamiento ni de las métricas del conjunto reservado.

El vocabulario y el estilo de redacción representan las decisiones tomadas al crear este prototipo. Los resultados pueden variar con textos reales, regionalismos, jerga y descripciones ambiguas.

## Gravedad

`severity.csv` contiene 160 descripciones sintéticas distintas del conjunto de categorías. Cada una de las cinco categorías comprende ocho grupos de escenarios y cada grupo aporta un ejemplo por nivel de gravedad. Los niveles son 1 (crítica), 2 (alta), 3 (media) y 4 (baja). Se reservan dos grupos por categoría para evaluar y se evalúa también con las categorías predichas por el primer modelo.

La gravedad se rotuló según el impacto descrito, el alcance, el riesgo activo y la disponibilidad de una alternativa. Los incidentes reales pueden omitir estos datos o expresarlos de otra forma. La predicción se utiliza como sugerencia para confirmar la prioridad.
