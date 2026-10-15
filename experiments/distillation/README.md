# JOSUÉ v0.3 — Validación de refactorización

Este experimento compara respuestas de Qwen con **contratos ejecutables**, no con coincidencias de palabras ni puntuaciones heurísticas.

## Entradas
Conserva `student_results.jsonl` generado por `evaluate_ollama.py` en tu Mac; el archivo puede contener código del modelo y no se sube automáticamente al repositorio. El nuevo script reconoce exclusivamente tres IDs: `java-refactor-01`, `python-refactor-02` y `java-refactor-03`.

## Requisitos
- Python 3.10+.
- Docker Desktop o motor Docker local. Prepara las imágenes una sola vez mientras tengas internet:
  `docker pull python:3.11-alpine`
  `docker pull eclipse-temurin:17-jdk`
- Tras descargarlas, el evaluador no necesita llamadas a APIs de IA ni servicios de pago. El comando `docker run` desactiva la red del contenedor.
- La máquina deberá poder ejecutar contenedores Linux. Si Docker no existe, el evaluador **no ejecuta código** y devuelve `not_run_no_docker`, nunca aprobado.

## Ejecutar

```bash
python -m unittest discover -s tests -v
python experiments/distillation/verify_refactors.py \
  --results student_results.jsonl \
  --output verification_results.jsonl
```

El archivo de salida contiene, por ejercicio, `status`, `passed`, código de salida y un extracto de stderr/stdout. Usa un nombre de salida nuevo cada vez: la herramienta no sobrescribe un informe anterior.

## Seguridad y límites

La ejecución está restringida por `--network none`, `--read-only`, usuario no privilegiado, eliminación de capacidades, límites de memoria/procesos/CPU y duración. El código generado **solo** se compila/ejecuta dentro del contenedor. Docker no es una frontera de seguridad perfecta: ejecutar únicamente en un equipo dedicado, no en el portátil corporativo ni sobre proyectos sensibles. No se montan directorios de código personal ni el socket de Docker dentro de los contenedores.

Las pruebas cubren casos de contrato representativos, no equivalencia formal. Los métodos Java se extraen de la respuesta y se prueban contra records/fixtures definidos en el verificador. Respuestas con estructuras incompatibles fallan la extracción o compilación. Las puntuaciones anteriores (5/5, 2/5, 5/5) no son resultados de estas pruebas.

## Próximo paso

Ampliar fixtures, introducir pruebas de propiedades y revisores de seguridad, validar referencias Teacher y construir pares DPO solo cuando haya evidencia reproducible. No entrenar con etiquetas calculadas únicamente por heurísticas de texto.

## Crear candidatos de preferencias (NO entrenamiento automático)

Una vez que tengas `teacher_refactor_3.jsonl` y `student_results.jsonl` disponibles **solo localmente**, ejecuta:

```bash
python experiments/distillation/build_preference_pairs.py \
  --teacher experiments/distillation/teacher_refactor_3.jsonl \
  --student student_results.jsonl \
  --output dpo_candidates.jsonl \
  --audit preference_audit.jsonl
```

El generador vuelve a ejecutar los contratos **tanto para Teacher como para Student**. Solo crea un candidato si la referencia termina con `passed` y la respuesta de Qwen falla mediante `failed` o `syntax_or_extraction_error`. Un contenedor indisponible, un timeout o una referencia fallida excluyen el par; todo queda en el archivo de auditoría.

Los registros contienen `prompt`, `chosen`, `rejected` y metadatos con `review_required: true`. Son **candidatos** para revisión humana, no datos automáticamente aprobados ni un entrenamiento DPO ya ejecutado. Estas pruebas representan una cobertura limitada, no una prueba de seguridad o equivalencia completa. No subir los resultados al repositorio.

## Benchmark reservado (holdout v1)

El archivo `benchmark_holdout_v1.jsonl` contiene **seis problemas distintos** de los tres ejercicios Teacher–Student iniciales: cuatro Python y dos Java 17. No uses sus prompts, salidas ni fixtures como datos SFT/DPO: su función es comparar el modelo original y el ajustado bajo las mismas condiciones.

Con las imágenes locales de Docker previamente descargadas y Ollama corriendo:

```bash
python experiments/distillation/evaluate_holdout.py \
  --model qwen2.5-coder:3b \
  --output benchmark_qwen3b_baseline.jsonl
```

El evaluador no invoca servicios de pago. Cada candidato se compila/prueba exclusivamente dentro de un contenedor sin red, sin capacidades y con límites de recursos. Los informes se quedan locales y se excluyen de Git. Si el motor de Docker o alguna imagen no está disponible, el caso se registra como no aprobado (nunca se confunde con éxito). No ejecutar código generado en el Mac corporativo; un contenedor Docker no garantiza aislamiento perfecto.

