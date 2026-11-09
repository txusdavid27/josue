# Verificación de respuestas guardadas en Docker

Actualización: la primera ejecución Docker real se completó desde la terminal
del usuario. Resultado y comprobación de hashes/limpieza en
[QA de ejecución real](AUTOPILOT_QA_REAL.md). Las menciones a bloqueo
y NO VERIFICADO de este documento describen el estado anterior.

Continuación de Autopilot v0.9, 2026-10-25. Añade `verify` sin cambiar los scripts
anteriores, los contratos, los holdouts, los Teacher ni el modo predeterminado.
No genera respuestas ni carga modelos. El adaptador necesita el checkout con
`experiments/distillation` disponible, como en la instalación editable actual. Los ejemplos de mocks no son mediciones de
calidad de los modelos reales.

## Uso

```sh
cd /Users/jesus.traslavina/personal/josue-local
source .venv/bin/activate
python -m josue.autopilot audit
python -m josue.autopilot verify --evidence local_mlx_compare_v2_20iters.jsonl
python -m josue.autopilot report
```

También se admite el ciclo explícito:

```sh
python -m josue.autopilot run --task verify --evidence local_mlx_compare_v2_20iters.jsonl --policy config/autopilot-policy.json
```

`--evidence` admite únicamente un nombre `local_mlx_compare*.jsonl` en la raíz
del repositorio. Se exigen las respuestas originales, no solo estados `passed`:
pares base/LoRA completos, IDs únicos y exactamente los de uno de los dos holdouts.
Los nuevos resultados no sobrescriben los anteriores. Se guardan en el journal
privado de cada intento, con hashes de evidencia, benchmark, candidato, inputs,
contratos e IDs de imágenes. Se mantiene `evaluate` como análisis histórico.

La verificación nueva puede contradecir los estados antiguos; conserva ambos.
Solo se comparan métricas cuando todos los contratos se ejecutan completamente.
Timeout, OOM, problemas de infraestructura y limpieza sin confirmar no se cuentan
como una evaluación funcional completa. Se detiene tras errores de infraestructura
consecutivos según la política o ante un error de limpieza.

## Precondiciones y estado real

Se usa exclusivamente `unix:///var/run/docker.sock`, sin heredar `DOCKER_HOST`,
contextos remotos ni configuración personal de Docker. No se arranca Docker Desktop,
instalan dependencias ni descargan imágenes automáticamente. El binario debe existir
en `/usr/local/bin/docker`, `/opt/homebrew/bin/docker` o `/usr/bin/docker`.

El preflight exige daemon Linux con soporte declarado de límites de memoria, swap,
CPU y PIDs. Las imágenes `python:3.11-alpine` y/o `eclipse-temurin:17-jdk` deben estar
ya disponibles localmente. Se resuelven sus IDs y se utilizan esos IDs concretos;
no se permite pull ni una imagen arbitraria de un modelo o dataset.

**En esta sesión:** el cliente existe, pero el entorno devuelve `permission denied`
al conectar con el socket. `verify` lo registra como **blocked**, devuelve código 1
y no ejecuta candidatos. La ejecución Docker real queda **NO VERIFICADA**. Las
pruebas de comandos y ciclo de vida usan un daemon simulado. No se modificaron
permisos del socket, configuración de Docker ni límites presupuestarios.

## Diseño y alternativas

| Alternativa | Calidad verificable | Independencia | Economía | Decisión |
| --- | --- | --- | --- | --- |
| Ejecutar candidatos en el host | Incumple aislamiento | Local | Sin dependencias | Rechazada por seguridad |
| Adaptador Docker sobre contratos existentes | Lógica y ciclo de vida probados con mocks; ejecución real pendiente | Local, imágenes precargadas | Reutiliza infraestructura existente | Implementada con bloqueo si falta soporte |
| Servicio externo de ejecución | NO VERIFICADO | Requiere salida de datos | Costo NO MEDIDO | Fuera de autorización |

La ponderación de AGENTS.md es calidad 40%, independencia 35%, economía 25%.
No se asignan puntuaciones numéricas porque faltan mediciones comparables de
seguridad y rendimiento; los requisitos de privacidad e integridad son obligatorios.

Los contratos se toman de los módulos conocidos del proyecto que contiene el
paquete Autopilot, nunca de módulos Python encontrados en `--root`. Se reutilizan
sus fixtures y extractores. El contenido del candidato solo forma parte de archivos
montados de solo lectura. La shell del contenedor recibe texto fijo de la lista
permitida, sin interpolar instrucciones del candidato. El host nunca evalúa,
compila ni ejecuta el código guardado del modelo.

