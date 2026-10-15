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
