# Revisión aislada del borde de padding de MLX

Actualización: por petición del usuario se aplicó una corrección local reversible
de máscara y supervisión vacía. Véase [estado aplicado](MLX_PADDING_APPLIED.md)
y [QA](MLX_PADDING_APPLIED_QA.md). Las menciones siguientes a parche no aplicado
describen la etapa anterior. La prueba nativa y el entrenamiento siguen pendientes.

Se reprodujo un desfase en el cálculo de la máscara del código instalado de
mlx-lm 0.32.0, usando sus propias funciones con un adaptador NumPy de CPU. La
comprobación nativa MLX sigue pendiente por falta de acceso a Metal en este entorno.
No se modificó la dependencia ni se entrenó un modelo.

## Qué se comprobó

`default_loss` construye targets con `batch[:,1:]`. Por ello, el target de índice
absoluto j es el token original j. Si una secuencia contiene T tokens reales,
sus targets válidos cumplen `1 <= j < T`, además del límite inferior del prompt.

El código instalado utiliza `steps <= length`. Cuando el batch tiene padding,
eso incluye j=T: el primer padding. Sin padding, el tensor termina antes de ese
índice y el defecto queda oculto. La variante candidata cambia únicamente `<=` a `<`.

| Caso sintético | Targets esperados | Código instalado | Candidato |
| --- | ---: | ---: | ---: |
| 5 tokens, sin padding | 4 | 4 | 4 |
| 5 tokens, con padding | 4 | 5 | 4 |
| 5 tokens, prompt de 3, con padding | 2 | 3 | 2 |
| Batch mixto | 5 | 7 | 5 |
| 325 tokens, offset 209, ancho 353 | 116 | 117 | 116 |

Se probaron nueve escenarios: sin/con padding, sin/con máscara del prompt,
batch mixto, truncamiento, prompt truncado, un único target de respuesta y forma
máxima observada en la auditoría de tokens. Cinco escenarios seleccionan padding
indebidamente; el candidato coincide con el oráculo independiente en los nueve.

Los logits son constantes, de ocho clases, favoreciendo deliberadamente el ID 0
que usa el padding del batching instalado. Así se muestra también un efecto sobre
la pérdida, no solo el contador: en el caso de cinco tokens con padding, el código
instalado produce ~2,26647 frente a ~2,66647 del candidato/oráculo. Son números de
un ejemplo artificial, no métricas de Qwen ni un experimento de entrenamiento.

El caso sin objetivos supervisados tiene contador cero y pérdida indefinida en
ambas variantes. El reporte lo etiqueta `empty_supervision` y evita serializar NaN
como un resultado válido. Debe rechazarse o tratarse explícitamente antes de entrenar;
no se recomienda sustituirlo silenciosamente por una pérdida cero.

## Método y seguridad

La auditoría fija el SHA-256 del archivo trainer instalado:
`0b6027fdb11803e951ceee52c83a81f82daa922ea8c6b7ca6888953461064e8e`.
Solo tras coincidir ese hash extrae las definiciones conocidas `default_loss` e
`iterate_batches`. No ejecuta imports, bucles de entrenamiento u otras definiciones
del archivo. El código compilado es código de dependencia local expresamente
permitido, no código de datasets, modelos, logs o argumentos arbitrarios.

Se construye una copia en memoria de default_loss con exactamente un cambio de
comparación. Se conserva la función original, se ejecutan ambas con arrays pequeños
y se contrasta el resultado con una selección independiente de índices y la fórmula
escalar de entropía cruzada. No hay nn.Module, pesos aprendidos, gradientes u optimizador.

El worker intenta MLX con dispositivo CPU. Su importación necesita inicialmente
acceso al dispositivo Metal en esta instalación y falla en el entorno gestionado.
Ese error queda registrado. El fallback NumPy se identifica explícitamente con
`native_mlx_verified=false`; no se hace pasar por ejecución nativa. La primera
prueba nativa fallida y otro error de aislamiento de imports permanecen en el historial.

La ejecución comprobada `ap-d4bb074dc77a438f9d199935cb474f3c` terminó OK en ese
backend NumPy. Esto confirma el comportamiento de índices/fórmula de las definiciones
instaladas, pero no reemplaza una prueba real del motor MLX. No prueba causalidad de
las regresiones previas ni mejora del modelo.

## Reproducción nativa pendiente

Desde una terminal con acceso legítimo al Metal local:

```sh
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot audit-padding
.venv/bin/python -m josue.autopilot report
```

Para cerrar esa parte, el resultado debe indicar backend **MLX CPU** y
`native_mlx_verified=true`, con nueve escenarios completos y candidato coincidente
con el oráculo. Si vuelve a utilizar NumPy, la comprobación nativa sigue pendiente.
No se debe cambiar permisos o instalar dependencias para ocultar el bloqueo.

La tarea mantiene el worker supervisado del entorno existente: 60 s, 256 MiB de
RSS por muestreo, CPU/tamaño de archivo POSIX y diagnósticos privados separados del
JSON. No aumenta presupuestos ni admite parámetros de modelo/dataset. El default
sigue siendo `audit`. Las cuotas duras integrales del host continúan pendientes.

## Corrección propuesta, sin aplicar

`experiments/proposals/mlx-padding-boundary-v1/` contiene `candidate.patch`,
`proposal.json` y README. El parche se fija a la versión/hash anterior y no se aplicó
a `.venv-training`. Tampoco se activó una función alternativa en el entrenamiento.
Una versión distinta de trainer se rechaza hasta revisar y versionar su allowlist.

La decisión de integrar el cambio como wrapper del proyecto o actualización de
biblioteca debe hacerse después de la comprobación nativa, con revisión separada.
Este documento y el parche no autorizan instalación, modificación de dependencias
ni entrenamiento. La exportación SFT permanece intacta y 512 tokens sigue cubriéndola.