El benchmark es una **primera línea base pequeña**, no una medida definitiva de inteligencia o robustez. Conserva sus casos sin modificarlos al comparar versiones; cualquier ampliación debe crear una versión nueva del benchmark. Antes de entrenar deberemos ejecutar también las soluciones de referencia de este conjunto y ampliar las pruebas con propiedades y casos extremos.

## Preparación SFT para Apple Silicon (sin entrenar todavía)

`prepare_sft.py` construye `train.jsonl` y `valid.jsonl` en formato de conversación compatible con MLX-LM. **Ejecuta de nuevo** el verificador Docker para cada referencia Teacher, descarta ejemplos duplicados y comparaciones exactas con el benchmark holdout; no acepta referencias no verificadas.

### Primera prueba de datos con los 3 ejemplos

```bash
python experiments/distillation/prepare_sft.py \
  --teacher experiments/distillation/teacher_refactor_3.jsonl \
  --holdout experiments/distillation/benchmark_holdout_v1.jsonl \
  --output-dir local_sft_demo \
  --demo
```

Es normal obtener solo **2 ejemplos de entrenamiento y 1 de validación**. Esto verifica únicamente el formato del pipeline, **no constituye datos suficientes para un ajuste útil**. La salida incluye un manifiesto y una auditoría local. Sin Docker no se generan datos de entrenamiento: falla cerrado.

Para preparar un dataset sin `--demo` necesitas al menos 20 soluciones verificadas y distintos casos; se recomienda ampliar a 50–100 y reservar un conjunto de validación. Es una barrera operativa, no una garantía estadística.

### Preparación futura de MLX-LoRA (no ejecutar hasta comprobar recursos)

Requisitos: Apple Silicon, Python compatible con la versión de MLX-LM instalada, RAM suficiente, modelo compatible **en formato MLX**, no el archivo GGUF de Ollama. MLX-LM documenta:

```bash
python -m pip install "mlx-lm[train]"
mlx_lm.lora --help
```

Con un modelo MLX cuantizado local validado y un dataset suficientemente amplio:

```bash
mlx_lm.lora --model /ruta/a/modelo-mlx-cuantizado \
  --train --data /ruta/al/dataset_sft \
  --batch-size 1 --iters 10 \
  --adapter-path /ruta/a/adapters-prueba
```

**El comando anterior es una orientación experimental, no una instrucción para iniciarlo todavía.** Con 8 GB unificados, un modelo de 3B puede quedarse sin memoria incluso usando cuantización; probar primero 0.5B–1.5B con límites de memoria adecuados o usar una máquina privada con más RAM. Un modelo disponible en Ollama no es automáticamente entrenable mediante MLX. Antes de iniciar cualquier entrenamiento, hay que revisar la licencia, memoria real y comandos vigentes de la versión instalada.

Conservar `benchmark_holdout_v1.jsonl` exclusivamente para evaluación: **no entrenar con sus soluciones ni con las respuestas del benchmark**. Los reportes del modelo y las salidas SFT deben permanecer fuera de Git. Los fixtures existentes cubren casos representativos, no garantía formal de corrección.

## Ampliación Teacher v0.4 (seis casos nuevos)

`teacher_expansion_v1.jsonl` añade seis tareas **distintas del holdout** sobre validación de IDs, agrupación, decimales, cadenas, eventos y sanitización. Sus contratos están en `expansion_contracts.py` y se ejecutan únicamente en Docker por `verify_refactors.py`. No incluye las soluciones del benchmark reservado.

Combina sin editar los archivos originales y genera el dataset demostrativo:

```bash
python experiments/distillation/combine_teachers.py \
  --inputs experiments/distillation/teacher_refactor_3.jsonl \
           experiments/distillation/teacher_expansion_v1.jsonl \
  --output local_teachers_v1.jsonl

python experiments/distillation/prepare_sft.py \
  --teacher local_teachers_v1.jsonl \
  --holdout experiments/distillation/benchmark_holdout_v1.jsonl \
  --output-dir local_sft_v04_demo \
  --demo
```

**Resultado esperado solo si todos los contratos Docker pasan:** 9 ejemplos aceptados, entrenamiento 7 / validación 2. Todavía es un ejercicio de preparación y los ejemplos requieren revisión humana para uso de producción. Sin Docker el generador no aceptará referencias.

Para verificar explícitamente las seis referencias por separado:

```bash
python - <<'PY'
import importlib.util, json
from pathlib import Path
path=Path('experiments/distillation/verify_refactors.py')
spec=importlib.util.spec_from_file_location('verify_refactors',path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
for line in Path('experiments/distillation/teacher_expansion_v1.jsonl').read_text().splitlines():
    item=json.loads(line)
    result=module.evaluate(item['id'], item['reference_solution'])
    print(item['id'],result['status'])
PY
```

