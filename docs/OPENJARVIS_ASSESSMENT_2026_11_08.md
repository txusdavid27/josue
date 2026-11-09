# OpenJarvis y JOSUÉ/Tony — evaluación del 8 de noviembre de 2026

## Conclusión

OpenJarvis puede aportar orquestación, memoria, herramientas, trazas y componentes de voz. La opción inicial propuesta es un servicio local opcional junto a JOSUÉ, conservando la voz y controles actuales de Tony. No se ha instalado, importado ni ejecutado OpenJarvis; la compatibilidad de extremo a extremo y su rendimiento son NO VERIFICADO/NO MEDIDO.

Fuentes primarias revisadas en el commit `9797c9c18b34ab6bc01f3128625fe8f83eee0842` de [OpenJarvis](https://github.com/open-jarvis/OpenJarvis/tree/9797c9c18b34ab6bc01f3128625fe8f83eee0842): README, pyproject, configuración, rutas de chat, motor MLX compatible con OpenAI, código de voz/STT/TTS, analytics y documentación de aprendizaje. La consulta fue mediante GitHub, sin clonar ni ejecutar instrucciones del README.

## Encaje con Tony

El Tony local ya tiene detección del nombre por transcripción, VAD, Faster-Whisper, servidor MLX/Ollama por loopback, XTTS, perfil de voz, diccionario de pronunciación, memoria de frases y un journal SQLite. `Brain` conserva unos turnos de contexto y restringe destinos HTTP a loopback. La memoria de conversación en RAM se reinicia al dormir; el journal persiste eventos parciales.

El script actual `scripts/tony` sigue apuntando por defecto a `local_adapters/josue-v08-20iters`, no al adaptador posterior `josue-nullability-smoke-v1`. Entrenar un nuevo LoRA no cambia automáticamente la configuración de voz. No se altera ese valor durante esta revisión ni se presume que el adaptador nuevo sea mejor para conversación general.

[Las rutas del servidor OpenJarvis](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/src/openjarvis/server/routes.py) ofrecen `/v1/chat/completions` y streaming. [Su motor MLX](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/src/openjarvis/engine/openai_compat_engines.py) usa un endpoint compatible con OpenAI. Esto permite proponer un puente HTTP, aprovechando el protocolo que Tony ya entiende; no es prueba de compatibilidad real de todos los campos/eventos/permisos.

Flujo piloto propuesto: micrófono de Tony → STT actual → Brain/adaptador HTTP → OpenJarvis local → servidor MLX de JOSUÉ → texto de respuesta → voz XTTS actual de Tony. En el primer piloto, herramientas deshabilitadas. Luego, si se integra ejecución, las llamadas deben atravesar la política/allowlist de JOSUÉ, sin conceder shell o navegador por herencia de un preset externo.

## Aportes y límites concretos

| Área | Aporte potencial | Decisión propuesta |
|---|---|---|
| Orquestación y memoria | Componentes y registros de ejecución para agentes. | Evaluar en un proceso/entorno separado y mantener el registro verificable de JOSUÉ. |
| Reconocimiento de voz | Backend Faster-Whisper y resolución configurable. | Tony ya usa Faster-Whisper: no hay evidencia de mejora por sustituirlo. |
| Síntesis | Kokoro y proveedores adicionales. | Primera prueba con XTTS actual; después comparar español, identidad vocal, latencia y RAM de forma separada si se aprueba. |
| Aprendizaje por trazas | Routing, recomendaciones y propuestas desde experiencias. | Importar solo trazas seleccionadas/verificadas y preservar separación de evaluación; no activar actualización automática de pesos. |
| Herramientas/código/navegador | Extensiones y agentes de propósito general. | Incorporar capacidades individualmente con permisos y presupuestos; no equivalen a mejorar razonamiento del modelo. |

[Las interfaces TTS](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/src/openjarvis/speech/tts.py) facilitan adaptadores, pero los IDs de voz no son portables entre motores: el código lo contempla expresamente. No se ha demostrado que Kokoro reproduzca la identidad de Tony ni que sea más rápido aquí. [La documentación de aprendizaje](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/docs/architecture/learning.md) distingue políticas aprendidas y componentes todavía incompletos; instalar el framework no transfiere por sí mismo capacidades a los pesos de Qwen.

## Condiciones para un piloto

- [El pyproject revisado](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/pyproject.toml) exige Python `>=3.10,<3.14`. `.venv` y `.venv-training` de JOSUÉ reportan 3.14.8. Se necesita otro entorno compatible, preservando los entornos y el parche MLX actual. No se ha instalado ninguna dependencia.
- [STT automático](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/src/openjarvis/speech/_discovery.py) puede probar proveedores cloud cuando el local no está disponible. [TTS](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/src/openjarvis/speech/_tts_discovery.py) también tiene orden de fallback local/cloud. Para JOSUÉ se exige selección local cerrada y prueba de fallo sin salida a nube; no basta con la descripción local-first.
- [Analytics externo](https://github.com/open-jarvis/OpenJarvis/blob/9797c9c18b34ab6bc01f3128625fe8f83eee0842/src/openjarvis/core/config.py) está deshabilitado por defecto en el código revisado y se distingue de métricas locales. Debe permanecer explícitamente deshabilitado. Los optimizadores/configuraciones que elijan proveedores cloud no se habilitan en el piloto.
- No compartir micrófono ni cargar simultáneamente dos copias innecesarias del modelo. Medir latencia completa, RAM y pronunciación con la misma lista de frases y preguntas; no comparar métricas de equipos distintos como mejora del software.
- El repositorio declara Apache-2.0. Si se reutiliza código, conservar procedencia/avisos pertinentes y revisar las licencias independientes de motores/modelos; no se emitió una revisión legal.

## Orden recomendado y aceptación

Primero cerrar el respaldo fuera del Mac. Después preparar entorno aislado, fijar versión y dependencias, revisar configuración offline, y pedir autorización para instalación cuando el plan sea ejecutable. No ejecutar los instaladores de una línea ni presets que activen herramientas o conectores automáticamente.

El piloto se acepta si Tony conserva voz y personalidad, conversación básica y reloj siguen funcionando, los datos permanecen locales, fallos de backend no envían datos a nube, el uso de recursos está medido y se puede volver a la configuración anterior. El coste/beneficio debe justificar el servicio adicional. Esta revisión entrega diseño y restricciones; el piloto sigue pendiente de instalación autorizada y prueba nativa.
