# INFORME QA — JOSUÉ Autopilot v0.9

Este informe conserva la primera implementación. Continuación y estado vigente:
[QA del backend Docker](AUTOPILOT_QA_SANDBOX.md).

**Objetivo:** establecer un primer orquestador local verificable, sin entrenamiento,
con auditoría reproducible y trazabilidad de la evidencia experimental.

**Cambios realizados:** paquete `src/josue/autopilot/` (CLI, política, tareas,
worker y supervisor), `config/autopilot-policy.json`, `tests/test_autopilot.py`,
manual `docs/AUTOPILOT.md`, README y exclusión de journals privados en `.gitignore`.
Rama `feat/autopilot-v0.9`. No se modificó main, los verificadores anteriores,
benchmarks, Teacher, modelos, adaptadores ni resultados previos. Se preservaron
los archivos sin seguimiento que ya existían.

**Validación:** ` .venv/bin/python -m unittest discover -s tests -q`: 103 pruebas
aprobadas (80 existentes + 23 nuevas). Workers reales e integración offline sin
Docker/MLX; fallos inyectados para supervisión de RAM, tiempo, monitor e interrupción.
`audit`, `run`, `evaluate`, `report` ejecutados sobre el repositorio real.
`audit`: 50 Teacher, sin solapamiento exacto detectado con los dos holdouts.
`run`: dos auditorías correctas, parada `repeated_result`.
`evaluate`: v1 retry 3/6 y v2 2/6 tanto para base como LoRA; en v2, una mejora y
una regresión. Un intento v1 anterior tiene verificaciones no ejecutadas: se
registra como fallido, sin contaminar las comparaciones válidas. No se ejecutaron
contratos nuevos. Las pruebas existentes emiten ResourceWarning por conexiones
SQLite sin cerrar; no se alteró ese componente.

**Errores conservados:** los dos primeros intentos de supervisión usaron `/bin/ps`,
rechazado por el entorno. Permanecen en el journal; la implementación usa ahora
libproc y las ejecuciones posteriores pasan. Las pruebas iniciales descubrieron
una normalización de `/var` frente a `/private/var` en macOS; se corrigió y volvió
a ejecutar la suite completa.

**Rendimiento:** auditorías reales finales ~0,05 segundos por worker. Comparación
de rendimiento antes/después: NO MEDIDO. No se midieron inferencia, GPU ni energía.
El RSS se registra por muestreo; no equivale a pico exacto ni cuota dura del kernel.

**Independencia:** ninguna dependencia nueva; núcleo offline con biblioteca
estándar. Sin servicios externos, publicaciones ni instalaciones.

**Economía:** gasto externo 0; cotas predeterminadas de 60 segundos, 2 ciclos,
256 MiB RSS del worker por watchdog, 16 MiB de journals y 8 MiB de entradas.
Costo eléctrico/hardware incremental: NO MEDIDO. Sin entrenamiento ni descargas.

**Aprendizaje:** se registran procedimientos y evidencia; no se actualizaron pesos
ni se incorporó material reservado a Teacher. No se afirma mejora del modelo.

**Riesgos:** la RAM se supervisa por muestreo y no abarca el controlador; cuotas
hostiles duras, inferencia MLX nueva, supervisión Docker y trazabilidad completa de
las configuraciones antiguas siguen pendientes. La separación de datos usa IDs y
prompts exactos, no detección semántica. Docker no se considera seguridad absoluta.
No se afirma cumplimiento completo de los criterios de v0.9 para cargas hostiles.

**Resultado:** APROBADO CON LIMITACIONES para auditoría, análisis de evidencia
histórica y orquestación determinista. Autopilot completo con verificación nueva de
código/modelos y límites duros integrales: NO VERIFICADO / PENDIENTE.

**Siguiente acción recomendada:** integrar un backend de ejecución aislada que
supervise y limpie procesos y contenedores completos, aplique cuotas duras y pruebe
operación offline antes de habilitar inferencias o contratos nuevos. Después,
investigar la regresión v2; la evidencia actual no justifica promover el LoRA.