No iniciar LoRA todavía. Faltan suficientes casos revisados, benchmark ampliado, y un chequeo de uso real de memoria en el dispositivo de entrenamiento.

## Comparación MLX: base vs adaptador (primera prueba real)

Con el modelo MLX de 3B y el adaptador LoRA ya entrenado y guardado localmente, compara **los mismos seis problemas** mediante la inferencia MLX a temperatura cero y los contratos Docker existentes:

```bash
source .venv-training/bin/activate
python experiments/distillation/compare_mlx_holdout.py \
  --model ./local_models/qwen2.5-coder-3b-4bit \
  --adapter ./local_adapters/josue-smoke \
  --output local_mlx_compare_smoke.jsonl
```

La herramienta utiliza `mlx_lm.generate` para ambas variantes, extrae el texto generado de la salida del CLI y delega las comprobaciones a `evaluate_holdout.run_contract()`, que **solo ejecuta código generado en Docker sin red**. Si no tienes Docker funcional, no considera ningún caso aprobado. No usa el benchmark para entrenar, solo para comparar. Cambia el nombre del archivo de salida en cada ejecución: no sobrescribe experimentos previos.

Esto es un *smoke test* de dos iteraciones de LoRA: no esperes mejoras medibles. Cuidado: la comparación anterior de 2/6 con Ollama usa otro backend y posiblemente un formato distinto de pesos; la comparación justa es **MLX base vs MLX + LoRA** bajo el mismo ejecutor.


## Registro local de experimentos v0.5

Para conservar el experimento exitoso con MLX 3B + LoRA, sin subir pesos ni salidas privadas:

```bash
python experiments/distillation/experiment_registry.py record \
  --id josue-lora-smoke-001 \
  --model-dir local_models/qwen2.5-coder-3b-4bit \
  --adapter-dir local_adapters/josue-smoke \
  --train-data local_sft_v04_demo/train.jsonl \
  --valid-data local_sft_v04_demo/valid.jsonl \
  --benchmark experiments/distillation/benchmark_holdout_v1.jsonl \
  --results local_mlx_compare_smoke.jsonl \
  --output-dir local_experiments \
  --iterations 2 \
  --layers 4 \
  --batch-size 1 \
  --max-seq-length 512 \
  --learning-rate 1e-5
```

El resultado se guarda en `local_experiments/josue-lora-smoke-001.json` y no puede sobrescribirse con el mismo ID. Registra huellas SHA-256, recuentos de ejemplos y resultados agregados de ambos modelos (base y adaptador); comprueba que el benchmark y los casos evaluados coincidan. Las opciones de entrenamiento se **declaran por el operador**, no se extraen ni verifican del log de MLX. El script no copia archivos de pesos, prompts, respuestas ni rutas completas al manifiesto.

El archivo de registro queda excluido de Git deliberadamente. Para reproducibilidad rigurosa futura guardaremos hashes y versión del modelo base, entorno Python/MLX y reportes comparables; **el registro v0.5 aún no identifica completamente los pesos base y no debe presentarse como reproducción perfecta**. Guarda una copia privada de los adaptadores y datasets, porque los hashes por sí solos no permiten reconstruirlos.

El experimento smoke fue de 2 iteraciones con 7 ejemplos y obtuvo 3/6 tanto en MLX base como en LoRA: no hay evidencia de mejora funcional todavía.


## JOSUÉ v0.6 — candidatos Teacher orientados a fallos

El archivo `teacher_failure_v1.jsonl` añade **12 candidatos** y `failure_contracts.py` sus pruebas Docker. Cubren entradas ausentes, orden, inmutabilidad, validación numérica estricta, fechas, rutas relativas y combinaciones de registros. Se han separado de los seis prompts holdout por ID y texto; eso NO prueba ausencia de filtración semántica.

Los nuevos candidatos necesitan validación real en Docker y revisión humana. Desde la nueva rama:

```bash
python experiments/distillation/combine_teachers.py \
  --inputs experiments/distillation/teacher_refactor_3.jsonl \
           experiments/distillation/teacher_expansion_v1.jsonl \
           experiments/distillation/teacher_failure_v1.jsonl \
  --output local_teachers_v06.jsonl

python experiments/distillation/prepare_sft.py \
  --teacher local_teachers_v06.jsonl \
  --holdout experiments/distillation/benchmark_holdout_v1.jsonl \
  --output-dir local_sft_v06_review \
  --minimum 21
```

