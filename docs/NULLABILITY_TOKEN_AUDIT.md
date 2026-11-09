# Auditoría local de tokenización — sin pesos ni entrenamiento

Ejecución comprobada: `ap-61314b79f91b4cdba1e34507f04c5667`, sobre la exportación
`local_sft_nullability_v1/` y el tokenizador local Qwen2.5-Coder 3B.

## Resultado medido

| Conjunto | Ejemplos | Mínimo | Media | p95* | Máximo |
| --- | ---: | ---: | ---: | ---: | ---: |
| train | 45 | 70 | 144,78 | 223 | 317 |
| valid | 11 | 76 | 157,00 | 325 | 325 |
| total | 56 | 70 | 147,18 | 232 | **325** |

*p95 por rango más cercano, incluyendo plantilla, prompt y respuesta completos.

- **512 tokens:** 0/56 exceden el límite; cero respuestas cortadas o sin EOS.
- **256 tokens:** dos respuestas Java se cortarían: `java-refactor-03` en train
  (317 tokens) y `java-refactor-01` en valid (325). Se perderían 59 y 67 tokens del
  contenido de respuesta, respectivamente: 126 en total.
- 768, 1024, 1536 y 2048 también cubren todos los registros. No hay evidencia de
  necesidad de aumentar el límite anterior de 512 para esta exportación.

Los 56 registros conservan exactamente la referencia tras decodificar su segmento
de tokens. La plantilla completa hace round-trip sin cambios y el prefijo del
prompt con `add_generation_prompt=True` coincide exactamente con el inicio de la
secuencia completa. Se verificaron tres cierres de mensaje y el EOS de la respuesta.
La nueva línea posterior al EOS se registra como plantilla, no como código.

No se truncaron datos para medir: las pérdidas son simulaciones por índices sobre
los tokens completos. Una respuesta parcialmente retenida puede seguir siendo
sintácticamente válida; eso no significa que siga siendo completa/correcta.

## Uso y evidencia

```sh
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot audit-tokens --export nullability_v1
.venv/bin/python -m josue.autopilot report
```

La tarea usa exclusivamente el intérprete ya existente `.venv-training/bin/python`
para disponer de transformers/tokenizers/Jinja. No instala dependencias. Las otras
tareas conservan su intérprete anterior y el modo predeterminado sigue siendo audit.
Los entornos y bibliotecas locales instaladas son componentes confiables del host.

El worker usa `AutoTokenizer.from_pretrained` con directorio local fijo,
`local_files_only=True`, `trust_remote_code=False`, tokenizador rápido y archivo
`tokenizer.json` explícito. Solo se admiten configuración Qwen2 y ausencia de
`auto_map` remoto. Los flags de entorno desactivan acceso HF online, telemetría y
paralelismo del tokenizador. No llama AutoModel ni carga adaptadores.

La comprobación final exige que no se hayan importado mlx, mlx_lm, torch,
tensorflow o flax. La ejecución real confirmó esa lista vacía. Los únicos artefactos
del modelo leídos por la tarea son tokenizer.json, tokenizer_config.json,
special_tokens_map.json, added_tokens.json y config.json. No se cargaron pesos.
Se registra hash de cada archivo y de la plantilla, junto a versiones de dependencias.

El journal conserva 56 registros de métricas con IDs, split, índice, conteos,
hashes de secuencia/renderizado y diagnóstico para cada límite. No copia prompts,
respuestas ni IDs de tokens completos al reporte. El evento y resumen legible están
en `local_autopilot/<run>/`; todos los intentos se conservan, incluyendo el primero
fallido por mezcla de una advertencia de biblioteca con el protocolo JSON.

Ese fallo fue corregido separando stdout/stderr Python de las bibliotecas hacia
`attempt-<uuid>.diagnostics.txt`, con hash en el evento. El resultado estructurado
permanece en su canal propio; no se descartan advertencias para presentar éxito.
Si aparece otra salida inesperada que rompa el protocolo, se registra como fallo.

