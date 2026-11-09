# INFORME QA — JOSUÉ: primer entrenamiento nativo supervisado

**Objetivo:** comprobar dos iteraciones reales de LoRA con la corrección de padding y presupuesto aprobado.

**Cambios realizados:** el usuario ejecutó el lanzador en su terminal. Nuevo adaptador privado `local_adapters/josue-nullability-smoke-v1/`. Este informe registra la comprobación posterior; no cambia código, entradas ni presupuestos.

**Validación:** estado `ok`, dos iteraciones y métricas finitas. Se cotejaron `summary.json`, `worker-result.json`, eventos start/finish y hash del adaptador `f14ecf22ce0144734a1434066ad8a516c553464ebee036b2a5637ea892d718da`. Los 217 hashes fijados de fuentes y entradas siguen intactos; recibo de parche correcto. Adaptador: 6,657,883 bytes. Directorio completo observado: 6,665,937 bytes, por debajo de 256 MiB. Sin otra ejecución de entrenamiento o inferencia durante esta revisión. Última batería automatizada: 228 pruebas aprobadas; no se repite por este cambio documental.

**Rendimiento:** duración supervisada 12.158 s, RSS máximo observado por muestreo 960,200,704 bytes (915.72 MiB), pico del asignador MLX reportado 2.465878106 GB decimales. RSS y memoria MLX son métricas distintas: no sumarlas ni interpretar RSS como consumo total de memoria unificada. Ambos valores observados están por debajo de sus respectivos umbrales/guías propuestos; no son una medición absoluta de toda la RAM/GPU del sistema. Reportes de entrenamiento: 67.52 y 84.12 tokens/s, correspondientes a dos pasos pequeños, no a un benchmark sostenido de inferencia.

**Independencia:** ejecución local con modelo y dependencias existentes, sin instalaciones ni reporteros externos. No hay una captura de tráfico independiente: no se afirma aislamiento de red absoluto.

**Economía:** duración muy inferior a 600 s; salidas inferiores al presupuesto. Gasto externo configurado en cero; electricidad NO MEDIDO. Sin ampliación de recursos.

**Aprendizaje:** se actualizaron pesos LoRA durante dos pasos; se entrenaron 92 tokens supervisados según el contador acumulado. Pérdidas train 0.800061 y 0.666908 sobre batches distintos. Validación 0.829609 y 0.414336 sobre dos batches por evento. El iterador instalado permuta los batches en cada evaluación y no se registraron sus IDs: esas dos pérdidas no establecen una comparación sobre el mismo subconjunto. Además, la validación ocurre antes del paso de entrenamiento correspondiente: los callbacks con iteraciones 0 y 1 no miden el adaptador final tras el segundo paso. No hay prueba de mejora funcional ni atribución causal de regresiones históricas a padding.

**Riesgos:** ensayo mínimo, sin evaluación funcional del nuevo adaptador ni validación final completa. Los watchdogs por muestreo conservan las limitaciones documentadas. No reutilizar esta carpeta ni convertir este éxito en autorización para más iteraciones.

**Resultado:** APROBADO para funcionamiento nativo del entrenamiento supervisado y persistencia del adaptador. Mejora funcional: NO VERIFICADO.

**Siguiente acción recomendada:** comparar el modelo base y este adaptador sobre los mismos 11 ejemplos de validación, con máscara corregida, configuración idéntica y métricas por ejemplo; complementar después con contratos funcionales. Preparar un presupuesto separado para esa evaluación, sin continuar entrenamiento ni tocar benchmarks reservados.
