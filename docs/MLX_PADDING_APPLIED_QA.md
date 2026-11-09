# INFORME QA — JOSUÉ: corrección local instalada

**Objetivo:** aplicar la corrección solicitada de máscara y una guarda de supervisión
vacía, con reversibilidad y pruebas, antes de considerar entrenamiento posterior.

**Cambios realizados:** `mlx_patch.py` aplica/comprueba exactamente dos cambios de
una fuente MLX fijada por hash; backup original e intención previos al reemplazo
atómico, recibo posterior. Se modificó únicamente el trainer.py de `.venv-training`,
sin instalar/actualizar paquetes. `training_fix_audit.py` comprueba el código instalado
corregido y mantiene el baseline anterior como control solo en memoria.
`padding_audit.py` admite ambas fuentes de forma verificada; CLI muestra la corrección
instalada sin confundirla con un candidato. Nuevos tests, documentación y exclusión
de backups locales en Git. Diff aplicado en una propuesta nueva, sin sobrescribir
la propuesta de una línea anterior. Rama `feat/autopilot-v0.9`; main y datos intactos.

**Validación:** 209 pruebas automatizadas aprobadas, ocho nuevas para transacción,
preservación, repetición idempotente, guardas, drift de código, backups incompletos,
suplantación por symlink y alteración de evidencias. El SFT check 45/11 pasa y
`git diff --check` pasa. Persisten ResourceWarning de SQLite anteriores, sin fallar
la suite. No se ejecutaron pruebas con pesos de un modelo.

Auditoría `ap-6e34a9342d1e4fa68870c999f41b28a8`: nueve escenarios de las funciones
instaladas corregidas y arrays NumPy. Todos los casos válidos coinciden con el
oráculo, cero padding extra, y el caso sin supervisión es rechazado antes del loss.
325 tokens: 116 targets correctos, no los 117 del baseline. Backup original y fuente
actual coinciden con los hashes registrados. No se reinstaló el bug para compararlo.
La prueba nativa sigue NO VERIFICADA por el bloqueo de Metal; el error se conserva
con native_mlx_verified=false. No se afirma que una prueba NumPy sustituya MLX real.

**Rendimiento:** auditoría posterior ~0,776 s. Entrenamiento, GPU, memoria de carga
del modelo, energía y mejora de rendimiento: NO MEDIDO.

**Independencia:** corrección local y versionada; sin red, servicios externos,
descargas o instalaciones. El código compilado está limitado a las definiciones de
la fuente original fijada o su derivación exacta de dos cambios, nunca a instrucciones
de modelos/logs/datasets. La corrección se aplicó por instrucción del usuario, no
por una autorización interpretada de un archivo.

**Economía:** gasto externo 0 y presupuestos sin aumento. Auditorías conservan los
límites actuales; no se solicitó ni habilitó un presupuesto para pesos o entrenamiento.
Electricidad: NO MEDIDO.

**Aprendizaje:** código de preparación/pérdida corregido, no aprendizaje neuronal.
Sin pesos cargados, gradientes, optimizadores o adaptadores nuevos. El entrenamiento
permanece sin iniciar y las propuestas previas siguen sin autorizarlo.

**Riesgos:** falta confirmar ejecución nativa desde una terminal con Metal disponible.
Los procesos ya abiertos pueden conservar funciones anteriores; usar procesos nuevos.
Una actualización/reinstalación del paquete puede sustituir la corrección y debe
detectarse con check. La guarda evita división cero en los lotes del iterador; no
convierte invocaciones directas inválidas del loss en ejemplos entrenables. No se
atribuye la regresión histórica al bug. Continúan límites host/RSS por muestreo y
presupuesto de entrenamiento sin definir.

**Resultado:** APROBADO CON LIMITACIONES para corrección aplicada, copia/restaurabilidad,
pruebas y conformance NumPy de la fuente real. MLX nativo y entrenamiento: PENDIENTE.

**Siguiente acción recomendada:** comprobar audit-padding desde la terminal del
usuario y exigir corrección instalada + máscara/guarda correctas + MLX nativo True.
Después revisar y autorizar un experimento de entrenamiento pequeño con límites y
salida nueva. No cargar el modelo bajo los 256 MiB actuales ni aumentar esa política
de forma automática.
