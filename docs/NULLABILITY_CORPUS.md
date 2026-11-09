# Corpus candidato de nulabilidad: 50 originales + 6 nuevos

Actualización: la ejecución real `ap-7a0c70448fea4e45b6ad44f8d4704df5` completó
**56/56 referencias** y limpieza registrada. Se corrigió el falso INCOMPLETO
del archivo de progreso. Véase [QA de validación real](NULLABILITY_CORPUS_QA_REAL.md).
El bloqueo descrito en la etapa inicial es histórico; las limitaciones de
recursos y la separación del entrenamiento siguen vigentes.

Se creó `experiments/corpora/nullability-corpus-v1/` como versión separada para
verificación completa. No reemplaza el Teacher activo ni está habilitado para SFT.

## Contenido revisado

- `corpus.jsonl`: 56 registros —31 Python, 14 Java y 11 SQLite— con cada ejemplo
  anidado bajo `example`, su origen y `training_eligible: false`.
- `review.json`: revisión técnica de las seis referencias nuevas, hashes y razones
  de admisión únicamente a este snapshot candidato. No declara aprobación humana
  para entrenar. Los 50 originales conservan todo su contenido y sus contratos.
- `manifest.json`: hashes del corpus y revisión, fuentes originales, propuesta,
  exclusión de holdouts y evidencia Docker de origen de los seis ejemplos.

Las seis referencias fueron revisadas dentro de los tipos/entradas de sus contratos:
separación de None y falsy values, conteo de grupos, presencia frente a ausencia,
COUNT sobre NULL, igualdad NULL-safe y CASE para NULL/0/1. No se generaliza a tipos
no especificados ni a otras collations de SQLite. La aprobación técnica permite
crear el candidato, no entrenar con él.

Los nuevos registros siguen exactamente los prompts y referencias de la propuesta;
no se copian mutantes. Se excluyen coincidencias de IDs y prompts normalizados
contra ambos holdouts, además de rechazar duplicados dentro de los 56 registros.
Los benchmarks solo intervienen en esa exclusión y nunca se incorporan al corpus.

## Comandos de operación

La integridad se comprueba sin Docker ni ejecución de código:

```sh
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.corpus check --id nullability-corpus-v1
```

La nueva verificación ejecuta **todas las 56 referencias** dentro del backend local,
no reutiliza una suma de resultados históricos como si fuera una evaluación nueva:

```sh
.venv/bin/python -m josue.autopilot verify-corpus --corpus nullability-corpus-v1
.venv/bin/python -m josue.autopilot report
```

Se espera `passed 56/56`, cero referencias fallidas/sin verificar, finalización
completa y confirmación de limpieza. No se presupone ese resultado: un fallo,
OOM, timeout o error de limpieza impide aprobar el conjunto. La tarea no cambia
la elegibilidad del archivo original, aunque todos sus contratos pasen.

El corpus ya existe. La creación se realizó con el comando reproducible:

```sh
.venv/bin/python -m josue.autopilot.corpus build --proposal nullability-teacher-v1 --id nullability-corpus-v1
```

Repetir `build` con ese ID se rechaza. Una versión posterior requiere un ID nuevo;
no se sobrescriben originales ni se borra una exportación incompleta. El manifiesto
se escribe al final para que las exportaciones parciales fallen al comprobarlas.

## Ejecución, límites e interrupciones

`verify-corpus` acepta únicamente un `--corpus` validado y vuelve a reconstruir y
comparar la procedencia/revisión antes de ejecutar. La lista de comandos e imágenes
es la del backend existente: Docker local, imágenes cacheadas y pinadas, sin red,
usuario sin privilegios, lectura del input de solo lectura y límites de recursos.
No se importan módulos Python del directorio inspeccionado: los adaptadores usan
módulos conocidos del checkout y fixtures de la versión comprobada.

Se mantienen 60 s y 2 ciclos por ejecución y los límites originales, sin aumentar
presupuestos. En este perfil, el presupuesto de datos/evidencia de entrada se reparte
entre validación de procedencia y lectura del snapshot (máximo 8 MiB o el valor
menor de política). Se reserva espacio para inputs, stdout, evento y progreso,
además del scratch del contenedor. Continúan las limitaciones de cuotas del host,
watchdog RSS y confianza en daemon/VM descritas en el manual Docker.

Cada resultado se persiste y sincroniza en un archivo nuevo:
`attempt-<uuid>.corpus-progress.jsonl`, dentro del journal de esa ejecución.
Si se interrumpe, los resultados ya registrados permanecen. El grupo de procesos
y el contenedor se limpian con la misma supervisión y comprobación de propiedad.
El progreso parcial **no** se convierte en un resultado 56/56 ni habilita SFT.

Para reconciliar una ejecución existente, conservando su política y corpus:

```sh
.venv/bin/python -m josue.autopilot run --task verify-corpus --corpus nullability-corpus-v1 --resume ap-ID_REAL --policy config/autopilot-policy.json
```

Un cierre abrupto consume el tiempo restante por precaución. No se amplían los
presupuestos al reanudar ni se combinan resultados parciales entre IDs distintos
para fabricar una ejecución completa. Si no alcanza el tiempo o la memoria,
conservar el fallo para revisar la estrategia; no aumentar límites automáticamente.

El modo predeterminado sigue siendo `audit`; los 50 Teacher activos siguen siendo
los cuatro archivos anteriores. Los lectores Teacher/SFT rechazan el formato
anidado de este corpus, por lo que una promoción/exportación futura requiere un
paso explícito separado. No se crean train/valid ni se entrenan adaptadores.

## Estado de esta etapa

La comprobación de integridad del corpus pasa. Los 56 payloads de contratos se
construyen correctamente sin ejecutar candidatos en el host. Los tests con mocks
validan la puerta 56/56, rechazo de una referencia fallida, interrupción, progreso
y fallos de infraestructura; no son una medición funcional real del corpus.

El intento real `ap-001636e989534d8c88561ac2498bcb87` quedó **blocked** por el socket
Docker de este entorno gestionado, con cero referencias ejecutadas. La verificación
completa real del corpus sigue **NO VERIFICADA**; ejecutar el comando desde la
terminal del usuario con acceso legítimo al Docker local. No se cambiaron permisos.

## Decisión y siguiente etapa

Se eligió un snapshot nuevo y anidado: permite revisar y comprobar el conjunto sin
alterar Teacher ni habilitar entrenamiento. Combinar directamente un corpus plano
omitiría esa separación; reutilizar los estados antiguos no probaría la nueva
versión completa. Se conserva la política de calidad/independencia/economía de
AGENTS.md, sin asignar puntuaciones de beneficio que no se han medido.

Tras una ejecución real completa, revisar hashes, salidas y limpieza de las 56
referencias. Una futura admisión a SFT será otra etapa con trazabilidad propia.
No hay una mejora nueva del modelo demostrada por crear o verificar referencias.
