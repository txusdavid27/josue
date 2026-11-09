# INFORME QA — JOSUÉ: corpus candidato 50+6

Actualización: la ejecución real `ap-7a0c70448fea4e45b6ad44f8d4704df5` completó
**56/56 referencias** y limpieza registrada. Se corrigió el falso INCOMPLETO
del archivo de progreso. Véase [QA de validación real](NULLABILITY_CORPUS_QA_REAL.md).
El bloqueo descrito en la etapa inicial es histórico; las limitaciones de
recursos y la separación del entrenamiento siguen vigentes.

**Objetivo:** revisar técnicamente los seis candidatos y crear una versión nueva
con los 50 originales, con trazabilidad y verificación completa propia antes de
cualquier admisión a SFT. Sin entrenamiento ni modificación de fuentes originales.

**Cambios realizados:** `src/josue/autopilot/corpus.py` construye/comprueba el
snapshot y adapta los contratos existentes para verificar 56 referencias. Integración
de `verify-corpus --corpus ID` en CLI, worker y supervisor. El ID se guarda en la
configuración del run y debe coincidir al reanudar. Se reserva capacidad para
progreso por referencia y se conserva la limpieza independiente de Docker.
`proposal.py` permite repartir un presupuesto de lectura menor entre validaciones
anidadas, conservando su interfaz y los artefactos v1 existentes.

Se creó `experiments/corpora/nullability-corpus-v1/` con `corpus.jsonl`, `review.json`
y `manifest.json`. Los seis registros tienen revisión técnica explícita: admisión
al candidato, no aprobación para entrenar. Nuevos tests
`tests/test_autopilot_corpus.py`, manual `docs/NULLABILITY_CORPUS.md`, README y este
informe. Rama `feat/autopilot-v0.9`, sin cambios de main, Teacher originales,
holdouts, fuentes de desarrollo, propuesta original, adaptadores o resultados previos.

**Validación:** `.venv/bin/python -m unittest discover -s tests -q`: **165 pruebas
aprobadas**, 11 nuevas respecto de las 154 anteriores. Incluyen 56 adaptaciones de
contratos, preservación de fuentes, no sobrescritura, rechazos por alteración,
separación del entrenamiento, gate 56/56, fallo de referencia, timeouts, limpieza
fallida, progreso persistido ante interrupción y bloqueo de limpieza compartido.
Los resultados completos simulados son tests de orquestación, no prueba real de
que el corpus apruebe sus 56 contratos.

Las pruebas detectaron y corrigieron la normalización de `/var` frente a
`/private/var` en macOS, y aislaron el journal sintético de verificación del journal
sintético que certificaba la propuesta. La suite final pasa. Persisten ResourceWarning
del componente SQLite anterior, sin fallo de las pruebas.

`proposal check` sigue pasando sin regenerar ni sobrescribir la propuesta.
`corpus check` pasa. Se construyeron los 56 payloads sin ejecutar referencias en
el host. La auditoría real `ap-447fe597a0ab4582bed8d2e10e3b4897` pasa y conserva los
**50 Teacher activos**, separados del corpus candidato. `git diff --check` pasa;
no hay diff en `experiments/distillation` ni `experiments/development` existentes.

**Evidencia:** corpus 56 referencias, 31 Python + 14 Java + 11 SQL.
SHA-256 de `corpus.jsonl`:
`8a8820ee7eb084c9560a8c2971c2526323fb1fc6bdc67e6d61bfcdafb1c5f2a3`.
El manifiesto preserva hashes de los cuatro Teacher, ambos holdouts, la propuesta
y la evidencia real anterior de seis referencias y doce mutantes. Eso no sustituye
una nueva ejecución de todos los contratos del corpus.

**Bloqueo:** el intento `ap-001636e989534d8c88561ac2498bcb87` de `verify-corpus`
registra `blocked`: `permission denied` en el socket Docker de este entorno.
Cero referencias ejecutadas y ninguna limpieza pendiente registrada. No se cambió
el socket, permisos, contexto, presupuestos ni se intentó un endpoint alternativo.
La verificación real completa de 56 referencias sigue **NO VERIFICADA**.

**Rendimiento:** preflight bloqueado ~0,615 s; auditoría ~0,055 s. Ejecución real de
56 referencias, inferencia, GPU, energía y comparación controlada: NO MEDIDO.

**Independencia:** sin dependencias nuevas ni servicios externos. El adaptador
usa únicamente módulos de contratos conocidos del checkout, fixtures de las
fuentes verificadas e imágenes cacheadas por el backend local sin red.

**Economía:** gasto externo 0; no se aumentaron límites. Los tres archivos del
corpus suman 63.444 bytes. Las lecturas de datos/evidencia se reparten dentro de
8 MiB (o política menor). Se mantienen 60 s, 2 ciclos, memoria y almacenamiento
originales; se contempla el cuarto archivo de progreso en el reparto de capacidad.
La partición de memoria Docker/worker y las limitaciones de cuota host permanecen.
Electricidad: NO MEDIDO.

**Aprendizaje:** los seis candidatos fueron admitidos solo al snapshot experimental.
Todos los registros conservan `training_eligible: false`, anidados bajo `example`;
los lectores Teacher/SFT actuales rechazan el formato. No se generaron train/valid,
no se entrenó ni se cargó un modelo. No se afirma mejora neuronal o funcional.

**Riesgos:** falta ejecutar los 56 contratos reales en esta versión. Los límites de
60 s/128 MiB por contenedor podrían impedir completar alguna referencia; si ocurre,
se debe registrar y revisar el fallo, sin aumentar presupuestos automáticamente.
El progreso parcial no autoriza admisión ni se combina entre IDs para afirmar 56/56.
La revisión solo cubre los tipos y escenarios declarados, no independencia semántica
universal ni utilidad para entrenamiento. Docker no es seguridad absoluta y siguen
pendientes cuotas duras integrales del host/controlador/clientes.

**Resultado:** APROBADO CON LIMITACIONES para revisión, snapshot, integridad,
adaptación de contratos y pruebas offline. Verificación real completa, admisión a
SFT y calidad nueva del modelo: NO VERIFICADO / PENDIENTE.

**Siguiente acción recomendada:** ejecutar
`python -m josue.autopilot verify-corpus --corpus nullability-corpus-v1` en la
terminal con acceso legítimo al Docker local. Revisar 56/56, salidas, hashes y
limpieza antes de cualquier futura etapa de admisión/exportación. Si aparece un
fallo, analizarlo con su evidencia; no modificar los originales para ocultarlo.
