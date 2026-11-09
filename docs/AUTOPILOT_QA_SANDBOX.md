# INFORME QA — JOSUÉ: backend Docker de Autopilot

Actualización: la primera ejecución Docker real se completó desde la terminal
del usuario. Resultado y comprobación de hashes/limpieza en
[QA de ejecución real](AUTOPILOT_QA_REAL.md). Las menciones a bloqueo
y NO VERIFICADO de este documento describen el estado anterior.

**Objetivo:** continuar v0.9 incorporando nueva verificación aislada de respuestas
ya guardadas, sin inferencia ni entrenamiento, y cerrar el ciclo de limpieza y
recuperación de contenedores.

**Cambios realizados:** nuevos módulos `contracts.py`, `sandbox.py`,
`verification.py`; integración en `controller.py`, `worker.py` y `__main__.py`;
actualización del pendiente informado en `tasks.py`. Nueva suite
`tests/test_autopilot_sandbox.py`, manual `AUTOPILOT_SANDBOX.md` y actualización de
README/manual principal. Se mantiene la rama `feat/autopilot-v0.9`, sin commits ni
fusiones en main. No se modificaron los verificadores anteriores, fixtures,
benchmarks, Teacher, modelos, adaptadores o resultados originales.

**Validación:** `.venv/bin/python -m unittest discover -s tests -q`: **126 pruebas
aprobadas**, 23 más que la sesión anterior. El backend se prueba con mocks, sin
Docker/MLX, y con procesos locales de prueba para acotar pipes y timeouts.
Cubre los 12 contratos originales, ausencia de ejecución host de candidatos,
flags/recursos, propiedad, estados incompletos, OOM, flooding, interrupción,
limpieza independiente, bloqueo persistente y recuperación sin esquivar presupuestos.
Los datos sintéticos de los mocks viven en directorios temporales; no son Teacher
ni evidencia del rendimiento de los modelos. Persisten ResourceWarning de SQLite
en el componente anterior; la suite no falla.

`audit` real: **50 Teacher**, OK. `run` real: dos auditorías, parada
`repeated_result`. `verify` real: preflight **blocked**, sin candidatos ejecutados.
El último intento comprobado es `ap-62b4e8bcb13743969791a3265614a71b`, conservado en
`local_autopilot/`; `report` muestra tanto bloqueos como errores anteriores.
`git diff --check` pasa. Los scripts y datos protegidos no aparecen como modificados.

**Bloqueos y errores:** el cliente Docker está disponible, pero el socket local
`unix:///var/run/docker.sock` devuelve `permission denied`. No se intentó elevar
permisos, usar otro endpoint, instalar, descargar imágenes o iniciar servicios.
Un intento intermedio registró un PermissionError durante supervisión aunque el
worker había producido el bloqueo esperado. Se conservó el error; se añadió un
fallback probado para terminar el hijo directo si se deniega la señal al grupo,
y traceback acotado para fallos posteriores. El último intento vuelve a registrar
correctamente el bloqueo de Docker, sin ejecución y sin limpieza pendiente.

**Rendimiento:** auditorías reales de esta sesión ~0,10–0,11 s por worker. El último
preflight bloqueado duró ~0,18 s. Comparación controlada antes/después: NO MEDIDO.
Rendimiento Docker real, inferencia, GPU y energía: NO MEDIDO.

**Independencia:** sin dependencias nuevas ni conexiones externas adicionales.
Docker solo usa socket Unix local, configuración privada vacía e imágenes locales
pinadas por ID. No hereda contextos remotos ni instrucciones de archivos/modelos.

**Economía:** gasto externo 0. No se aumentaron presupuestos. En `verify` los
256 MiB originales se reparten entre 128 MiB de watchdog RSS del worker y 128 MiB
de límite del contenedor; el cliente Docker y el controlador siguen fuera de una
cuota dura integral. Se reservan 2 MiB + 64 KiB de scratch antes de calcular capacidad
de inputs/eventos. No se estimó electricidad: NO MEDIDO.

**Aprendizaje:** se añadieron procedimientos verificables de ejecución,
trazabilidad y recuperación. No se modificaron pesos ni datasets. La evidencia
histórica del empate 5/12 sigue siendo histórica; no existe medición nueva de
mejora funcional de los modelos.

**Riesgos:** Docker real NO VERIFICADO por el bloqueo de acceso. Las cuotas del
contenedor se comprueban antes de arrancar, pero falta confirmar su efecto con
el daemon real. RAM del host/controlador/clientes sin cuota dura integral; watchdog
por muestreo y almacenamiento lógico. La limpieza tras la muerte abrupta requiere
reconciliación; el daemon/VM y los módulos de contratos son infraestructura
confiable. Docker no es una frontera de seguridad absoluta. El adaptador de
contratos requiere el checkout con `experiments/distillation` disponible, como en
la instalación editable actual. Inferencia nueva MLX permanece deshabilitada.

**Resultado:** APROBADO CON LIMITACIONES para implementación, integración de CLI,
journals y pruebas offline. Verificación real de candidatos en Docker: NO VERIFICADO.
Autopilot v0.9 completo con cuotas duras integrales: todavía PENDIENTE.

**Siguiente acción recomendada:** desde una terminal con acceso legítimo al Docker
local y las imágenes ya disponibles, ejecutar el comando `verify` documentado y
revisar estado, hashes, contratos y confirmaciones de limpieza antes de habilitar
cualquier inferencia nueva. No modificar permisos ni subir presupuestos para eludir
un bloqueo; conservar la evidencia si falta soporte.
