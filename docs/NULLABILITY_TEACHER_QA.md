# INFORME QA — JOSUÉ: propuesta Teacher de nulabilidad

**Objetivo:** crear una propuesta separada de seis referencias con evidencia,
sin convertir automáticamente datos de desarrollo en corpus Teacher/SFT ni entrenar.

**Cambios realizados:** `src/josue/autopilot/proposal.py` permite generar y comprobar
propuestas revisables con lectura acotada y creación exclusiva. Se entregó
`experiments/proposals/nullability-teacher-v1/` con `candidates.jsonl`,
`manifest.json` y `REVIEW.md`. Nueva suite `tests/test_autopilot_proposal.py`,
manual `docs/NULLABILITY_TEACHER_PROPOSAL.md`, este informe y enlace en README.
Rama `feat/autopilot-v0.9`; main, los 50 Teacher, holdouts, dataset de desarrollo,
verificadores originales, adaptadores y resultados previos permanecen intactos.

**Validación:** `.venv/bin/python -m unittest discover -s tests -q`: **154 pruebas
aprobadas**, 13 nuevas. Se prueban exportación reproducible, preservación de fuentes,
rechazo de sobrescritura, evidencia/inputs alterados, contratos distintos,
controles duplicados/incompletos, mutantes sobrevivientes, limpieza no confirmada,
symlinks y traversal. Los tests crean journals sintéticos para probar guardas;
no se presentan como evidencia real de ejecución de modelos o contratos.

La propuesta real se creó desde `ap-ebcc3277783948a4839e7612cb2b8a02` y pasó
`python -m josue.autopilot.proposal check --id nullability-teacher-v1`.
Su origen conserva la validación Docker real de seis referencias y doce mutantes,
con integridad de inputs y limpieza registrada. No se volvió a ejecutar Docker.
La auditoría `ap-050e4ca5a36d45d999a0f17d4f90c1f9` pasó y conserva **50 Teacher**.
`git diff --check` pasa, sin diff en `experiments/distillation` ni en las fuentes de
desarrollo existentes. Persisten ResourceWarning del componente SQLite anterior,
sin fallo de la suite.

**Evidencia:** `candidates.jsonl` tiene seis registros, tres Python y tres SQL,
SHA-256 `0ebfb0e6ee37eacb4c5358a5163ed58384cbd222d25c3bfe5920de7f4f774fa8`.
El manifiesto enlaza dataset, exclusiones, journal, configuración y recibo final de
limpieza. Las fuentes de mutantes no se exportan. El hash de implementación original
se registra como versión histórica; los contratos y payloads deben seguir coincidiendo.

**Rendimiento:** no se realizó comparación controlada de rendimiento: NO MEDIDO.
La auditoría de esta sesión tardó ~0,078 s. La validación Docker de origen sigue
siendo la ejecución anterior de 6,746 s, no una medición nueva de esta etapa.
Inferencia, GPU y energía: NO MEDIDO.

**Independencia:** sin dependencias nuevas, red, servicios externos, shell,
instalaciones o descargas. El exportador lee evidencia local y crea archivos nuevos.
Admite IDs validados y salida fija bajo `experiments/proposals/`.

**Economía:** gasto externo 0, sin cambios presupuestarios. Los tres archivos de
la propuesta suman 12.535 bytes. Las entradas de la herramienta están acotadas a
8 MiB; eso no sustituye una cuota dura de RAM del kernel. Electricidad: NO MEDIDO.

**Aprendizaje:** se creó una propuesta con trazabilidad, no se actualizaron pesos.
Todas las filas conservan `training_eligible: false` y `promotion_status:
pending_review`. No se crearon train/valid, no se combinaron los 50 originales
ni se seleccionó/promovió un adaptador. Las soluciones se anidan bajo `candidate`;
los lectores actuales Teacher/SFT rechazan este formato, demostrado por tests.

**Riesgos:** la evidencia acredita integridad respecto del journal confiable local,
no autenticidad ante reescritura total de artefactos. La independencia se revisa
por procedencia y guardas exactas normalizadas; no es una prueba semántica universal.
La corrección cubre los contratos definidos y no demuestra utilidad para entrenar,
mejora del modelo ni ausencia de futuras regresiones. Continúan las limitaciones
de Autopilot en cuotas host y confianza en Docker ya documentadas.

**Resultado:** APROBADO para propuesta separada, reproducible y revisable de seis
candidatos. Admisión a un Teacher/SFT nuevo y mejora del modelo: PENDIENTE / NO MEDIDO.

**Siguiente acción recomendada:** revisar el contenido y definir una admisión
explícita a un corpus candidato nuevo, con su propia versión, exclusión y
verificación completa. Mantener originales y holdouts intactos, no usar mutantes
como respuestas correctas y no iniciar entrenamiento en esta etapa.

Continuación: se creó un [corpus candidato separado 50+6](NULLABILITY_CORPUS.md)
con [QA propio](NULLABILITY_CORPUS_QA.md). La propuesta original permanece intacta;
el corpus nuevo todavía requiere su verificación real completa.
