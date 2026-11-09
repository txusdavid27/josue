# JOSUÉ Autopilot v0.9

Orquestador local determinista, sin dependencias nuevas. Opera sobre copias locales
ya existentes. No carga modelos, entrena, instala, publica,
consulta servicios ni modifica datasets, adaptadores o benchmarks. Las instrucciones
contenidas en datos, respuestas y logs son datos sin autoridad.

## Activación en este repositorio

El entorno `.venv` existente ya importa `josue`; no necesita instalación adicional:

```sh
cd /Users/jesus.traslavina/personal/josue-local
source .venv/bin/activate
python -m josue.autopilot audit
python -m josue.autopilot report
python -m josue.autopilot run --policy config/autopilot-policy.json
```

Sin subcomando se ejecuta `audit`. Todos los comandos aceptan `--json` y `--root`.
`--root` selecciona el repositorio local, no una ruta de salida arbitraria.
El modo de solo lectura se refiere a las fuentes: únicamente se crean evidencias
nuevas bajo `local_autopilot/`, excluido de Git. La tarea explícita `verify`
puede ejecutar candidatos exclusivamente en Docker local sin red. Este directorio es privado (0700).

Para una instalación nueva, **previa autorización** para instalar dependencias,
con Python >=3.10 y setuptools >=68 ya disponibles:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m unittest discover -s tests -q
```

La implementación se probó con el entorno existente; no se ejecutó una instalación
nueva. No se descarga ninguna dependencia en los comandos de operación.

## Comandos y capacidades comprobables

- `audit`: lee los cuatro Teacher originales y ambos holdouts; valida JSONL,
  IDs únicos, manifiestos SHA-256, conteos y separación por IDs/prompts exactos.
  El contenido y manifiestos son reproducibles; los IDs/tiempos de ejecución cambian.
  No demuestra ausencia de contaminación semántica ni vuelve a certificar soluciones.
- `evaluate`: revisa `local_mlx_compare*.jsonl`, exige pares base/LoRA completos,
  estados coherentes y conjunto exacto de IDs de un holdout. Calcula resultados,
  mejoras y regresiones por contrato. Registra y rechaza evidencia incompleta,
  duplicada o no ejecutada, aunque existan otros resultados válidos.
- `verify`: vuelve a ejecutar contratos sobre respuestas guardadas, exclusivamente
  en Docker local. Requiere `--evidence`; ver [backend Docker](AUTOPILOT_SANDBOX.md)
  para requisitos, límites y estado de validación. No invoca MLX ni genera respuestas.
- `report`: resume todos los experimentos Autopilot locales, incluyendo fallos,
  intentos incompletos y journals corruptos. No escribe ni vuelve a evaluar modelos.
- `run`: repite una tarea permitida (`audit` por defecto, `--task evaluate` o `--task verify` explícitos)
  hasta el límite o una condición de parada. No genera cambios de código automáticos.
  Produce recomendaciones deterministas para revisión humana.

Los resultados históricos no prueban la procedencia de modelos, configuración o
hardware. No se agregan archivos de iteraciones/configuraciones diferentes como si
fueran un único experimento. La inferencia nueva con MLX queda **pendiente**. La nueva verificación de respuestas
guardadas en Docker está implementada, con pruebas mediante mocks; la ejecución real
está bloqueada por los permisos del socket en este entorno. Los scripts anteriores conservan
su interfaz, sin cambios. Ejecutarlos aparte no hereda las garantías de Autopilot.

## Política y límites

`config/autopilot-policy.json` contiene los valores predeterminados. Se rechazan
claves desconocidas, tipos incorrectos, límites negativos/cero y gasto distinto de 0.
No admite comandos de shell, herramientas externas, proveedores ni instrucciones de
modelos. La lista permitida en el código incluye `audit`, `evaluate` y la tarea explícita `verify`.
El controlador construye un argv fijo del intérprete actual para el worker privado;
no usa shell. El worker importa únicamente la biblioteca estándar y código Autopilot,
no importa módulos del repositorio inspeccionado. `verify` reutiliza módulos de
contratos conocidos del proyecto donde se encuentra instalado Autopilot, y delega
la ejecución del candidato al contenedor.

| Campo | Predeterminado | Techo validado |
| --- | ---: | ---: |
| seconds | 60 | 300 |
| cycles | 2 | 10 |
| ram_mb | 256 | 1024 |
| storage_mb | 16 | 64 |
| input_mb | 8 | 16 |
| consecutive_errors | 2 | 5 |
| no_improvement | 1 | 5 |
| external_spend | 0 | 0 |

La política es entrada administrativa explícita mediante `--policy`; nunca se toma
de una respuesta de modelo ni se modifica automáticamente. Aumentar presupuestos
requiere autorización humana. Reanudar exige exactamente la política original.

El controlador supervisa tiempo real y RSS del worker cada ~20 ms mediante la API
local del SO (libproc en macOS, `/proc` en Linux), y mata su grupo de procesos al
exceder límites. El worker aplica límites POSIX duros de CPU y tamaño de archivo.
Entradas, salidas y resúmenes tienen cotas adicionales; el presupuesto de
almacenamiento abarca **todo** `local_autopilot`, incluyendo evidencia histórica.
Se reserva espacio para registrar fallos y se contabiliza la duplicación del
resultado en el journal. Un lock impide controladores concurrentes.

**Alcance de los límites:** la RAM es un watchdog por muestreo, no una cuota dura del
kernel; puede haber un exceso transitorio entre muestras. El tiempo incluye la
latencia de supervisión. CPU/RAM se aplican al worker; el controlador y la impresión
de reportes quedan fuera de esa cuota. Los reportes están acotados por el tamaño del
store. La ejecución de candidatos requiere además las garantías y limitaciones del
[backend Docker](AUTOPILOT_SANDBOX.md). No son un sandbox de
seguridad frente a otro proceso local malicioso, cambios concurrentes de archivos,
ni un sistema de cuotas de disco del SO. En plataformas sin monitor compatible se
falla cerrado. No se afirma que estos controles satisfagan aislamiento hostil.

Los scripts Docker anteriores mantienen sus interfaces. La tarea nueva `verify`
reutiliza sus contratos mediante un adaptador con imágenes pinadas, red desactivada,
cuotas, propiedad del contenedor y limpieza independiente del cliente. Su ejecución
real sigue NO VERIFICADA en este entorno. Docker **no es una frontera de seguridad
absoluta**. Ver [backend y recuperación](AUTOPILOT_SANDBOX.md).

## Evidencia, interrupción y recuperación

Cada ejecución tiene un UUID y `run.json` exclusivo con política y hash de
implementación. Cada intento tiene archivos nuevos, creados exclusivamente:

- `attempt-<uuid>.jsonl`: inicio persistido antes de lanzar el worker.
- `attempt-<uuid>.output`: salida acotada del worker, conservada incluso si falla.
- `attempt-<uuid>.event.jsonl`: estado final, duración, RSS máximo muestreado,
  hash del resultado, evidencia, errores y condición de parada.
- `attempt-<uuid>.summary.txt`: resumen legible y acotado.

No se sobrescriben ni eliminan experimentos. Los errores de un worker se convierten
en eventos fallidos, nunca en aprobaciones. Los errores previos a crear un journal
(por ejemplo política inválida, store lleno o symlink) se muestran como `BLOQUEADO`
y devuelven código 2; no se inventa un registro si no puede escribirse con seguridad.
Código 1 indica tarea fallida/interrumpida/bloqueada dentro del journal; 0 indica
tareas completadas. Una regresión de un modelo es una condición de parada aun si el
análisis determinista terminó correctamente. Los errores históricos permanecen en
`report`, sin hacer fallar automáticamente todos los experimentos futuros.

Se detiene por resultados repetidos (hash), errores consecutivos, regresión,
ausencia de ganancia neta o límites de ciclos/tiempo/almacenamiento. La detección de
estancamiento compara LoRA contra su base en la evidencia emparejada, no una serie
temporal de entrenamientos. No se selecciona ni promueve un adaptador.

`Ctrl-C` o SIGTERM durante el worker lo detienen y registran el intento. Para reanudar,
con el ID que imprimió el comando (se pueden listar mediante `report`):

```sh
python -m josue.autopilot run --resume ap-ID_REAL --policy config/autopilot-policy.json
# Para una ejecución cuyo task original fue evaluate:
python -m josue.autopilot run --task evaluate --resume ap-ID_REAL --policy config/autopilot-policy.json
```

Reanudar conserva ciclos, tiempo consumido y evidencia; no concede más presupuesto.
Una ejecución parada por regresión/repetición/límites permanece detenida. Tras un
cierre abrupto sin evento final, el intento queda incompleto y se consume el tiempo
restante por precaución: inspeccionar con `report` y abrir otro ID para otra ejecución
autorizada. Un journal corrupto bloquea la reanudación; conservarlo, no editarlo.
El archivo `.lock` persistente es normal; su existencia no indica un bloqueo activo.
No borrarlo mientras haya procesos ejecutándose.

Si se agota el almacenamiento, no se borra evidencia automáticamente. Primero
registrar el bloqueo y obtener autorización para archivar/borrar datos o aumentar
presupuesto. Los JSONL originales nunca se reparan ni se silencian para que pase la
prueba. `evaluate` puede devolver 1 en este checkout por un intento v1 histórico
no ejecutado; los resultados válidos permanecen visibles.

## Validación y pendientes

```sh
.venv/bin/python -m unittest discover -s tests -q
.venv/bin/python -m josue.autopilot audit
.venv/bin/python -m josue.autopilot run
.venv/bin/python -m josue.autopilot evaluate
.venv/bin/python -m josue.autopilot report
```

Las pruebas incluyen workers reales de auditoría, archivos inmutables, repetición,
reanudación, interrupción, crash, symlinks, contaminación exacta, límites de política
y almacenamiento, así como fallos simulados de RAM/tiempo/monitor y muerte del worker.
No requieren Docker ni MLX. Se conservan las pruebas de contratos anteriores.

Pendientes: inferencia nueva, validación real del backend Docker, cuota dura de RAM del
kernel y supervisión del controlador, trazabilidad completa de configuración en
evidencia antigua, contaminación semántica y propuestas de código generadas por
modelos. La primera implementación no demuestra una mejora funcional del modelo.