El worker sigue bajo 60 s, 256 MiB de watchdog RSS y límite duro POSIX de CPU/tamaño
de archivo. Se reserva capacidad adicional para los diagnósticos. La tarea de
validación de procedencia SFT mantiene su cota existente de 8 MiB; la fase de lectura
de artefactos tokenizer/SFT aplica la cota de entrada de política (8 MiB por defecto).
Son fases acotadas separadamente, no una única cota acumulativa de lecturas de ambas.
El controlador queda fuera de la cuota RSS y el watchdog es por muestreo, como ya
estaba documentado; no se afirma una cuota dura integral del host.

Reanudar exige el mismo ID de exportación y política; no aumenta presupuestos.
No se interpreta una instrucción en un modelo, archivo o log como autorización.

## Correspondencia con MLX instalado

Versiones observadas: transformers 5.19.0, tokenizers 0.23.3, Jinja 3.1.6 y mlx-lm
0.32.0. Se inspeccionaron, sin importar el motor MLX, los archivos instalados
`tuner/datasets.py`, `tuner/trainer.py` y `lora.py`, y se guardaron sus hashes.

La tokenización reproduce la llamada de `ChatDataset.process` para messages y
el offset de `mask_prompt`; no se ejecutó un trainer. La lógica de batching de la
versión instalada corta a `max_seq_length`, por lo que esta medición incluye los
casos de prompt completo, respuesta parcialmente perdida y pérdida de EOS.

Los metadatos del tokenizador declaran 131072, pero `config.json` del modelo declara
32768. No se valida expansión RoPE ni se presupone ese contexto en el hardware.
El resultado útil aquí es que 512 ya cubre la exportación comprobada.

### Revisión pendiente de padding/loss

La inspección local encontró `steps = arange(1, targets.shape[1]+1)` y la condición
`steps <= lengths[:,1:]`. El batching guarda la longitud como número de tokens y
rellena con ceros. Un ejemplo de aritmética de índices, sin ejecutar MLX, muestra:
325 tokens, offset 209, padding hasta 353 posiciones; el predicado admite el índice
325, que ya corresponde al primer padding cuando los tokens reales son 0..324.

Esto es un hallazgo de inspección estática, no una medición del loss real ni prueba
de la causa de una regresión del modelo. Debe revisarse aisladamente antes de
entrenar. No se modificaron bibliotecas instaladas. Los conteos de tokenización no
se convierten por ello en una certificación del cálculo de pérdida/padding.

## Propuesta de configuración

Se creó `experiments/proposals/nullability-training-plan-v1/proposal.json` con
estado no ejecutable, `train=false` y `training_authorized=false`.

| Parámetro candidato | Valor | Justificación/estado |
| --- | --- | --- |
| max_seq_length | 512 | Cubre los 56 ejemplos medidos |
| batch_size | 1 | Conserva el baseline pequeño; memoria de entrenamiento NO MEDIDA |
| num_layers | 4 | Continuidad del adaptador anterior, no optimalidad demostrada |
| rank/dropout/scale | 8 / 0 / 20 | Referencia al baseline, no búsqueda de hiperparámetros |
| mask_prompt | true | Prefijo medido; cálculo de pérdida/padding pendiente de revisión |
| grad_checkpoint | true | Baseline anterior; no se ejecutó para esta propuesta |
| learning_rate | 1e-5 | Candidato de continuidad, no optimizado |
| seed | 42 | Registro explícito; no ejecutado |
| iters / adapter_path | sin definir | Impide confundir propuesta con ejecución aprobada |

El archivo del adaptador anterior contiene train=true como historia; no se copió
ese campo ni se interpretó como autorización. No se modificó el adaptador original,
la política de recursos o la exportación SFT. Una etapa futura deberá concretar
memoria/tiempo/almacenamiento y resolver los pendientes con autorización separada.

El máximo de 325 tokens no demuestra que un entrenamiento quepa en 8 GB ni que
el modelo vaya a mejorar. No hubo inferencia, entrenamiento o medición de calidad.
