# INFORME QA — JOSUÉ: validación nativa de padding

**Objetivo:** cerrar la comprobación nativa pendiente antes de proponer entrenamiento.

**Cambios realizados:** se registra la evidencia nativa y se añade `experiments/proposals/nullability-smoke-v1/` como propuesta inactiva. No se cambia la política de auditoría ni se carga el modelo.

**Validación:** ejecución local del usuario `ap-f86edbce127045339ca8070d923051fb`, audit-padding correcto, backend MLX CPU, nueve casos. Máscara instalada coincide con el oráculo; supervisión vacía rechazada; cero casos con padding supervisado extra. Hash del trainer corregido: `1df3311335bf1eafcaaf63cf4fea4b6686822a4a3802d44cc9449ee342cbdcbd`. Se comprobaron journal, hash canónico del resultado, recibo del parche y exportación SFT. Sin intentos pendientes en este run. La última batería automatizada registrada tiene 209 pruebas aprobadas; no se repitió por estos cambios documentales.

**Rendimiento:** auditoría nativa 0.686 s; RSS observado por muestreo 59,310,080 bytes. Memoria de entrenamiento, velocidad de entrenamiento y mejora del modelo: NO MEDIDO.

**Independencia:** operación local; sin servicios externos, nuevas dependencias ni instalaciones.

**Economía:** gasto externo cero. Consumo eléctrico NO MEDIDO. Propuesta separada de 2 iteraciones, 600 s, watchdog RSS 4096 MiB, guía MLX 3072 MiB y salidas 256 MiB. Presupuesto pendiente de aprobación.

**Aprendizaje:** evidencia del comportamiento numérico de la máscara y rechazo temprano de ejemplos sin objetivos. No se actualizaron pesos ni se demuestra que el problema causara las regresiones históricas.

**Riesgos:** pruebas sobre tensores sintéticos en CPU, sin entrenamiento real ni verificación de ajuste en memoria del modelo. RSS por muestreo y guía MLX no son cuotas duras de memoria unificada/GPU. La ejecución necesita un supervisor probado y comprobación de recursos antes de cargar pesos.

**Resultado:** APROBADO CON LIMITACIONES para la corrección nativa; entrenamiento todavía no ejecutado ni autorizado por esta propuesta.

**Siguiente acción recomendada:** aprobar explícitamente el presupuesto del ensayo de dos iteraciones y completar/verificar su supervisión antes de cualquier carga del modelo. Si faltan recursos, registrar el bloqueo sin ampliar límites.
