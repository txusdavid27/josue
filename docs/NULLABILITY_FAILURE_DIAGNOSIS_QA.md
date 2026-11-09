# INFORME QA — JOSUÉ: diagnóstico de nueve fallos compartidos

**Objetivo:** explicar los nueve pares fallidos sin confundir problemas del modelo, formato del evaluador y fallos de infraestructura.

**Cambios realizados:** informe `NULLABILITY_FAILURE_DIAGNOSIS.md`, registro no ejecutable `experiments/proposals/nullability-failure-diagnosis-v1/diagnosis.json` y este QA. No hay cambios de código, harness, datos, adaptadores, presupuestos ni main.

**Validación:** se ejecutó de nuevo la auditoría local de evidencia guardada, no inferencia ni Docker. Se cotejaron los nueve enunciados, contratos, respuestas de ambos modelos y sus primeros errores observados. Se verificaron automáticamente las 18 firmas de error contra sus outputs guardados, la pertenencia exacta al conjunto `both_failed`, el total de nueve, las cinco primeras averías de nulabilidad, ocho respuestas idénticas y la integridad del registro JSON escrito. Los hashes de base/lora/checks/verificación/limpieza permanecen iguales antes y después de la revisión. Los defectos secundarios son revisión estática, etiquetada por separado; no se presentan como tests nuevos. `git diff --check` aprobado. No se repitió la batería de software, porque solo se añadieron análisis y documentos; la última batería registrada de código tiene 311 tests aprobados.

**Rendimiento:** no se mide nueva inferencia, entrenamiento ni verificación de candidatos. Memoria, energía y velocidad de esta revisión NO MEDIDO. Se reutiliza evidencia existente.

**Independencia:** todo local, sin llamadas externas, instalaciones o lectura de nuevas fuentes externas. No se requiere Docker/Metal activo para este diagnóstico.

**Economía:** cero gasto externo y cero tokens de nueva inferencia. Sin ampliación de hardware o límites. Electricidad NO MEDIDO.

**Aprendizaje:** conocimiento procedural registrado: nulabilidad exterior/interior como patrón dominante, validación de tipos/alfabetos, identidades, precisión decimal y formato de método Java. No se actualizan pesos ni se convierten los ejemplos analizados en Teacher. Se identifica sesgo de selección si se utiliza reiteradamente esta validación para guiar mejoras.

**Riesgos:** el primer fallo impide observar aserciones posteriores; los defectos secundarios no tienen confirmación de una nueva ejecución. En Java imports, se identifican interferencia de empaquetado y fallos semánticos visibles, sin ejecutar una variante corregida. No se atribuyen resultados a padding, cuantización o falta de contexto sin evidencia. Nueve casos no permiten generalizar a toda la capacidad del modelo.

**Resultado:** APROBADO CON LIMITACIONES como diagnóstico de la evidencia guardada. Conteos de la evaluación sin cambios: base 1/11, LoRA 2/11, una mejora y cero regresiones en esta muestra, adaptador no promocionado.

**Siguiente acción recomendada:** propuesta independiente que aclare el formato/imports del evaluador Java y un diseño de práctica de cumplimiento de contratos distinto de estos ejemplos. Verificar separación y referencias/mutantes antes de considerar otro entrenamiento.
