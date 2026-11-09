# INFORME QA — JOSUÉ: lanzador del primer ensayo

**Objetivo:** entregar comandos que el usuario pueda ejecutar en su terminal con el presupuesto aprobado, sin mantener al asistente esperando.

**Cambios realizados:** nuevo `src/josue/autopilot/smoke.py`, pruebas `tests/test_autopilot_smoke.py`, documentación `NULLABILITY_SMOKE.md`, inventario con hashes y recibo de aprobación en `experiments/proposals/nullability-smoke-v1/`. No se modifica la política general de auditoría, los adaptadores existentes, los datasets ni main.

**Validación:** `smoke check` real aprobado: 217 archivos verificados, 2,842,476,544 bytes libres más inactivos observados y 39,137,361,920 bytes de disco disponibles. No se importó MLX ni se cargaron pesos como tensores. Los tests cubren límite de tiempo, RSS, almacenamiento, interrupción, rechazo de cambios del perfil, protección contra sobrescritura/symlinks, supervisión con trabajador simulado, hashes del adaptador y métricas no finitas. La prueba nativa del entrenador completo queda NO VERIFICADO hasta que el usuario ejecute `run`; no se presenta un mock como entrenamiento real.

**Rendimiento:** memoria/velocidad/duración del entrenamiento NO MEDIDO. Presupuesto fijo: 2 iteraciones, 600 s, RSS vigilado 4096 MiB, guía MLX 3072 MiB, salida 256 MiB. La comprobación de headroom no garantiza que quepa el modelo con sus activaciones.

**Pruebas ejecutadas:** `.venv/bin/python -m unittest discover -s tests`: 228 pruebas aprobadas en 23.506 s, incluidas 19 del lanzador. Persisten advertencias ResourceWarning de conexiones SQLite no cerradas de la batería existente; no hubo fallos. `git diff --check` aprobado. `smoke report` confirma `not_started`.

**Independencia:** modelo y dependencias locales existentes. Sin instalaciones, descargas ni proveedores obligatorios. Offline explícito y conexiones Python denegadas, sin afirmar aislamiento de red absoluto.

**Economía:** gasto externo cero. Electricidad NO MEDIDO. No se amplía el presupuesto aprobado ni se compra hardware.

**Aprendizaje:** ningún entrenamiento ejecutado por el asistente. El ensayo busca comprobar ejecución numérica; dos iteraciones no prueban mejora. No usa benchmarks reservados para SFT.

**Riesgos:** RSS y disco agregado son observaciones por muestreo; la guía de memoria MLX no es una cuota dura. Cierre abrupto puede dejar un ensayo incompleto. No se reintenta ni reanuda automáticamente, para preservar evidencia. Los hashes detectan cambios de entradas, pero no constituyen una frontera contra modificaciones concurrentes maliciosas del mismo usuario.

**Resultado:** APROBADO CON LIMITACIONES para comprobación y supervisión con mocks; entrenamiento nativo NO VERIFICADO. Los comandos de ejecución se entregan al usuario conforme a su preferencia.

**Siguiente acción recomendada:** ejecutar una sola vez `check && run` y revisar `smoke report`. Si falla, conservar el directorio y revisar el error antes de cualquier nuevo ensayo.
