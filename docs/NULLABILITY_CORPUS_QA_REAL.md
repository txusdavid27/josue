# INFORME QA — JOSUÉ: corpus completo verificado en Docker

**Objetivo:** comprobar los 56 contratos del corpus candidato, su integridad y
limpieza, y resolver la advertencia INCOMPLETO observada en el reporte del usuario.

**Cambios realizados:** el controlador distingue los registros de inicio
`attempt-<id>.jsonl` de los archivos auxiliares con sufijo, como
`.corpus-progress.jsonl`. La misma selección se usa para contar ciclos, reanudar
y detectar intentos incompletos en reportes. Dos tests de regresión nuevos comprueban
que el progreso no genere falsos incompletos ni consuma ciclos, y que los intentos
realmente interrumpidos sigan visibles. Documentación actualizada; sin cambios de
main, corpus, Teacher originales, propuesta, holdouts, adaptadores o resultados.

**Validación:** ejecución real del usuario `ap-7a0c70448fea4e45b6ad44f8d4704df5`,
UTC `2026-10-28T16:46:12.230587+00:00`: **56/56 referencias aprobadas**, cero fallos
y cero sin verificar, 31 Python + 14 Java + 11 SQLite. La revisión recalculó y
comparó hashes de resultado canónico, manifiesto del corpus, dataset, las 56 fuentes,
todos los payloads retenidos y módulos de contratos. El progreso contiene exactamente
los 56 resultados del evento final y su hash coincide. No se repitió Docker.

Los 56 controles registran eliminación del contenedor. La comprobación independiente
final del controlador registra `absent`. El reporte corregido muestra cero intentos
incompletos y cero limpiezas pendientes para esta ejecución. Esta conclusión se
apoya en recibos persistidos; no se realizó una consulta nueva al daemon actual.

`.venv/bin/python -m unittest discover -s tests -q`: **167 pruebas aprobadas**.
La prueba nueva de conteo usa un worker simulado determinista para aislar esa lógica
de los errores intermitentes de permisos del entorno; la suite conserva workers
reales y las comprobaciones de interrupciones existentes. Persisten ResourceWarning
de SQLite anteriores, sin fallo de la suite. `git diff --check` pasa.

**Error corregido:** el glob `attempt-*.jsonl` también seleccionaba el archivo de
progreso y lo contaba como otro intento sin evento final. El INCOMPLETO de la salida
del usuario era un error de clasificación, no un contrato pendiente. Se corrigieron
tanto la visualización como el efecto sobre tiempo/ciclos al reanudar. No se eliminó,
reescribió ni ocultó el progreso o cualquier fallo histórico para resolverlo.

**Rendimiento:** 24,010 s en la ejecución completa. RSS máximo muestreado del worker
24,98 MiB; no equivale a memoria total de Docker/VM ni pico exacto. Inferencia, GPU,
energía y comparación controlada antes/después: NO MEDIDO.

**Independencia:** backend Docker local con imágenes cacheadas e identificadas por
hash y red desactivada; sin servicios externos, dependencias nuevas o instalaciones.

**Economía:** gasto externo 0; presupuestos originales sin aumento. La ejecución
finalizó dentro de 60 s y sus contenedores usaron las cotas del backend existente.
No se realizaron pruebas de saturación reales. Electricidad: NO MEDIDO.

**Aprendizaje:** el corpus candidato queda funcionalmente verificado para esta
versión de sus referencias y contratos. No se cargó ni entrenó un modelo, no se
exportaron train/valid y no se modificaron pesos. El manifiesto fuente conserva
inmutable su estado inicial pendiente y training_eligible=false; la validación
posterior está en el journal. Los 50 Teacher activos siguen separados del candidato.

**Riesgos:** 56/56 valida las referencias, no demuestra que Qwen/LoRA resuelva esos
casos ni una mejora sobre los holdouts. No prueba detección de cualquier defecto.
Los límites host/controlador/clientes no son una cuota dura integral; RSS muestreado
y daemon/VM confiables. Docker no es seguridad absoluta. La exclusión por hashes,
IDs y prompts no constituye prueba universal de independencia semántica.

**Resultado:** APROBADO para verificación real completa del corpus candidato y
corrección del falso INCOMPLETO. Autopilot mantiene las limitaciones documentadas.
Entrenamiento, exportación SFT y mejora del modelo: PENDIENTE / NO MEDIDO.

**Siguiente acción recomendada:** preparar una exportación SFT experimental nueva,
con separación train/valid reproducible, trazabilidad por ejemplo y exclusión de
ambos holdouts. Mantener originales intactos y no iniciar entrenamiento en esa
etapa. Revisar por separado la utilidad del corpus para el modelo con evidencia.

Continuación: se preparó la [exportación SFT experimental](NULLABILITY_SFT.md)
con separación train/valid. El corpus fuente y este journal se conservaron intactos;
preparar esa exportación no autoriza entrenamiento.
