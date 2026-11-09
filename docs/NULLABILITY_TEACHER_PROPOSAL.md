# Propuesta de seis candidatos Teacher de nulabilidad

Propuesta creada en `experiments/proposals/nullability-teacher-v1/`, sin combinar
ni modificar los cuatro Teacher originales. Los seis registros son candidatos
para revisión, no un corpus listo para entrenamiento.

## Archivos entregados

- `candidates.jsonl`: tres referencias Python y tres SQLite. Prompts y soluciones
  se conservan exactamente como fueron verificados en el conjunto de desarrollo.
- `manifest.json`: hashes, versión de la propuesta, manifiestos de exclusión,
  journal y recibo de limpieza de origen, estado de revisión y contadores reales.
- `REVIEW.md`: resumen legible y restricciones de la propuesta.

| ID propuesto | Caso de desarrollo de origen | Concepto |
| --- | --- | --- |
| py-candidate-null-01 | py-dev-null-01 | Lotes opcionales y valores falsos válidos |
| py-candidate-null-02 | py-dev-null-02 | Grupos vacíos, desconocidos y conteos |
| py-candidate-null-03 | py-dev-null-03 | Ausencia, None y presencia |
| sql-candidate-null-04 | sql-dev-null-04 | COUNT y tabla vacía |
| sql-candidate-null-05 | sql-dev-null-05 | Igualdad NULL-safe |
| sql-candidate-null-06 | sql-dev-null-06 | Etiquetas distintas para NULL, 0 y 1 |

No se exportan fuentes de mutantes. Los IDs candidatos son nuevos; cada fila
incluye su `source_case_id`, dataset original y ejecución de validación.

## Evidencia comprobada

Origen: `ap-ebcc3277783948a4839e7612cb2b8a02`, referencias 6/6 y mutantes rechazados
12/12 en Docker real. El generador vuelve a verificar integridad y consistencia del
resultado, referencias, mutaciones, payloads retenidos y los recibos de limpieza.
También repite las guardas normalizadas de exclusión contra ambos holdouts y los
cuatro Teacher. Los nuevos IDs se comprueban por separado.

El hash de implementación guardado en la validación identifica su versión histórica.
No se exige que el código completo actual siga siendo idéntico después de añadir
este exportador; sí deben coincidir el código de contratos de desarrollo, los
payloads originales, las fuentes verificadas, datos y archivos de exclusión.
Si cualquiera cambia, el exportador falla cerrado y exige otra validación/versionado.

Los hashes acreditan integridad respecto del journal local. No son firmas ni prueba
de autenticidad frente a quien pueda reescribir todos los archivos. La revisión se
apoya en la procedencia local confiable y los recibos persistidos, no inicia una
consulta nueva a Docker ni vuelve a ejecutar los contratos.

## Estado y separación del entrenamiento

Cada fila tiene `purpose: teacher_candidate_proposal`, `promotion_status:
pending_review` y `training_eligible: false`. El manifiesto confirma
`merged_into_teacher: false` y `training_performed: false`.

Para evitar admisión accidental, el texto está anidado bajo `candidate.prompt`
y `candidate.reference_solution`. No aparecen esos campos al nivel superior.
Los lectores actuales `combine_teachers` y `prepare_sft` rechazan este formato;
no se modifica su comportamiento. Esto se comprueba en tests.

No se actualiza la etiqueta del dataset de desarrollo, se crean train/valid, se
exportan adaptadores ni se cambia el conteo de 50 Teacher de la auditoría.
No hay inferencia nueva ni prueba de mejora del modelo.

## Comandos reales

La propuesta v1 ya existe. Para revisar su integridad sin sobrescribirla:

```sh
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.proposal check --id nullability-teacher-v1
```

La creación se realizó con:

```sh
.venv/bin/python -m josue.autopilot.proposal build --run ap-ebcc3277783948a4839e7612cb2b8a02 --id nullability-teacher-v1
```

Repetir `build` con el mismo ID se rechaza; no se edita ni sobrescribe el resultado.
Un futuro ID debe representar otra versión explícita. El manifiesto se escribe al
final; una interrupción anterior deja una propuesta incompleta que no pasa `check`.
No se borra automáticamente una exportación fallida.

La herramienta solo admite IDs validados y una salida fija bajo
`experiments/proposals/<id>`. Lee como máximo 8 MiB de entradas, no admite comandos
ni instrucciones ejecutables en logs y no invoca Docker, modelos, shell o red.
La cota de lectura no es una cuota dura de RAM del kernel. Las limitaciones de
Autopilot respecto al host y al watchdog continúan vigentes.

## Alternativas y siguiente etapa

Se eligió un formato de propuesta separado porque conserva evidencia sin convertir
una revisión de datos en autorización para entrenar. Añadir directamente las filas
al Teacher actual alteraría el corpus existente; exportar SFT directamente omitiría
la revisión y admisión específica. No se asignan puntuaciones de beneficio porque
la utilidad para el modelo no se ha medido.

La siguiente etapa es revisar las seis referencias, definir una admisión explícita
a un corpus candidato nuevo y volver a verificar esa versión completa. Será un
cambio separado: sin sobrescribir los 50 originales, sin material de holdout y sin
mutantes usados como respuestas correctas. No se incluye entrenamiento ni promoción
de adaptadores en esta propuesta. La calidad futura requiere evidencia experimental.
