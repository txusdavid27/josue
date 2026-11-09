# Siguiente ciclo técnico: preparación antes del entrenamiento

La evidencia previa sigue siendo base 1/11 y LoRA 2/11 en validación funcional, con una mejora localizada y cero regresiones en esa muestra. El nuevo bloque prepara práctica independiente sobre los defectos observados; todavía no demuestra mejoras del modelo.

## Primer bloque candidato

| ID | Lenguaje | Capacidad y contrato |
|---|---|---|
| `tech-py-ready-01` | Python | Seleccionar el primer trabajo listo, exigir `ready is True`, tolerar registros nulos y preservar la entrada. |
| `tech-py-switch-02` | Python | Validar un estado textual exacto antes de interpretarlo, rechazando coerción de booleanos y coincidencias por prefijo. |
| `tech-java-cost-03` | Java 17 | Calcular un coste multiplicando BigDecimal exactamente, con guardas para precio nulo y unidades no positivas, sin redondeo. |
| `tech-java-flags-04` | Java 17 | Encontrar índices verdaderos en una lista nullable de Boolean, evitando unboxing de null y conservando índices desde cero. |

Cada referencia tiene dos versiones deliberadamente incorrectas. El objetivo es que las cuatro referencias pasen y los ocho mutantes fallen. Los tests verifican nulabilidad, identidad booleana, valores límite, exactitud y preservación de entradas; aún necesitan comprobación Docker nativa.

El wrapper Java nuevo **no tiene imports**. El enunciado pide solo el método y exige cualificar todos los tipos que no sean java.lang. Esta aclaración se aplica al bloque nuevo, sin cambiar el wrapper, respuestas o puntuaciones del ensayo histórico de validación.

Los datos nuevos están en `experiments/proposals/technical-practice-v1/cases.jsonl`, con estructura anidada y `training_eligible=false`. La comprobación rechaza coincidencias normalizadas exactas de ID, prompt y fuente contra Teacher, corpus y benchmarks reservados. Esa comprobación no garantiza independencia semántica: se revisaron también las tareas para evitar copiar los nueve enunciados/soluciones/fixtures analizados. Los conceptos generales se comparten deliberadamente. No se copia la validación a Teacher.

## Comandos para tu terminal

Abre Docker Desktop y espera a que el motor esté listo. Se reutilizan imágenes locales ya usadas por el proyecto; no se descargan dependencias ni pesos.

```bash
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.technical_cycle check && .venv/bin/python -m josue.autopilot.technical_cycle verify
.venv/bin/python -m josue.autopilot.technical_cycle report
```

Esperado si la verificación nativa confirma el diseño: `status: ok`, `references_passed: 4`, `mutants_rejected: 8`. Esto valida el lote de candidatos, no evalúa al modelo ni autoriza su entrenamiento. Los flags de elegibilidad se conservan falsos para exigir admisión explícita en un nuevo corpus/exportación.

`check` verifica datos, hashes y exclusiones sin cargar modelo ni arrancar contenedores. `verify` ejecuta únicamente comandos fijos en Docker, con red desactivada, imágenes por ID, sin pulls, usuario no privilegiado, entrada/raíz de solo lectura y límites de memoria, swap, CPU, PID y temporales. No se compila ni ejecuta código candidato en el host.

Presupuesto de verificación: 60 s, trabajador RSS vigilado de 256 MiB, contenedor 256 MiB, archivos de salida vigilados hasta 16 MiB y payloads acumulados 4 MiB. Se aplican límites POSIX duros de CPU y tamaño por archivo al trabajador. RSS/almacenamiento agregado se observan por muestreo: no son cuotas duras del host. La limpieza de emergencia mantiene la pequeña asignación del sandbox existente después del reloj normal. Docker no constituye una frontera de seguridad absoluta.

El registro exclusivo `local_autopilot/technical-practice-v1/` guarda inicio, logs, checks sincronizados, hashes de fuentes/payloads/contratos, limpieza y resumen. Si falla o se interrumpe, conserva el directorio; no lo sobrescribe ni reintenta automáticamente. Un fallo de infraestructura no se cuenta como mutante correctamente rechazado. La limpieza de un contenedor propio después de un cierre abrupto, cuando el proceso ya terminó, puede solicitarse con:

```bash
.venv/bin/python -m josue.autopilot.technical_cycle cleanup
```

Solo inspecciona y elimina el contenedor con la etiqueta de propiedad de ese intento. Añade un recibo nuevo y conserva el estado original.

## Cómo sigue el entrenamiento

Si el lote pasa, quedan una exportación SFT nueva con admisión documentada, separación de evaluación, auditoría de tokens y un lanzador supervisado para el presupuesto aprobado. No se sobrescribe `local_sft_nullability_v1` ni ningún adaptador.

`next-training-proposal.json` deja una propuesta **inactiva** de 20 iteraciones, batch 1, contexto 512, cuatro capas LoRA/rank 8, LR 1e-5 y seed 42. Techos propuestos: 600 s, RSS vigilado 4096 MiB, guía MLX 3072 MiB, salida 256 MiB y gasto externo cero. Adaptador nuevo previsto: `local_adapters/josue-technical-v1-20iters`, sin reanudar ni reemplazar el anterior.

La propuesta exige primero QA nativo, exportación inmutable, auditoría de tokens y un punto de entrada probado. El aumento de 2 a 20 iteraciones requiere aprobación por la regla de autonomía nivel 3 del usuario. El archivo no concede autorización y no ejecuta entrenamiento. La duración y memoria reales de ese futuro ensayo son NO MEDIDO; no se garantiza que más iteraciones mejoren calidad.

Este bloque es una primera práctica técnica, no cobertura suficiente para arquitectura completa. La decisión posterior dependerá de las comparaciones de pérdidas y contratos generados, no de haber completado iteraciones.
