# Comparación completa de validación: base frente al LoRA de dos pasos

Este ensayo compara las pérdidas sobre las respuestas de referencia de los mismos 11 ejemplos de `local_sft_nullability_v1/valid.jsonl`. No entrena, no genera respuestas y no usa los benchmarks reservados como datos de evaluación del modelo en este ensayo. La comprobación de integridad SFT conserva sus comprobaciones locales de separación existentes.

## Ejecutar desde tu terminal

No instala paquetes ni descarga modelos. Cierra antes otros chats/procesos de inferencia que estén usando el modelo.

```bash
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.validation_compare check && .venv/bin/python -m josue.autopilot.validation_compare run
.venv/bin/python -m josue.autopilot.validation_compare report
```

`check` valida entradas, parche MLX, snapshot de entrenamiento, adaptador final y recursos. Lee pesos para verificar hashes, sin cargarlos como tensores. `run` repite la comprobación, crea un directorio exclusivo y ejecuta primero base y después LoRA en procesos independientes. El modelo está en modo evaluación, congelado, sin optimizador ni cálculo de gradientes. La dependencia, el adaptador y sus resultados anteriores permanecen intactos.

Se fijan batch 1, contexto 512, máscara de prompt y el orden del archivo. Si un ejemplo excede 512 tokens, no se trunca: se registra un fallo. Cada par exige coincidencia de ID, hash del registro, hash de tokens, longitud, offset y cantidad de objetivos supervisados. No se seleccionan subconjuntos aleatorios. Se usa el `default_loss` de MLX instalado y corregido, con un ejemplo por llamada.

## Límites y recuperación

Presupuesto total de ambos trabajadores: 600 segundos, RSS por trabajador vigilado de 4096 MiB, guía MLX de 3072 MiB, caché libre MLX 64 MiB, salidas 16 MiB y gasto externo cero. Son techos iguales o inferiores a los del ensayo previo; no se aumenta su tamaño. Se exige 2 GiB de memoria libre más inactiva y 1 GiB de disco para iniciar, sin afirmar que eso garantice ajuste en memoria.

El supervisor observa RSS/almacenamiento cada 20 ms y detiene el trabajador en caso de exceso. El trabajador aplica límites POSIX de CPU y tamaño por archivo antes de importar MLX. La guía MLX no es un límite duro de memoria; RSS y disco agregado son por muestreo, y pueden excederse entre observaciones. No se ejecuta código generado. Se fuerza Hugging Face offline, se deshabilita telemetría y se deniegan conexiones Python por audit hook: esto no equivale a aislamiento de red del sistema operativo.

Mantén abierta la terminal hasta terminar. Ctrl+C detiene la ejecución y conserva evidencia. El directorio fijo `local_autopilot/validation-nullability-smoke-v1/` no se sobrescribe ni se reanuda automáticamente. Un cierre abrupto sin resumen se informa como `incomplete`. Si falla, conserva los archivos y revisa el motivo; no borres resultados ni amplíes límites para reintentar. Si solo falla `check` por RAM insuficiente, puedes cerrar aplicaciones y volver a comprobar, sin que se haya creado un ensayo.

Artefactos privados: `start.json`, `base-start.json`, `lora-start.json`, `base.log`, `lora.log`, `base.jsonl`, `lora.jsonl` y `summary.json`. Los JSONL se sincronizan después de cada ejemplo. `report` verifica sus hashes y reconstruye la comparación para detectar cambios. Puede ejecutarse después de reabrir la terminal. El informe general de Autopilot no integra aún este ensayo; usa el comando específico anterior.

## Interpretar resultados

- `base_token_weighted_loss` y `lora_token_weighted_loss`: pérdida media ponderada por cantidad de tokens supervisados, sobre los 11 ejemplos completos.
- `delta_lora_minus_base`: negativo significa menor pérdida de referencia para el LoRA; positivo, mayor pérdida.
- `lower_loss`, `higher_loss`, `within_tolerance`: número de ejemplos en cada dirección, con tolerancia absoluta descriptiva de 1e-6. No es una prueba de significancia estadística.
- `per_example`: detalle para localizar diferencias. No es una tasa de contratos aprobados.

Una menor pérdida sugiere que el modelo asigna más probabilidad a estas referencias; no demuestra que genere mejor código. No se promociona ni se elimina ningún adaptador automáticamente. Tras revisar el resultado, corresponde evaluar generación y contratos funcionales antes de afirmar mejora o decidir otro entrenamiento. Estos 11 ejemplos son validación para desarrollo, no un test independiente para una conclusión final sobre generalización.
