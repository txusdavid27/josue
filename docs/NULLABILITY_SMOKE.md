# Ensayo MLX supervisado de dos iteraciones

El usuario aprobó en esta sesión el presupuesto de `nullability-smoke-v1` y pidió ejecutar los comandos personalmente. La propuesta original se conserva inactiva como documento histórico; `budget-approval.json` registra la aprobación y `execution-pin.json` fija sus hashes. Ninguno de esos documentos es una fuente genérica de autorizaciones: el lanzador solo admite el perfil fijo implementado, y `run` es una acción explícita del usuario.

## Comandos reales

No requiere instalaciones. Usa los entornos y el modelo locales existentes:

```bash
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.smoke check && .venv/bin/python -m josue.autopilot.smoke run
.venv/bin/python -m josue.autopilot.smoke report
```

`check` verifica hashes de fuentes, pesos y exportación SFT, evidencia nativa y parche instalado, memoria disponible y disco. Lee los pesos para calcular hashes, pero no los carga en MLX ni entrena. Se requieren al menos 2 GiB de RAM libre más inactiva y 1 GiB de disco libre. Esto es una condición previa conservadora, no prueba de que el entrenamiento quepa en memoria.

`run` vuelve a comprobarlo y crea exclusivamente `local_adapters/josue-nullability-smoke-v1/`. Ejecuta 2 iteraciones, batch 1, contexto 512, 4 capas LoRA/rank 8, LR 1e-5, máscara de prompt, checkpointing y seed 42. Evalúa dos batches de validación por evento del entrenador; no usa los benchmarks reservados. No reanuda adaptadores ni admite parámetros alternativos o presupuestos mayores.

El proceso queda en primer plano: mantén abierta la terminal hasta que termine. No requiere mantener abierta esta conversación. La salida detallada se escribe en `local_adapters/josue-nullability-smoke-v1/training.log`. Desde otra terminal puedes observarla con:

```bash
tail -f /Users/jesus.traslavina/personal/josue-local/local_adapters/josue-nullability-smoke-v1/training.log
```

## Límites y evidencia

El supervisor externo observa cada 20 ms el RSS del trabajador y el tamaño total del directorio. Detiene al trabajador si excede 4096 MiB RSS, 600 segundos o la capacidad de salidas de 256 MiB (se reserva espacio para el resumen). El trabajador aplica límites POSIX duros de CPU y tamaño por archivo antes de importar MLX. La memoria MLX de 3072 MiB es una guía, y su caché libre se limita a 64 MiB. RSS y almacenamiento agregado se vigilan por muestreo: puede haber excesos entre observaciones. No son cuotas duras de RAM/GPU o de disco agregado.

Solo se usa el código local confiable de MLX, con Metal obligatorio, sin fallback a entrenamiento CPU. Se fuerza operación Hugging Face offline, se deshabilitan reporteros externos y se deniegan conexiones Python mediante audit hook. Esto es defensa adicional y no un aislamiento de red a nivel del sistema operativo. No se ejecuta código generado por el modelo.

Se guardan `start.json`, `worker-start.json`, `events.jsonl`, `metrics.jsonl`, `training.log`, `summary.json` y, si termina correctamente, `worker-result.json`, configuración y adaptador. Los callbacks rechazan pérdidas/métricas no finitas. El supervisor exige dos reportes de entrenamiento, validación y hash del adaptador final. Un estado correcto demuestra ejecución numérica, **no mejora funcional**. Tiempo y memoria de entrenamiento reales siguen NO MEDIDO hasta ejecutarlo.

## Interrupción y recuperación

Ctrl+C detiene al trabajador y conserva el estado `interrupted` cuando el supervisor puede gestionar la señal. Si cierras abruptamente la terminal o el sistema mata el proceso, `report` muestra `incomplete` si existe el directorio sin resumen. No borres ni reutilices ese directorio; conserva sus logs y revisa el estado antes de proponer otro ensayo con un ID nuevo. No hay reintento ni reanudación automática de entrenamiento en esta versión.

Si la comprobación se bloquea por recursos, cierra aplicaciones y repite `check`; no amplíes límites. Si se bloquea por hashes o por un adaptador existente, conserva el resultado para revisión. `report` funciona después de cerrar y volver a abrir la terminal, sin cargar el modelo. El informe genérico `josue.autopilot report` sigue siendo compatible; para este ensayo usa el submódulo `smoke report`.
