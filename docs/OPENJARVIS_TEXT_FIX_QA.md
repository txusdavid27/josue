# INFORME QA — JOSUÉ: Tony por texto con OpenJarvis instalado

**Objetivo:** corregir el error de dependencias de audio al ejecutar `scripts/tony-openjarvis --text` y comprobar el protocolo con el OpenJarvis realmente instalado.

**Cambios realizados:** `scripts/tony` distingue teclado, teclado hablado, micrófono y ayuda. Texto sin voz usa `.venv/bin/python` por defecto y no exige TTS/Whisper/sounddevice. Voz conserva sus comprobaciones y, si no hay override TONY_PYTHON y el Python predeterminado no tiene las dependencias, prueba el entorno existente `/usr/bin/python3`. El puente completa el campo model requerido por OpenJarvis con el único modelo local configurado y permite hostnames loopback representados como bytes sin habilitar destinos externos. Se capturaron 68 versiones instaladas en `config/openjarvis-macos-py313.lock`; el instalador las reutiliza con Python 3.13.

**Validación:** cuatro tests ejecutan el lanzador Bash real, comprobando texto sin imports de audio, audio obligatorio para voz, ayuda con Python real sin servidor y ausencia de bypass para el módulo de entrenamiento de pronunciación. El test opcional carga OpenJarvis 1.0.5.dev176+g9797c9c1, FastAPI y Starlette instalados, construye su aplicación real y llama models/health/chat mediante TestClient. Solo se simula el motor de inferencia. Chat sin model obtiene 200 y SSE válido, usando el modelo configurado; modelos ajenos, tools y otros endpoints reciben 403. Un test adicional cubre loopback en bytes y denegación de destinos externos. La batería específica backup/lanzador/puente reúne 14 tests aprobados en 5.842 s.

`/usr/bin/python3` (3.9.6) importó TTS, faster_whisper y sounddevice correctamente; no se cargó XTTS ni se abrió el micrófono. `scripts/tony --text --backend openjarvis --help` devuelve ayuda correctamente. `uv pip install --offline --dry-run --python .venv-openjarvis/bin/python -r config/openjarvis-macos-py313.lock` comprueba 68 paquetes sin cambios. Bash syntax y git diff --check aprobados.

**Batería general y fallos conservados:** con .venv-training se ejecutaron 332 tests con éxito, uno omitido por no disponer allí de OpenJarvis. Con .venv-openjarvis una batería de 332 pasó completa en 15.595 s. Otras ejecuciones generales presentaron fallos intermitentes de tests anteriores del controlador Autopilot: test_interruption_and_resume (estado failed al esperar ok) y test_no_improvement_stops (dos eventos al esperar uno). Tras el último test de loopback, la batería de 333 tuvo ese último fallo. No se reproducía en 20 repeticiones aisladas y queda pendiente diagnóstico; no se afirma que la batería general final de 333 esté verde. No se alteró el controlador ni sus fuentes históricas fijadas por hashes para ocultar esos fallos. Persisten ResourceWarning de SQLite y avisos de deprecación FastAPI.

**Rendimiento:** arranque real del servidor observado en el log del usuario, con health 200 y cierre limpio. Inferencia real a través de Tony/MLX, voz, latencia y memoria de ese recorrido siguen NO VERIFICADO/NO MEDIDO; la prueba de chat usa motor simulado y no demuestra calidad del modelo. El paquete opcional openjarvis_rust no está instalado y el framework avisa que no pudo montar su rate limiter; no bloqueó el chat del test. Se mantienen los límites de petición/tokens y rutas del piloto local, sin afirmar que ese rate limiter esté activo.

**Independencia:** instalación nativa local completada por el usuario; el fix no instala paquetes, cambia adaptadores ni usa servicios cloud. El motor sigue fijado a MLX y el guard de red mantiene loopback. La voz existente se conserva.

**Economía:** ningún entrenamiento ni generación real adicional, ninguna suscripción o servicio nuevo. Electricidad NO MEDIDO.

**Aprendizaje:** se registra un defecto del lanzador y otro de compatibilidad API. No se actualizan pesos ni se incorporan estas pruebas a Teacher. Los backups cifrados existentes se conservan como snapshots históricos; el código corregido se versiona por separado.

**Riesgos:** confirmar todavía en la terminal del usuario el chat con su modelo y, después, audio. Los fallos intermitentes generales del controlador y el módulo opcional Rust ausente permanecen documentados. Seleccionar un entorno de audio solo verifica imports; no garantiza permisos de micrófono ni síntesis correcta hasta probarlos.

**Resultado:** APROBADO CON LIMITACIONES para el lanzador y API nativa con motor simulado. No se declara completo el recorrido de inferencia/voz real ni resuelta la intermitencia del controlador histórico.

**Siguiente acción recomendada:** ejecutar `scripts/tony-openjarvis --text` sin reinstalar. Si responde, probar `scripts/tony-openjarvis` para micrófono y XTTS. Conservar logs de cualquier error antes de cambiar dependencias.
