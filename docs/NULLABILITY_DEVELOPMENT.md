# Casos independientes de None y NULL

Actualización: el usuario completó la validación Docker real: referencias **6/6**
y mutantes rechazados **12/12**, con hashes y limpieza comprobados. Véase
[QA de validación real](NULLABILITY_QA_REAL.md). Los bloqueos y referencias
a validación pendiente descritos abajo corresponden a la etapa anterior;
el dataset fuente sigue siendo de desarrollo y no se promovió a Teacher.

Seis ejercicios **de desarrollo**, separados de Teacher y de los dos holdouts.
No entrenan modelos ni se convierten automáticamente en SFT/DPO.

## Comandos

```sh
cd /Users/jesus.traslavina/personal/josue-local
source .venv/bin/activate
python -m josue.autopilot audit
python -m josue.autopilot verify-dev
python -m josue.autopilot report
```

`verify-dev` usa el JSONL fijo `experiments/development/nullability_v1.jsonl` y
los contratos/mutaciones confiables de `src/josue/autopilot/development.py`.
No acepta `--evidence`, comandos arbitrarios ni un dataset elegido por un modelo.
Mantiene la política original y el mismo backend Docker local, con imagen ya
cacheada y red desactivada. No descarga ni instala dependencias.

Un ciclo explícito y la recuperación usan la interfaz habitual:

```sh
python -m josue.autopilot run --task verify-dev --policy config/autopilot-policy.json
python -m josue.autopilot run --task verify-dev --resume ap-ID_REAL --policy config/autopilot-policy.json
```

Los límites de tiempo, ciclos, memoria, almacenamiento y limpieza son los descritos
en [el backend Docker](AUTOPILOT_SANDBOX.md). El bloqueo de limpieza pendiente se
comparte entre `verify` y `verify-dev`, sin poder esquivarlo cambiando de tarea.
El modo predeterminado sigue siendo `audit`.

## Contenido y alcance

| ID | Contrato independiente | Errores intencionales |
| --- | --- | --- |
| py-dev-null-01 | Aplanar lotes opcionales sin perder valores falsos válidos | Iterar None; filtrar por truthiness |
| py-dev-null-02 | Contar todos los grupos, incluso vacíos o desconocidos | len(None); omitir grupos vacíos |
| py-dev-null-03 | Etiquetar celdas ausentes, nulas o presentes | Confundir ausencia con None; tratar falsos como nulos |
| sql-dev-null-04 | Contar tickets totales, completados y pendientes, incluso tabla vacía | COUNT de columna nullable; SUM vacío devuelve NULL |
| sql-dev-null-05 | Igualdad NULL-safe en un registro de cambios | Usar = para NULL; colisión de un valor centinela |
| sql-dev-null-06 | Etiquetar inspecciones pendientes, rechazadas o aceptadas | Comparar = NULL; confundir 0 con NULL |

Los dominios, firmas, tablas y fixtures se definieron como ejercicios nuevos de
semántica de nulabilidad. No se copiaron soluciones, prompts ni fixtures de los
holdouts. No se introdujeron aquí los problemas reservados de precedencia,
diferencias de conteos, anti-joins o agrupaciones de ventas. Los holdouts y los
cuatro Teacher se leen **solo para exclusión**: IDs y prompts normalizados no
pueden coincidir, ni soluciones exactas de Teacher. La comprobación normaliza
mayúsculas y espacios; no demuestra independencia semántica universal.

Cada fila declara `purpose: development_only`, `training_eligible: false` y
`quality: proposed_reference_pending_docker`. El verificador rechaza filas que
pretendan marcarse como elegibles, IDs inesperados o un conjunto incompleto.
La etiqueta pendiente de la fuente permanece inmutable; cualquier confirmación
se registra en el journal separado, sin editar el dataset.

## Criterio de aceptación

Se ejecutan 18 controles dentro de Docker: **6 referencias y 12 mutantes**. Cada
mutante implementa un defecto concreto y debe terminar como `failed` por el
contrato funcional. El conjunto solo obtiene `ok` si:

1. Las seis referencias pasan sus contratos.
2. Los doce mutantes son rechazados con un fallo funcional.
3. No faltan controles y no hay estados de infraestructura sin resolver.
4. La limpieza de contenedores queda confirmada por el backend y el controlador.

Un timeout, OOM, error de runner o limpieza no verificada **no** cuenta como
mutante rechazado correctamente. Si un mutante pasa, el contrato se considera
insuficiente para ese defecto y la validación falla. Si una referencia falla,
no se promueve ni se oculta el fallo. El summary muestra ambas cuentas por separado.
`failed` en un mutante es el resultado esperado, no una regresión del modelo.

Se registran hashes de datos, archivos excluidos, fuentes, contratos e inputs;
estados, expectativas y resultados permanecen en el journal local. No se asignan
métricas base/LoRA a estas referencias: no proceden de una inferencia del modelo.

## Estado comprobado

Las pruebas unitarias/integración con mocks y las comprobaciones sintácticas pasan.
El intento real `ap-54a43691b1074b37b426b19e1610e4c4` quedó **blocked** por el socket
Docker del entorno gestionado, sin ejecutar referencias ni mutantes.
Por tanto, los seis ejemplos siguen **NO VERIFICADOS funcionalmente** hasta correr
`verify-dev` en una terminal con acceso legítimo al Docker local. La verificación
real previa de los holdouts no certifica automáticamente estos casos nuevos.

La creación de estos controles no demuestra mejora de los pesos. No se modificaron
los 50 Teacher existentes, los benchmarks, los adaptadores o sus resultados.
Ningún archivo se agregó a un corpus de entrenamiento y no se generaron train/valid.

## Decisión de diseño

| Alternativa | Calidad | Independencia | Economía | Decisión |
| --- | --- | --- | --- | --- |
| Añadir referencias directamente a Teacher | Sin evidencia funcional nueva | Local | Bajo costo | Rechazada: faltaría el control previo |
| Casos de desarrollo aislados con mutaciones | Valida referencias y sensibilidad de contratos | Local, backend existente | Sin dependencias ni entrenamiento | Implementada |
| Reutilizar soluciones de holdout | Contamina la evaluación reservada | No satisface separación | Irrelevante | Rechazada |

Conservamos los pesos de evaluación de AGENTS.md (40% calidad, 35% independencia,
25% economía), sin inventar puntuaciones: falta la medición real de los casos nuevos.

## Siguiente etapa

Primero revisar el journal de una ejecución real `verify-dev`: esperamos referencias
6/6 y mutantes rechazados 12/12. Si difiere, corregir referencias o contratos con
evidencia y volver a validar. Después se podrá elaborar una propuesta separada para
un futuro corpus Teacher, manteniendo fuera los benchmarks. No se habilita
entrenamiento ni promoción de adaptadores en esta etapa.