Si los 21 candidatos son aceptados, esperamos 17 ejemplos de entrenamiento y 4 de validación. Si alguno falla, el generador rechazará la ejecución. **Todavía no entrenar con este dataset**: queremos al menos 50–100 ejemplos variados revisados y un benchmark adicional independiente. Conserva el adaptador `josue-smoke` y su evaluación original.


## JOSUÉ v0.7 — diversificación de 50 candidatos

`teacher_diverse_v1.jsonl` incorpora **29 referencias propuestas** adicionales: 12 Java 17, 8 SQL SQLite y 9 Python. Junto con las 21 anteriores, son **50 candidatos**, todavía no 50 referencias aprobadas.

El validador `diverse_contracts.py` ejecuta código Java/Python o consultas SQL sobre fixtures dentro de Docker con `--network none`, usuario no privilegiado y límites de recursos. Docker no es una frontera de seguridad perfecta; ejecutar únicamente en un entorno personal aislado, nunca con código no confiable de un repositorio corporativo.

Antes de preparar el dataset:

```bash
python -m unittest discover -s tests -v
python experiments/distillation/diverse_contracts.py --only all
```

Todos los 29 contratos deben reportar `passed`; si falta Docker o imágenes locales, **no** son válidos. SQL se evalúa con SQLite para comprobar semántica y lógica SQL básica, no con Oracle; las diferencias de dialecto quedan explícitamente fuera de alcance.

Para combinar y verificar los 50 casos, usa nombres de salida nuevos:

```bash
python experiments/distillation/combine_teachers.py \
  --inputs experiments/distillation/teacher_refactor_3.jsonl \
           experiments/distillation/teacher_expansion_v1.jsonl \
           experiments/distillation/teacher_failure_v1.jsonl \
           experiments/distillation/teacher_diverse_v1.jsonl \
  --output local_teachers_v07.jsonl

python experiments/distillation/prepare_sft.py \
  --teacher local_teachers_v07.jsonl \
  --holdout experiments/distillation/benchmark_holdout_v1.jsonl \
  --output-dir local_sft_v07_review \
  --minimum 50
```

Si todos aprueban, se esperan 40 ejemplos de entrenamiento y 10 de validación. **No entrenar aún:** revisar los contratos, la calidad de los prompts, duplicados semánticos y especialmente el equilibrio Python/Java/SQL. El programa SFT usa ejemplos de código como respuesta para SQL; un segundo benchmark completamente nuevo sigue pendiente antes de comparar adaptadores. Ninguno de los prompts holdout se incorpora al dataset.


## Benchmark independiente v2 (JOSUÉ v0.8)

`benchmark_holdout_v2.jsonl` contiene seis ejercicios completamente nuevos:
dos Python, dos Java 17 y dos SQLite SQL. Los contratos están en
`holdout_v2_contracts.py` y **solo ejecutan las respuestas en Docker aislado**.
SQL representa SQLite (no Oracle). Son pruebas funcionales puntuales, no una
verificación matemática exhaustiva. No usar jamás estos problemas para SFT/DPO
ni modificar este benchmark después de mirar los resultados sin versionarlo.

Desde la rama v0.8, con `.venv-training`, el modelo MLX local y Docker disponibles:

```bash
python -m unittest discover -s tests -v
python experiments/distillation/compare_mlx_holdout.py \
  --model ./local_models/qwen2.5-coder-3b-4bit \
  --adapter ./local_adapters/josue-smoke \
  --dataset experiments/distillation/benchmark_holdout_v2.jsonl \
  --output local_mlx_compare_v2_smoke.jsonl
```

Para un nuevo adaptador futuro, repite ambos benchmarks con el mismo modelo base,
prompts, Docker e inferencia MLX a temperatura cero. Nunca sobrescribas
`local_mlx_compare_smoke.jsonl` ni `local_adapters/josue-smoke`.

Este benchmark v2 se diseñó después de los 50 candidatos pero antes del próximo
entrenamiento. Eso es una evaluación de transferencia más informativa, **aunque
el diseño ya está inspirado por las áreas donde sabemos que Qwen falla**, por
lo que puede conservar sesgo de selección. Agrega futuras baterías por un
proceso predefinido y compara varias semillas.


Para cualquier dataset preparado **después de crear v2**, protege ambos benchmarks:

```bash
python experiments/distillation/prepare_sft.py \
  --teacher local_teachers_v07.jsonl \
  --holdout experiments/distillation/benchmark_holdout_v1.jsonl \
  --additional-holdout experiments/distillation/benchmark_holdout_v2.jsonl \
  --output-dir local_sft_v08_review \
  --minimum 50
```

Esta protección detecta coincidencias exactas de ID o prompt normalizado; **no sustituye la revisión semántica de posibles duplicados**.
