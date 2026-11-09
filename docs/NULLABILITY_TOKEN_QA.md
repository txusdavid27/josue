# INFORME QA — JOSUÉ: tokenización y propuesta de configuración

**Objetivo:** medir longitudes reales, plantilla chat y cortes a 512 tokens de la
exportación SFT, sin cargar pesos ni entrenar, y preparar una propuesta revisable.

**Cambios realizados:** `src/josue/autopilot/token_audit.py`; tarea explícita
`audit-tokens --export ID` en CLI, worker y supervisor. El supervisor usa únicamente
el intérprete local existente con dependencias, flags offline y límites originales.
El ID de exportación se congela en la configuración del run para la reanudación.
Se separan los diagnósticos de bibliotecas del JSON estructurado, conservando su
archivo/hash y espacio presupuestado. Nuevo test suite, manual y README.
Propuesta nueva `experiments/proposals/nullability-training-plan-v1/`, no ejecutable.
Rama `feat/autopilot-v0.9`, sin modificar main, datos SFT, corpus, Teacher, holdouts,
modelos, adaptadores, dependencias o presupuestos.

**Validación:** ejecución real `ap-61314b79f91b4cdba1e34507f04c5667`, UTC
`2026-10-28T17:16:50.810821+00:00`, audit-tokens OK. Los 56 ejemplos conservan
contenido, prefijo de respuesta y round-trip exactos. Estado final sin imports de
mlx, mlx_lm, torch, tensorflow o flax. Se usó AutoTokenizer rápido local con
trust_remote_code=false y local_files_only=true; no se invocó un cargador de pesos.

Mínimo 70, media 147,18, p95 por rango más cercano 232, máximo **325 tokens**.
Train: máximo 317; valid: máximo 325. A **512**, cero ejemplos excedidos y cero
respuestas/EOS cortados. A **256**, dos cortes de respuesta: java-refactor-03
(train, 317) y java-refactor-01 (valid, 325), perdiendo 59 y 67 tokens de contenido.
El límite de 512 cubre esta exportación sin ampliación.

`.venv/bin/python -m unittest discover -s tests -q`: **191 pruebas aprobadas**, 12
nuevas. Cubren bordes de truncamiento, EOS, contenido de respuesta, prefijo,
round-trip, tokens de control embebidos, métricas, carga offline, intérprete fijo,
fallo sin entorno instalado, backend de pesos inesperado y separación de logs/JSON.
Los tests con tokenizador simulado no sustituyen las mediciones reales anteriores.
Continúan ResourceWarning de SQLite del componente anterior, sin fallo de la suite.
La comprobación SFT sigue pasando y `git diff --check` pasa.

**Fallos conservados:** el intento anterior `ap-c0967c0df95c4e25b66fb6734602ef19`
se registró como fallido porque una advertencia de transformers se mezcló con la
salida JSON. No se reparó ni borró ese registro. La separación de diagnósticos
corrigió el protocolo; el nuevo intento completo pasa. Su diagnóstico de 136 bytes
permanece íntegro y enlazado por hash, sin ocultar advertencias.

**Rendimiento:** 4,996 s y 180,27 MiB de RSS máximo muestreado del worker, dentro de
60 s y 256 MiB originales. No son cuotas duras integrales del host ni memoria de
entrenamiento. Inferencia, GPU, energía, pérdida y ajuste de entrenamiento: NO MEDIDO.

**Independencia:** biblioteca tokenizer ya instalada, CPU local, sin descargas,
servicios, telemetría HF, instalación o ejecución de código remoto. Se guardan
hashes de cinco artefactos locales, plantilla, exportación y fuentes MLX instaladas.
Versiones: transformers 5.19.0, tokenizers 0.23.3, Jinja 3.1.6, mlx-lm 0.32.0.
No se importó el motor MLX para inspeccionar datasets/trainer/lora.

**Economía:** gasto externo 0 y presupuestos sin aumento. Se preservan los límites
externos de tiempo/RSS del worker y CPU/tamaño de archivo POSIX. Validación de
procedencia y lectura de tokenizer/SFT tienen cotas de datos separadas; no se afirma
una cota acumulativa única de todas las lecturas. Electricidad: NO MEDIDO.

**Aprendizaje:** no hubo pesos, inferencia o entrenamiento. La propuesta retiene
512, batch 1, cuatro capas, rank 8, LR 1e-5, mask_prompt y checkpointing como candidatos
de continuidad, no como hiperparámetros óptimos o ajuste de memoria comprobado.
No se copió train=true del adaptador histórico. Iteraciones y salida de adaptador
quedan sin definir; train=false y training_authorized=false.

**Riesgos:** tokenizer_config declara 131072 frente a 32768 del modelo; no se
certifica contexto extendido ni ajuste al hardware. Los tokens cortados se calculan
por índices, no equivalen a ejecutar/verificar cada prefijo de código. La inspección
estática del loss MLX detectó un posible borde de padding: steps<=length admite el
primer índice de padding para una secuencia de 325 tokens rellenada a 353. Esa
aritmética no ejecuta MLX ni demuestra causalidad de regresiones; queda pendiente
una verificación aislada antes de entrenar. No se modificó la dependencia.
La tokenización correcta no certifica el loss, la memoria o la mejora del modelo.

**Resultado:** APROBADO para auditoría local de tokenización y cobertura de 512
tokens de esta versión SFT. Propuesta preparada, no ejecutable. Entrenamiento,
recursos de entrenamiento y revisión dinámica de padding/loss: PENDIENTE.

**Siguiente acción recomendada:** verificar aisladamente la máscara/padding de la
versión instalada y definir un presupuesto de entrenamiento explícito antes de
solicitar ejecutar un experimento. Mantener 512 para estos datos; no ampliar
contexto como supuesta corrección de una regresión sin evidencia.

Continuación: la [revisión aislada de padding](MLX_PADDING_REVIEW.md) reprodujo
el desfase con el código instalado y NumPy. La comprobación MLX nativa sigue pendiente
por el acceso a Metal; véase [QA de padding](MLX_PADDING_QA.md).
