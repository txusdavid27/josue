# INFORME QA — JOSUÉ: validación real de casos de nulabilidad

**Objetivo:** comprobar referencias, sensibilidad de contratos y limpieza reales
del conjunto independiente None/NULL antes de proponer cualquier material Teacher.
La ejecución fue iniciada por el usuario desde su terminal; esta revisión comprobó
sus artefactos locales, sin repetir la ejecución Docker.

**Cambios realizados:** este informe y enlaces de estado en la documentación.
Sin cambios de código, políticas, datasets, benchmarks, modelos o adaptadores.
Se conserva la rama `feat/autopilot-v0.9`; main permanece sin modificar.

**Validación:** ejecución `ap-ebcc3277783948a4839e7612cb2b8a02`, timestamp UTC
`2026-10-28T03:20:02.939078+00:00` (27 de octubre en Colombia).
Resultado **verify-dev: ok**: seis referencias aprobadas y doce mutantes rechazados,
18 controles completos, sin errores de infraestructura. Para cada control se
comprobó también la concordancia de `expected_passed`, `expectation_met`, estado y
booleano observado, no solo los contadores del resumen.

Se recalcularon y coincidieron hashes de implementación, resultado canónico,
dataset, seis archivos de exclusión, las 18 fuentes, todos los inputs retenidos
y contratos. Cada control tiene recibo de eliminación; la comprobación independiente
final del controlador registra el contenedor como `absent`. El reporte de esta
ejecución no muestra limpieza pendiente ni intentos incompletos. Esto acredita los
recibos persistidos de esa ejecución, no es una nueva consulta al daemon actual.
Los fallos y bloqueos históricos permanecen conservados y no invalidan esta prueba.

La suite de 141 pruebas aprobadas es el antecedente de la versión ejecutada; no
se volvió a ejecutar porque esta revisión solo añade documentación y verifica hashes.
`git diff --check` pasa. Dataset certificado por hash:
`1f1095f64a4b26753cb35ed074c33c33b111216f085daae1f2bc4712d5d3c791`.

**Rendimiento:** 6,746 s para los 18 controles. RSS máximo muestreado del worker:
19,77 MiB; no representa el consumo total de Docker/VM ni un pico exacto. Inferencia,
GPU, energía y comparación controlada de rendimiento: NO MEDIDO.

**Independencia:** ejecución local mediante el backend existente, imagen cacheada
identificada por hash, sin red del contenedor ni nuevas dependencias.

**Economía:** gasto externo 0; no se aumentaron presupuestos ni se entrenó o cargó
un modelo. Se conservan las cotas originales y sus limitaciones de alcance.
No se ejecutaron pruebas reales de saturación de cuotas en este intento.
Electricidad: NO MEDIDO.

**Aprendizaje:** se verificaron ejemplos y detectores de errores; no hubo aprendizaje
neuronal. Los seis registros siguen separados de los 50 Teacher originales,
`development_only` y `training_eligible: false`. La etiqueta pendiente de su fuente
original se conserva inmutable; la evidencia nueva de validación está en el journal.
Los mutantes no se incorporan como respuestas correctas a ningún corpus.

**Riesgos:** el éxito solo cubre los contratos y doce defectos definidos. No demuestra
que cualquier defecto vaya a detectarse, que el modelo resuelva estos ejercicios,
ni independencia semántica universal. No prueba una mejora sobre los holdouts.
Persisten watchdog RSS por muestreo, cuotas incompletas del host/controlador/clientes
y confianza en daemon/VM; Docker no es una frontera absoluta de seguridad.

**Resultado:** APROBADO para referencias y rechazo de los doce mutantes en esta
versión concreta del conjunto. Autopilot completo: APROBADO CON LIMITACIONES.
Calidad nueva del modelo: NO MEDIDA. No se promueve automáticamente ningún dato
ni adaptador por este resultado.

**Siguiente acción recomendada:** elaborar una propuesta separada de seis ejemplos
Teacher candidatos, conservando procedencia y el ID de esta validación. No tocar los
50 originales ni los holdouts, no agregar mutantes y no entrenar en esta etapa.
Antes de cualquier futura combinación, repetir exclusión y verificar el corpus
nuevo en su propia versión. La eventual utilidad para el modelo requiere evaluación
experimental separada, no se deduce del 6/6 de las referencias.

Continuación: se creó la [propuesta Teacher separada](NULLABILITY_TEACHER_PROPOSAL.md)
y su [informe QA](NULLABILITY_TEACHER_QA.md). Esto no cambia la elegibilidad del
conjunto de desarrollo ni incorpora datos automáticamente al Teacher existente.
