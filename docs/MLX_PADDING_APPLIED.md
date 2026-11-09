# Corrección local de MLX aplicada — entrenamiento pendiente

Se aplicó la corrección solicitada por el usuario a la instalación local existente
mlx-lm 0.32.0, sin reinstalar paquetes ni entrenar. Se conserva el original en
`local_patches/mlx-padding-guard-v1/trainer.original.py`, junto con intención y
recibo de aplicación. Esa carpeta privada queda excluida de Git.

## Cambios efectivos

1. `default_loss`: el límite superior de la máscara ahora es estricto:
   `steps < lengths[:, 1:]`. Solo se cuentan targets que son tokens reales.
2. `iterate_batches`: antes de crear el tensor y calcular la pérdida, rechaza
   cualquier ejemplo sin targets supervisados tras truncamiento. Se exige
   `min(length, max_seq_length) > max(1, offset)` en cada fila.

La guarda se ejecuta en Python en el iterador, fuera de la pérdida compilada o
diferenciada. No introduce `.item()` ni un branch Python dependiente de tensores
en el loss. Un lote con una fila inválida falla visiblemente; no se descartan filas
ni se devuelve silenciosamente una pérdida cero.

Los nuevos procesos de `mlx_lm` importan esas funciones corregidas desde el archivo
instalado, incluyendo los defaults de train/evaluate. Un proceso ya abierto podría
conservar objetos importados anteriores; la comprobación y cualquier futuro
entrenamiento deben comenzar en procesos nuevos.

| Artefacto | SHA-256 |
| --- | --- |
| Original | `0b6027fdb11803e951ceee52c83a81f82daa922ea8c6b7ca6888953461064e8e` |
| Corregido | `1df3311335bf1eafcaaf63cf4fea4b6686822a4a3802d44cc9449ee342cbdcbd` |

No cambió el número de versión del paquete: es 0.32.0 con una corrección local
identificada por hash. Una futura reinstalación podría sustituirla; el check falla
si la fuente se desvía de esos dos cambios exactos.

## Evidencia y comprobación

```sh
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.mlx_patch check
.venv/bin/python -m josue.autopilot audit-padding
```

La aplicación se realizó con `python -m josue.autopilot.mlx_patch apply`, una operación
separada de las auditorías automáticas, tras la petición explícita del usuario.
El original y la intención se persisten antes del reemplazo atómico del archivo;
el recibo se crea después de verificar el resultado. Una transacción parcial o una
fuente desconocida se bloquea para inspección, sin sobrescribir copias anteriores.
Repetir apply sobre una instalación correcta solo comprueba su recibo y hashes.

La auditoría valida la fuente por inversión de los dos cambios conocidos y exige
que el resultado coincida con el hash original fijado en código. No acepta una
bandera del recibo como autorización para ejecutar otra fuente. Se compilan solo
las dos definiciones permitidas; la comparación antigua se conserva en memoria
como control de regresión, sin volver a instalar el bug.

Ejecución posterior a la corrección: `ap-6e34a9342d1e4fa68870c999f41b28a8`.
Nueve escenarios de NumPy CPU, cero targets de padding extra y rechazo correcto
al quedar el prompt sin respuesta supervisada. Para la forma de 325 tokens:
**116 targets instalados y 116 esperados**, frente a 117 en el baseline anterior.
La pérdida de logits sintéticos coincide con el oráculo escalar en los casos válidos.

**La comprobación nativa sigue pendiente:** este entorno no puede inicializar
Metal, incluso antes de seleccionar CPU. El fallback está etiquetado con
`native_mlx_verified=false` y registra el error; no se presenta como prueba nativa.
Desde la terminal del usuario, el resultado de audit-padding debe indicar:

- Corrección instalada: True.
- Máscara coincide: True y supervisión vacía rechazada: True.
- Backend MLX CPU y `MLX nativo verificado: True`.

Si vuelve a usar NumPy, no queda cerrada esa validación. Los límites de 60 s y
256 MiB de la auditoría se conservan; no se solicita ni habilita acceso extra a Metal.

El diff completo aplicado y sus metadatos están en
`experiments/proposals/mlx-padding-guard-applied-v1/`. La propuesta anterior de
solo una línea permanece intacta como historia; el cambio aplicado incluye además
la guarda de supervisión vacía.

## Recuperación y siguiente paso

`mlx_patch check` comprueba fuente, copia original, intención y recibo. Si algo no
coincide, detener el flujo y conservar los artefactos. No hay rollback ni reparación
automática: la copia permite una restauración revisada, sin borrar la evidencia.
No mezclar un upgrade del paquete con esta corrección sin otra revisión/versionado.

No se tocaron modelos, adaptadores, datos SFT o benchmarks. La comprobación de la
exportación 45/11 sigue pasando. No se calcularon gradientes ni se cargaron pesos.

Después de verificar la ruta nativa se podrá proponer el entrenamiento experimental.
Aún falta concretar y autorizar su presupuesto y salida nueva de adaptador: los
256 MiB del Autopilot actual son de auditorías y no autorizan cargar un modelo 3B.
No se aumentó esa política ni se inició entrenamiento. El ajuste de memoria/tiempo
de entrenamiento sigue NO MEDIDO; la corrección tampoco demuestra mejora del modelo
ni causalidad de las regresiones anteriores.
