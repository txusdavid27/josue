# INFORME QA — JOSUÉ: exportación SFT experimental

**Objetivo:** exportar el corpus candidato 56/56 a mensajes SFT con separación
train/valid reproducible, trazabilidad por fila y exclusión de ambos holdouts,
sin entrenar ni cargar modelos.

**Cambios realizados:** nuevo módulo `src/josue/autopilot/sft.py` con generación y
comprobación offline; nueva suite `tests/test_autopilot_sft.py`; manual
`docs/NULLABILITY_SFT.md`, README y este informe. Se creó la carpeta privada e
ignorada por Git `local_sft_nullability_v1/`, con `train.jsonl`, `valid.jsonl`,
`audit.jsonl`, `manifest.json` y `README.md`. Rama `feat/autopilot-v0.9`; main,
Teacher originales, propuestas, corpus, holdouts, modelos, adaptadores y resultados
anteriores permanecen intactos. No se modificó el preparador SFT anterior.

**Validación:** el generador comprobó la cadena del corpus y la ejecución
`ap-7a0c70448fea4e45b6ad44f8d4704df5`: 56 referencias aprobadas, progreso completo,
hashes concordantes de referencias/contratos/payloads y recibos de limpieza.
Se repitió la exclusión de ambos benchmarks. No se volvió a ejecutar Docker.
La exportación real pasó `python -m josue.autopilot.sft check --id nullability_v1`.

`.venv/bin/python -m unittest discover -s tests -q`: **179 pruebas aprobadas**, 12
nuevas. Cubren reproducibilidad independiente del orden de entrada, semilla y
estratificación, formato chat, preservación exacta de prompts/referencias, auditoría,
rechazo de duplicados, fuentes incompletas/alteradas, limpieza ausente, fuga de
holdouts, sobrescritura, symlinks, traversal y exportaciones parciales. La lógica
del exportador se prueba con journals sintéticos, sin hacer pasar esos resultados
por mediciones reales de modelos o Docker.

La primera ejecución completa detectó una dependencia intermitente de permisos del
SO en la prueba previa de repetición/reanudación. Esa prueba ahora usa un resultado
de worker determinista para comprobar exclusivamente journaling, repetición y no
sobrescritura. Se conservan las pruebas independientes con workers reales. La suite
final de 179 pruebas pasa; no se suprimieron errores de producción ni se alteró la
evidencia real para conseguirlo.

**Datos y evidencia:** 45 train y 11 valid, semilla 42. Train: 25 Python, 11 Java,
9 SQL. Valid: 6 Python, 3 Java, 2 SQL. Cuatro de los nuevos candidatos van a train y
dos a valid, con todos los estratos lenguaje/origen representados en ambos conjuntos.
Se rechazaron duplicados normalizados en el corpus; IDs, prompts y referencias
normalizados son disjuntos entre los dos splits. El manifiesto guarda los hashes,
y 56 registros de auditoría vinculan cada fila/índice al ejemplo y control fuente.

SHA-256 train:
`2e957e0ec1d2b780f0e341af5c1142a17706799561ec3083e959e0070b2de057`.
SHA-256 valid:
`aa45c8bfda3c887c158c4f3887e3b81a65730a7432098e7474df2be40fe2bf7d`.
SHA-256 auditoría:
`51133d22a191651de964bf424ecd4ada35973382fe2435cddd248cb841617558`.

**Rendimiento:** no se hizo comparación controlada de rendimiento: NO MEDIDO.
Tokenización, conteo de tokens, pérdida, inferencia, GPU y energía: NO MEDIDO.
No se truncaron ni modificaron ejemplos. Se comprobó estructura JSONL/messages y
su correspondencia exacta con referencias, no una ejecución MLX de entrenamiento.

**Independencia:** sin dependencias nuevas, shell, red, servicios externos,
instalaciones, descargas o llamadas Docker. Solo lectura de evidencia local y
creación exclusiva de archivos nuevos.

**Economía:** gasto externo 0 y presupuestos sin aumento. La exportación ocupa
120.135 bytes en cinco archivos; lecturas de datos/evidencia acotadas a 8 MiB.
La carpeta se creó con modo 0700 y `git check-ignore` confirma la regla existente
`local_sft_*/`. No se publicaron datos. Electricidad: NO MEDIDO.

**Aprendizaje:** se prepararon datos experimentales; no se modificaron pesos.
El manifiesto declara `training_authorized: false`, `training_performed: false` y
`model_loaded: false`. Los snapshots fuente conservan su estado original inmutable;
esta exportación es una etapa nueva autorizada solo como preparación. Los 50 Teacher
activos no fueron reemplazados y no se incorporó material reservado a SFT.

**Riesgos:** valid es una partición interna de solo 11 ejemplos, no una estimación
robusta de generalización. Guardas exactas normalizadas no prueban independencia
semántica universal. Hashes locales no son firmas frente a reescritura total.
No se comprobó tokenización/plantilla con un modelo real ni límites de secuencia de
un entrenamiento futuro. Las cotas de lectura no equivalen a cuota dura de RAM del
host; las limitaciones generales de Autopilot siguen documentadas.

**Resultado:** APROBADO para exportación experimental determinista, trazable y
comprobada. Entrenamiento e inferencia no ejecutados. Mejora del modelo: NO MEDIDA.

**Siguiente acción recomendada:** conservar esta versión y revisar en una etapa
separada tokenización, longitudes y configuración local antes de proponer cualquier
entrenamiento con recursos/presupuesto explícitos. No iniciar entrenamiento como
consecuencia automática de haber generado estos archivos.

Continuación: la [auditoría de tokenización](NULLABILITY_TOKEN_AUDIT.md) midió los
56 ejemplos sin modificar esta exportación. Sus métricas se conservan en un journal
nuevo; el manifiesto fuente permanece inmutable con su estado de preparación original.