Cada contenedor lleva un nombre y label derivados del UUID del intento. Se crea,
se inspecciona antes de arrancar, se adjunta a su salida, se inspecciona su estado
y se elimina. Se comprueba la propiedad antes de cualquier eliminación. Un
contenedor de otra ejecución o con labels discordantes nunca se borra ni arranca.
El controlador padre comprueba otra vez la limpieza tras finalizar o matar al worker.

## Recursos y límites efectivos

- `--network none`, `--read-only`, `--cap-drop ALL`, `no-new-privileges`,
  usuario `65534:65534`, sin socket Docker dentro del contenedor.
- Memoria y swap total limitados a la mitad de `ram_mb`; con los valores originales,
  128 MiB para el contenedor. El watchdog RSS del worker utiliza los otros 128 MiB.
  Esta partición no aumenta el presupuesto. Java puede agotar esa memoria: se
  registra como fallo, sin aumentar cuotas automáticamente.
- Una CPU, 64 PIDs, core dumps desactivados, 128 archivos abiertos y tamaño máximo
  de archivo de 1 MiB dentro del contenedor.
- `/work` y `/tmp`: tmpfs de 1 MiB cada uno, `noexec,nosuid,nodev`; `/dev/shm`: 64 KiB.
  Estas reservas se descuentan del presupuesto de almacenamiento antes del intento.
- Logs persistentes de Docker desactivados (`--log-driver none`). La salida adjunta
  se drena por pipe con cota de 8 KiB; el exceso mata el cliente y activa limpieza.
- Comandos de control Docker con salida máxima de 64 KiB y timeout de hasta 10 s,
  siempre dentro del tiempo restante del intento.
- Los inputs privados retenidos, la salida del worker y el evento tienen cada uno
  una capacidad calculada a partir del espacio disponible, reservando espacio para
  registrar fallos. No se escriben payloads de tamaño ilimitado.

La limpieza tiene hasta tres comandos con 2 segundos de reserva de emergencia
cada uno, incluso después de agotar el tiempo normal. Ese margen está codificado,
no lo decide ningún modelo, y puede prolongar la cancelación. El tiempo se registra.

**Límites que siguen pendientes:** la memoria del controlador y de los procesos
cliente Docker no está incluida en una cuota dura integral. El RSS del worker es
muestreado. El presupuesto del store es lógico, no una cuota de filesystem del host.
Las imágenes preexistentes y el almacenamiento interno del daemon no forman parte
del store; el daemon y su VM son infraestructura confiable. La limpieza tras la
muerte abrupta del controlador requiere reconciliación posterior. No se afirma
seguridad absoluta de Docker ni cumplimiento integral para cargas hostiles.

## Recuperación y limpieza pendiente

Antes de pedir a Docker que cree un contenedor, se persiste
`attempt-<uuid>.container-intent.json`. Al confirmar limpieza desde el controlador,
se crea `attempt-<uuid>.cleanup.json`. Son archivos nuevos e inmutables.

Si existe intención sin confirmación, `report` muestra `LIMPIEZA PENDIENTE` y se
bloquean nuevas ejecuciones `verify` sin reanudación. `audit`, `evaluate` y `report`
siguen disponibles. No se borra el journal para ocultar el bloqueo.

Para reconciliar los contenedores del intento original, sin aumentar tiempo/ciclos:

```sh
python -m josue.autopilot run --task verify --evidence local_mlx_compare_v2_20iters.jsonl --resume ap-ID_REAL --policy config/autopilot-policy.json
```

Solo inspecciona y elimina contenedores con la propiedad exacta del intento
registrado; si no puede comprobarlo, conserva el bloqueo. Un cierre sin evento final
consume el presupuesto restante. Si el motivo terminal fue `cleanup_failed`, la
reanudación reconcilia la limpieza pero no reactiva la evaluación: queda conservado
ese resultado y puede iniciarse otra ejecución después de resolver el pendiente.

El lock impide dos controladores simultáneos; no impide modificaciones externas del
filesystem ni sustituye aislamiento del host. No ejecutar un segundo controlador
sobre otra copia del store para esquivar una limpieza pendiente.

## Pruebas

```sh
.venv/bin/python -m unittest discover -s tests -p test_autopilot_sandbox.py -v
.venv/bin/python -m unittest discover -s tests -q
```

Se prueban fixtures de los 12 contratos, candidato que intentaría escribir en el
host, imágenes cacheadas/pinadas, límites y flags, permisos, propietario discordante,
OOM, timeout, flooding de salida, limpieza fallida, interrupción y reconciliación.
Los tests generan sus respuestas simuladas en directorios temporales y no dependen
de modelos, Docker ni archivos locales ignorados por Git.
