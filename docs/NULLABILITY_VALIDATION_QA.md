# INFORME QA — JOSUÉ: evaluador de validación emparejada

**Objetivo:** entregar al usuario comandos reproducibles para comparar base y LoRA final sobre los mismos 11 ejemplos completos, sin entrenar.

**Cambios realizados:** `src/josue/autopilot/validation_compare.py`, `tests/test_autopilot_validation_compare.py`, `experiments/proposals/nullability-validation-v1/execution-pin.json` y documentación `NULLABILITY_VALIDATION.md`. Se conserva la rama experimental, las fuentes previas fijadas por hashes, los pesos base, adaptadores, datos y evidencia histórica. No se modifica la política general de auditoría.

**Validación:** comprobación previa real `ready`, once IDs extraídos del manifiesto de auditoría SFT y exportación íntegra, parche y hash del adaptador correctos. RAM libre más inactiva observada 3,295,084,544 bytes. Los 15 tests nuevos pasan con mocks: correspondencia y orden, pérdida ponderada, diferencias en ambas direcciones, tolerancia, pérdidas no finitas, truncación, máscara/tokens distintos, interrupción, no sobrescritura, watchdogs de RAM/tiempo/disco y detección de evidencia modificada. No se ejecutó inferencia MLX por el asistente. La ejecución nativa completa queda NO VERIFICADO hasta que el usuario ejecute `run`.

**Rendimiento:** tiempo, pérdida y memoria de la evaluación nativa NO MEDIDO. Se fijan techos de 600 s para ambos procesos secuenciales, RSS vigilado 4096 MiB por proceso, guía MLX 3072 MiB y salida 16 MiB. Ninguno supera el techo del ensayo anterior; no se solapan modelos en dos trabajadores.

**Batería general:** `.venv/bin/python -m unittest discover -s tests` ejecutó 285 tests, con un error por NumPy ausente en un test de voz ajeno a este cambio. Sin instalar paquetes, `PYTHONPATH=src .venv-training/bin/python -m unittest discover -s tests` aprobó los 285 tests en 18.336 s usando el NumPy existente. Persisten advertencias ResourceWarning de conexiones SQLite no cerradas. `git diff --check` aprobado; `validation_compare report` muestra `not_started`. No se modificó el módulo de voz para resolver la diferencia de entornos.

**Independencia:** dependencias y modelo locales existentes, sin instalaciones ni servicios comerciales. Offline explícito, sin afirmar una frontera absoluta de red o memoria.

**Economía:** gasto externo cero, electricidad NO MEDIDO. Sin entrenamiento ni adquisición de hardware.

**Aprendizaje:** evaluación sobre referencias conocidas con teacher forcing. No se cambian pesos ni se convierte material de evaluación en Teacher. Aún no se demuestra mejora de generación o contratos funcionales.

**Riesgos:** muestra pequeña de validación para desarrollo, sin prueba estadística ni test independiente final. RSS y almacenamiento agregado se observan por muestreo; guía MLX no es cuota dura. No se reintenta una ejecución parcialmente escrita; se conserva evidencia. La lectura del snapshot detecta cambios previos, sin pretender protección contra un usuario local que cambie archivos maliciosamente durante la ejecución.

**Resultado:** APROBADO CON LIMITACIONES para comprobación previa y supervisión/comparación probadas con mocks; evaluación MLX real NO VERIFICADO.

**Siguiente acción recomendada:** el usuario ejecuta `check && run`, después `report`. Revisar pérdida global y ejemplos con mayor pérdida; complementar después con generación y contratos antes de promocionar el adaptador o entrenar otra vez.
