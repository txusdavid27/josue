# INFORME QA — JOSUÉ: reconciliación del ensayo funcional y carrera de salida

**Objetivo:** diagnosticar `RuntimeError: Cannot read process RAM` y aprovechar evidencia completa sin repetir inferencia ni contenedores.

**Cambios realizados:** el supervisor funcional ahora espera como máximo 50 ms para confirmar terminación si falla la lectura RSS. Si el proceso sigue vivo y la RAM no es observable, falla cerrado; si termina con código distinto de cero sigue fallando. Se conservaron fuente original y diff en `experiments/proposals/functional-rss-exit-race-v1/`, el pin original y el resumen fallido. Se añadió un pin de revisión 2 sin alterar generación, contratos o presupuestos. Nuevo `functional_recovery.py` audita archivos y escribe un recibo separado, nunca sustituye el resumen original. No se modificó el lector RSS compartido ni otros lanzadores históricos fijados por hashes.

**Validación:** el journal original sigue en estado `failed` y tiene SHA-256 `e924431837b308a2e2f09a249d4c6efe6db2c95dac19c21b46fe2f1b78f87fd1`. Sin embargo `verification.json` estaba completo y correcto: 22 checks, con limpieza verificada. Se comprobaron hashes de las respuestas, los 22 payloads Docker contra el código generado y contratos actuales, archivos efectivos de entrada, imágenes por ID, códigos de salida, conteos y ausencia final del contenedor propio. Se validaron inputs y snapshot original, usando la copia archivada del supervisor original. Se creó `local_autopilot/functional-nullability-smoke-v1/reconciled-62a9faf453984bdc8b672b04cbb510dc.json` con estado `verified_saved_evidence`; ninguna respuesta ni contenedor se ejecutó otra vez.

**Resultado funcional observado:** base 1/11, LoRA 2/11. Una mejora: `sql-candidate-null-06`. Cero regresiones en esta muestra, ambos pasan `sql-div-08`, nueve pares fallan. Ninguna respuesta terminó por límite de longitud. Esto es una mejora localizada en validación de desarrollo, no demuestra generalización ni equivalencia con asistentes de frontera; adaptador no promocionado.

**Rendimiento:** el ensayo original registró 76.297 s y RSS máximo muestreado 1,881,358,336 bytes. Son métricas del ensayo fallido a nivel supervisor, no de una ejecución repetida ni una medición absoluta de memoria unificada. El error es compatible con una carrera al finalizar el trabajador, pero no hay un código de salida final guardado que permita convertir retroactivamente el proceso original en éxito. El nuevo manejo se prueba con mocks; comportamiento de la corrección en una nueva ejecución nativa NO VERIFICADO.

**Independencia:** auditoría local, sin APIs, instalaciones ni modificación de datasets/adaptadores. La revisión no necesita Docker ni Metal disponibles.

**Pruebas ejecutadas:** ocho tests nuevos cubren salida confirmada tras fallo RSS, proceso vivo con RAM ilegible, salida no cero, payload alterado, evidencia incompleta, imagen/contrato/propiedad/código de salida incorrectos y fallo de infraestructura. `PYTHONPATH=src .venv-training/bin/python -m unittest discover -s tests`: 311 pruebas aprobadas en 14.124 s. Persisten advertencias ResourceWarning de conexiones SQLite de la batería existente. `git diff --check` aprobado.

**Economía:** cero nueva inferencia, cero contenedores nuevos, ningún presupuesto ampliado. Electricidad NO MEDIDO.

**Aprendizaje:** se conserva un fallo verificable del orquestador y su recuperación, sin actualizar pesos. Los fallos LoRA observados incluyen ausencia de guardas None en varios contratos Python y Java, validación de puertos, normalización de email y cálculo decimal. `java-div-10` falla compilación por `Collectors` no resuelto; revisar el alcance de imports del harness antes de atribuir ese caso únicamente a capacidad del modelo. No se corrigen contratos ni respuestas a posteriori para mejorar conteos.

**Riesgos:** la reconciliación verifica evidencia local consistente, no aporta una captura independiente de ejecución. Contratos y extractores tienen alcance limitado. El límite de 50 ms no convierte errores persistentes de observación en permiso para seguir sin vigilancia. Los watchdogs por muestreo mantienen sus limitaciones previas.

**Resultado:** APROBADO CON LIMITACIONES para la evidencia funcional reconciliada y tests de la corrección. Se conserva el fallo operacional original y no se promueve el adaptador.

**Siguiente acción recomendada:** revisar los nueve pares fallidos y el caso Java/imports antes de otro entrenamiento. Para consultar los conteos reconciliados: `.venv/bin/python -m josue.autopilot.functional_recovery report`. El `functional_compare report` original seguirá mostrando el fallo histórico; no repetir `run` sobre ese directorio.
