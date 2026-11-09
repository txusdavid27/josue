# INFORME QA — JOSUÉ: comparación funcional preparada

**Objetivo:** implementar el ensayo solicitado de generación base/LoRA sobre los once enunciados sin referencias y verificación Docker con contratos existentes.

**Cambios realizados:** `src/josue/autopilot/functional_compare.py`, `tests/test_autopilot_functional_compare.py`, snapshot prompt-only y política/hashes en `experiments/proposals/nullability-functional-v1/`, y `NULLABILITY_FUNCTIONAL.md`. Sin cambios a módulos previos fijados por hash, datasets, benchmarks reservados, adaptadores o main.

**Validación:** `functional_compare check` real aprobado: once IDs, cero mensajes assistant en el archivo de generación, datos y pesos íntegros, comparación de pérdidas previa verificada. RAM libre más inactiva observada 6,106,841,088 bytes; sin carga del modelo. `PYTHONPATH=src .venv-training/bin/python -m unittest discover -s tests`: 303 pruebas aprobadas en 16.646 s, incluidas 18 nuevas. Incluyen generación simulada con solo mensajes permitidos, configuración fija, 22 verificaciones simuladas, conteos de mejoras/regresiones, extracción fallida, infraestructura separada, no ejecución de payload en host, compatibilidad con los once contratos reales, watchdogs, interrupción, no sobrescritura y limpieza de emergencia. La importación del trabajador verificador se probó con `.venv/bin/python -S` sin dependencias opcionales; `report` devuelve `not_started`. `git diff --check` aprobado. Persisten advertencias ResourceWarning de SQLite de la batería existente.

**Rendimiento:** generación y verificación nativas de este ensayo NO MEDIDO/NO VERIFICADO. El asistente no ejecutó modelos ni contenedores: el usuario ejecutará los comandos en su terminal. Tiempo conjunto máximo 600 s más limpieza de emergencia; generación RSS vigilado 4096 MiB, guía MLX 3072 MiB, verificador RSS 256 MiB, contenedor 256 MiB, salidas 16 MiB. Sin incremento de los techos anteriores.

**Independencia:** modelo, adaptador y dependencias existentes. Sin instalaciones, imágenes descargadas ni servicios externos. Docker local y Metal deben estar disponibles; no hay fallback a ejecución de candidatos en host. Las protecciones no se presentan como aislamiento absoluto.

**Economía:** gasto externo cero, electricidad NO MEDIDO. No se entrena ni se adquiere hardware.

**Aprendizaje:** este ensayo genera evidencia funcional; no actualiza pesos ni convierte validación en Teacher. La reducción de pérdida anterior de 0.772117 a 0.758003 sigue siendo una métrica distinta de los contratos. Mejora funcional actual NO VERIFICADO hasta terminar los 22 casos.

**Riesgos:** validación pequeña y conocida para desarrollo; no demuestra generalización. Límite de 512 tokens puede producir respuestas incompletas y se registra finish_reason. Extractores/contratos tienen alcance acotado y no garantizan resistencia a evasión adversarial. RSS y disco agregado son por muestreo; guía MLX no es cuota dura. Un cierre abrupto puede requerir limpieza por propiedad y revisión del ensayo conservado.

**Resultado:** APROBADO CON LIMITACIONES para implementación y mocks; generación/verificación nativa NO VERIFICADO. No se ha promocionado ningún adaptador.

**Siguiente acción recomendada:** el usuario abre Docker, cierra chats del modelo y ejecuta `functional_compare check && functional_compare run`, después `report`. Revisar aprobados, mejoras, regresiones, respuestas limitadas por longitud y cualquier fallo de infraestructura antes de decidir otro entrenamiento.
