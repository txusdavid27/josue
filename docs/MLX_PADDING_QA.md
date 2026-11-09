# INFORME QA — JOSUÉ: revisión de máscara y padding

Actualización: por petición del usuario se aplicó una corrección local reversible
de máscara y supervisión vacía. Véase [estado aplicado](MLX_PADDING_APPLIED.md)
y [QA](MLX_PADDING_APPLIED_QA.md). Las menciones siguientes a parche no aplicado
describen la etapa anterior. La prueba nativa y el entrenamiento siguen pendientes.

**Objetivo:** verificar el posible desfase de máscara con casos mínimos sin pesos
ni entrenamiento, y producir una corrección revisable sin modificar dependencias.

**Cambios realizados:** nuevo módulo `padding_audit.py`, tarea `audit-padding` en
CLI/worker/supervisor, diez tests de guardas/oráculo, documentación y propuesta
`experiments/proposals/mlx-padding-boundary-v1/`. Solo se compilan dos definiciones
de la dependencia conocida tras comprobar el SHA-256 fijado en código. La variante
candidata es una copia en memoria con un único cambio `<=` a `<`.
Rama `feat/autopilot-v0.9`; main, dependencia, datos, adaptadores y resultados
anteriores intactos. No se instala, actualiza o parchea MLX automáticamente.

**Validación:** 201 pruebas automatizadas aprobadas, diez nuevas. Se verifican
índices de targets con/sin padding y máscara, límites inválidos, hash de código,
mutación exacta/no ambigua y registro que no oculta que el backend es un fallback.
Persisten ResourceWarning de SQLite anteriores, sin fallo de la suite.

La ejecución `ap-d4bb074dc77a438f9d199935cb474f3c` comprobó nueve escenarios con
las funciones instaladas y arrays NumPy de CPU. Cinco escenarios incluyen targets
de padding indebidamente. El candidato coincide con un oráculo independiente de
índices y pérdida en todos los casos que tienen supervisión. Para el caso de 325
tokens: 117 targets originales frente a 116 esperados/candidatos. La división sin
supervisión se registra como indefinida, no como un loss aprobado.

La prueba MLX nativa `ap-e3df1292a7514f99b6a6a077bf3c1a90` falló al inicializar
Metal. Se preservó. El fallback informa native_mlx_verified=false y conserva el
error original; MLX nativo queda **NO VERIFICADO**. El intento intermedio
`ap-5b4edca6ca374d77834b62acb3cd5f97` detectó un import interno NumPy que requería
un builtin adicional; se ajustó la lista numérica permitida, sin habilitar ejecución
de código arbitrario. No se borraron o reescribieron resultados fallidos.

Se comprobó SHA-256 de trainer antes/después de preparar el parche: idéntico.
La comprobación SFT sigue pasando. git diff --check pasa.

**Rendimiento:** la ejecución NumPy completa tardó ~0,701 s y el RSS máximo
muestreado del worker fue ~44,73 MiB, bajo los límites originales. Rendimiento,
loss o memoria de un modelo real: NO MEDIDO. El único loss evaluado es sintético,
con logits constantes de ocho clases; no es inferencia neuronal.

**Independencia:** NumPy/MLX ya instalados; sin red, dependencias nuevas, descargas
ni servicios externos. Las funciones extraídas no importan ni ejecutan trainer/model
completos. El hash de fuente es una lista de código permitido, no autorización leída
de archivos o logs. Los casos y parámetros son fijos, no propuestos por un modelo.

**Economía:** gasto externo 0 y presupuestos sin aumento. CPU/RSS/archivo bajo la
supervisión existente; no se solicitó acceso adicional a Metal. Electricidad NO MEDIDA.

**Aprendizaje:** ninguna actualización de pesos, gradientes, optimizer o loop de
entrenamiento. Se preparó un parche candidato y evidencia diagnóstica. La propuesta
anterior continúa deshabilitada para entrenamiento; no se aplicó ninguna corrección
al trainer instalado ni se exportó un adaptador nuevo.

**Riesgos:** el adaptador NumPy confirma la aritmética del código fijado, no todos
los detalles del motor MLX. Falta ejecutar la ruta nativa desde la terminal del
usuario, revisar el tratamiento de batches sin targets y decidir cómo integrar el
cambio de forma versionada. No se atribuye el empate/regresión histórica al bug ni
se promete que corregirlo mejore Qwen. Persisten limitaciones de cuota host y
watchdog por muestreo ya documentadas.

**Resultado:** APROBADO CON LIMITACIONES para reproducción CPU/NumPy y propuesta
de corrección del desfase. Comprobación MLX nativa, aplicación del cambio y
entrenamiento: PENDIENTE. Dependencia instalada sin cambios.

**Siguiente acción recomendada:** ejecutar audit-padding desde una terminal con
Metal disponible y confirmar native_mlx_verified=true. Después revisar integración
versionada y guardas de supervisión vacía antes de solicitar entrenar con presupuestos
explícitos. No aplicar el parche ni iniciar entrenamiento de forma automática.
