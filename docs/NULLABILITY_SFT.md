# Exportación SFT experimental de nulabilidad v1

Exportación local `local_sft_nullability_v1/` preparada desde el corpus candidato
56/56, sin entrenamiento ni carga de un modelo. La carpeta es privada (0700) y
queda excluida de Git por la regla existente `local_sft_*/`.

## Archivos y reparto

| Lenguaje | train | valid | Total |
| --- | ---: | ---: | ---: |
| Python | 25 | 6 | 31 |
| Java | 11 | 3 | 14 |
| SQLite | 9 | 2 | 11 |
| Total | **45** | **11** | **56** |

Los seis candidatos nuevos aportan cuatro ejemplos a train y dos a valid. Cada
origen/lenguaje está representado en ambos conjuntos. Los originales activos siguen
siendo 50; la exportación no modifica ni sustituye ese corpus o sus manifiestos.

- `train.jsonl` y `valid.jsonl`: filas con una única clave `messages` y los roles
  `system`, `user`, `assistant`, en ese orden. Prompt y solución se conservan
  íntegros, sin truncamiento, instrucciones de contrato ni fuentes de mutantes añadidas.
  Se utiliza el formato chat del preparador MLX existente; no se ejecutó MLX para
  comprobar tokenización, plantillas o entrenamiento.
- `audit.jsonl`: 56 registros con ID, split, índice de fila desde 0, lenguaje,
  origen, hashes de registro/prompt/referencia y vínculo al control Docker real.
- `manifest.json`: política de reparto, semilla, conteos, hashes, corpus y evidencia
  de validación, exclusión de ambos holdouts y estado `prepared_not_trained`.
- `README.md`: descripción autocontenida y alcance de la exportación.

## Comprobación y reproducción

La exportación ya existe. Para comprobarla sin sobrescribir nada:

```sh
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.sft check --id nullability_v1
```

El comando utilizado para crearla fue:

```sh
.venv/bin/python -m josue.autopilot.sft build --id nullability_v1 --corpus nullability-corpus-v1 --run ap-7a0c70448fea4e45b6ad44f8d4704df5 --seed 42
```

Repetir `build` con el mismo ID se rechaza. Para otra versión se requiere otro ID;
no se sobrescribe, repara ni elimina la anterior. Los archivos se crean de forma
exclusiva y el manifiesto se escribe al final: una exportación interrumpida no pasa
`check`. El ID solo permite caracteres seguros y la salida fija es `local_sft_<id>`
en la raíz elegida explícitamente. No hay comandos de shell, instalación, red,
Docker, modelos o entrenamiento en este módulo.

## Determinismo y separación

La semilla 42 participa en rankings SHA-256 por ID. Primero se reparte el objetivo
aproximado de 1/5 de validación entre lenguajes mediante restos mayores (Hamilton),
y después entre orígenes dentro de cada lenguaje. Los empates usan orden léxico.
Cada estrato se ordena por hash y se asigna su cuota; al final se ordenan train y
valid mediante rankings independientes. No depende del orden original del JSONL
ni del generador aleatorio de una versión de Python.

La política de esta versión rechaza IDs, prompts normalizados o referencias
normalizadas duplicadas en el corpus. No los divide arbitrariamente ni los elimina
silenciosamente. Si aparece un duplicado en una versión futura, debe revisarse su
agrupación/deduplicación antes de exportar. Los conjuntos resultantes no comparten
ninguno de esos valores exactos normalizados.

Los dos benchmarks reservados se vuelven a leer solo para comprobar exclusión y
hashes. Sus prompts, respuestas y contratos no se agregan a los archivos SFT.
La normalización de mayúsculas/espacios es una guarda conservadora de coincidencias
exactas, no una prueba de independencia semántica ni de ausencia de paráfrasis.
`valid` es una partición interna pequeña, no el benchmark final de generalización.

## Admisión por evidencia

La exportación exige la ejecución específica `verify-corpus` vinculada al mismo
ID y hash del corpus. Revalida:

1. Resultado completo 56/56, cero fallos/sin verificar y estado correcto de cada
   referencia, sin aceptar solo los contadores del resumen.
2. Configuración del run, hash canónico del resultado y manifiesto del corpus.
3. Coincidencia de cada referencia, contrato y payload retenido con su control.
4. Registro de progreso completo e idéntico a los resultados finales.
5. Imágenes pinadas y soporte declarado de límites en el preflight registrado.
6. Eliminación de cada contenedor y confirmación independiente de limpieza final.
7. Integridad de la cadena de propuesta/desarrollo y exclusión de ambos holdouts.

Todo esto usa artefactos ya persistidos. No vuelve a ejecutar Docker ni certifica
el estado actual del daemon. Los hashes acreditan integridad respecto al journal
local confiable, no autenticidad frente a un atacante que pueda reescribir todo.
El hash del exportador se guarda como dato histórico; `check` reconstruye el reparto
y compara el contenido completo de todos los archivos con la política versionada.

Las entradas de datos/evidencia están acotadas en conjunto a 8 MiB, repartidas entre
comprobación de procedencia y lectura del journal/exportación. La cota no es una
cuota dura de RAM del kernel. Se conservan las limitaciones generales de Autopilot.

## Alcance y pendientes

El usuario autorizó preparar los datos, no entrenar. El manifiesto conserva
`training_authorized: false`, `training_performed: false` y `model_loaded: false`.
El estado inmutable pendiente/no elegible de los snapshots anteriores no se edita:
la evidencia posterior y esta exportación representan etapas nuevas y separadas.

No se crearon pesos/adaptadores ni se modificaron main, fuentes, holdouts o resultados.
Los conteos de tokens son **NO MEDIDO**; no se truncaron ni tokenizaron muestras.
La compatibilidad comprobada es la estructura JSONL/messages y su correspondencia
exacta con las referencias verificadas, no una ejecución de entrenamiento MLX.

Las 56 referencias aprobadas no demuestran mejora de Qwen o LoRA. Antes de un
entrenamiento futuro habrá que inspeccionar tokenización/longitudes y definir
configuración, recursos, presupuesto y evaluación, con autorización separada.
Este documento no autoriza ni inicia ese entrenamiento.
