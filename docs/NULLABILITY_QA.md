# INFORME QA — JOSUÉ: desarrollo independiente de nulabilidad

Actualización: el usuario completó la validación Docker real: referencias **6/6**
y mutantes rechazados **12/12**, con hashes y limpieza comprobados. Véase
[QA de validación real](NULLABILITY_QA_REAL.md). Los bloqueos y referencias
a validación pendiente descritos abajo corresponden a la etapa anterior;
el dataset fuente sigue siendo de desarrollo y no se promovió a Teacher.

**Objetivo:** preparar controles independientes para None/NULL antes de plantear
cambios en un corpus Teacher o en el entrenamiento, manteniendo reservados los
holdouts y preservando resultados anteriores.

**Cambios realizados:** nuevo dataset de desarrollo
`experiments/development/nullability_v1.jsonl` con seis referencias propuestas;
nuevo módulo `src/josue/autopilot/development.py` con contratos, doce mutantes,
exclusión de solapamientos y puerta de aceptación. Integración de `verify-dev` en
CLI, worker y supervisor existentes; constantes compartidas para tareas Docker.
Nueva suite `tests/test_autopilot_development.py`, manual
`docs/NULLABILITY_DEVELOPMENT.md`, README y este informe.
Rama `feat/autopilot-v0.9`. Sin modificaciones de main, verificadores anteriores,
benchmarks reservados, Teacher existentes, adaptadores o resultados originales.

**Validación:** `.venv/bin/python -m unittest discover -s tests -q`: **141 pruebas
aprobadas**, 15 nuevas frente a las 126 anteriores. Incluyen guardas de exclusión
normalizadas, separación de Teacher, entradas incompletas/duplicadas, sintaxis sin
ejecutar referencias en host, construcción de payloads y estados del gate mediante
mocks. Un mutante que sobreviva, una referencia que falle o un timeout no pueden
convertirse en un resultado aprobado. Se conserva la supervisión/limpieza de Docker
con la misma partición de recursos y bloqueo compartido con `verify`.
Persisten ResourceWarning de SQLite del componente anterior; no causan fallo.
`git diff --check` pasa y no hay diff en `experiments/distillation`.

La auditoría real `ap-9bb9a374e60e402aa8c0b8359cc026e8` termina OK con los **50 Teacher**
originales. El intento real `verify-dev` `ap-54a43691b1074b37b426b19e1610e4c4` termina
**blocked** por `permission denied` al socket local Docker. Cero referencias o
mutantes ejecutados en ese intento; no hay limpieza pendiente registrada.
Por tanto, las referencias nuevas están **NO VERIFICADAS funcionalmente**.
La aprobación de la ruta normal Docker del holdout anterior se conserva como
evidencia histórica, pero no certifica este nuevo conjunto.

**Evidencia reproducible:** SHA-256 del JSONL nuevo:
`1f1095f64a4b26753cb35ed074c33c33b111216f085daae1f2bc4712d5d3c791`.
La carga valida seis casos y registra seis manifiestos de exclusión, correspondientes
a los cuatro Teacher originales y los dos holdouts. No hay coincidencias exactas
normalizadas de prompts/IDs ni soluciones exactas de Teacher. Esto no demuestra
independencia semántica universal; los dominios y contratos se documentan para
revisión humana.

**Rendimiento:** auditoría de esta sesión ~0,057 s por worker. Preflight bloqueado
~0,176 s. Rendimiento real de los 18 controles y comparación controlada antes/después:
NO MEDIDO. No se midieron inferencia, energía o GPU.

**Independencia:** biblioteca estándar, sin dependencias nuevas ni servicios
externos. Solo se usa la imagen Python ya precargada del backend existente; red
Docker desactivada. No se instalaron dependencias, descargaron imágenes o cambiaron
permisos del socket.

**Economía:** gasto externo 0; no se aumentaron tiempo, ciclos, memoria o
almacenamiento. Se mantienen 60 s, 2 ciclos, 256 MiB de política (128 MiB del
contenedor y el resto para watchdog RSS del worker en tareas Docker) y 16 MiB del
store, con las limitaciones de alcance ya documentadas. Electricidad: NO MEDIDO.

**Aprendizaje:** se crearon casos y procedimientos, no se actualizaron pesos.
Cada fila es `development_only`, `training_eligible: false` y referencia pendiente.
No se generaron archivos train/valid ni se añadieron ejemplos a Teacher. Los 18
controles propuestos son seis referencias más doce versiones incorrectas
intencionales, no respuestas base/LoRA ni una mejora del modelo.

**Riesgos:** faltan ejecuciones Docker reales de estos controles. Las pruebas con
mocks validan orquestación y clasificación de resultados, no la corrección funcional
de las seis referencias. Se conservan las limitaciones de watchdog por muestreo,
cuota del host/controlador/clientes incompleta y confianza en daemon/VM. Docker no
es una frontera absoluta de seguridad. Los ejemplos solo cubren tipos/entradas de
sus contratos; no pretenden una política universal de nulabilidad.

**Resultado:** APROBADO CON LIMITACIONES para propuesta de desarrollo, exclusión,
integración y pruebas offline. Referencias y sensibilidad real de los contratos:
NO VERIFICADO hasta obtener referencias 6/6 y mutantes rechazados 12/12 en Docker,
con limpieza confirmada.

**Siguiente acción recomendada:** ejecutar `python -m josue.autopilot verify-dev`
en la terminal con acceso legítimo al Docker local; revisar el journal completo.
Si falla una referencia o sobrevive un mutante, corregir el conjunto de desarrollo
con evidencia antes de elaborar una propuesta separada de Teacher. Mantener fuera
los holdouts y conservar deshabilitados entrenamiento y promoción de adaptadores.
