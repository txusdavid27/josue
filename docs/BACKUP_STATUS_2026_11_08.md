# Estado de respaldo — revisión del 8 de noviembre de 2026

Los avances recientes todavía dependen de archivos del Mac. Tener un remoto GitHub y copias locales no demuestra una copia recuperable fuera del equipo.

## Evidencia comprobada

Se consultó el repositorio conectado `txusdavid27/josue`: es privado. Sus ramas remotas contienen etapas anteriores hasta `feat/independent-benchmark-v0.8`, SHA `6338f59ec5ab74b0c56f40e91987ab0ff764b43c`. No aparece `feat/autopilot-v0.9`. El HEAD local de esa rama sigue en ese mismo commit previo; Autopilot, voz, propuestas y muchos documentos/tests nuevos están sin registrar, según `git status` y `git ls-files`.

Esto confirma que estos cambios sin registrar no forman parte del historial actual de esa rama ni del respaldo de esa etapa en ese repositorio. No se investigaron Time Machine, discos externos, otras cuentas ni servicios de sincronización: no se afirma que no exista ninguna copia externa por otros medios.

El inventario local, sin leer el contenido de la memoria o los audios, está en `experiments/proposals/backup-openjarvis-review-v1/inventory.json`. Se excluyen cachés de los conteos indicados:

| Material | Ubicación | Estado observado |
|---|---|---|
| Código Autopilot | `src/josue/autopilot/` | 22 archivos, cero registrados en Git. |
| Código de voz Tony | `src/josue/voice/` | 12 archivos, cero registrados en Git. |
| Propuestas, diagnósticos y hashes | `experiments/proposals/` | Nuevos archivos sin registrar. El inventario precede a la creación de su propia carpeta. |
| Adaptadores aprendidos | `local_adapters/` | 33,299,477 bytes, excluidos por Git. |
| Resultados y evidencia experimental | `local_autopilot/`, `local_experiments/`, `local_mlx_compare*.jsonl` | Artefactos locales excluidos. El inventario no suma los JSONL sueltos del último patrón. |
| SFT y partición train/valid | `local_sft_nullability_v1/` | 120,135 bytes, excluidos por Git. |
| Perfil, audio, pronunciación y frases de Tony | `local_voice/` | 130,223,696 bytes, excluidos por Git. |
| Memoria de eventos | `~/.josue/memory.sqlite3` | Existe fuera del repositorio; no se ha comprobado copia remota. |
| Copia y recibos del parche MLX | `local_patches/` | Copia reversible local, excluida por Git. |
| Pesos base y entornos | `local_models/`, `.venv*` | Locales; el inventario no duplica ni copia los pesos. |

La voz registra eventos truncados en SQLite y conserva algunas experiencias de pronunciación y audio. No es una transcripción completa de esta conversación ni un fine-tuning automático. Los pesos aprendidos residen en los adaptadores. Los informes y hashes explican resultados, pero no reemplazan los bytes del adaptador, los datos y las instrucciones de restauración.

## Plan de respaldo propuesto

1. **Código reproducible en la rama experimental del repositorio privado.** Revisar código, scripts, tests, documentos y manifiestos seleccionados; excluir secretos, memoria, voz, outputs privados, pesos y material de evaluación cuya publicación no se haya autorizado. Crear commits locales y revisar el contenido exacto antes de un push. No modificar main.
2. **Artefactos privados en una copia cifrada fuera del Mac.** Incluir adaptadores, datasets/particiones, journals, resultados originales, recibos del parche, configuración de voz, referencia/perfil y diccionarios. Conservar audio de frases si se desea restauración exacta; se puede regenerar parte del caché con coste posterior. No asumir que un Git push incluye lo ignorado.
3. **Memoria SQLite consistente.** Usar la API backup de SQLite o cerrar sus escritores antes de crear el snapshot; no limitarse a copiar una base activa ignorando posibles WAL. No se ha copiado ni abierto su contenido en esta revisión.
4. **Receta e inventario de restauración.** Versiones de dependencias, modelo/base y licencia de origen, hashes de archivos, parche aprobado y comandos de recuperación. Verificar el archivo cifrado y probar restauración en un destino distinto sin sobrescribir el proyecto actual.

El objetivo de aceptación es recuperar código, adaptador, datos y voz en otro equipo y verificar sus hashes/funcionamiento. Ni un inventario, ni una copia en la misma unidad, ni un commit sin push satisfacen por sí solos ese objetivo.

Esta revisión no creó una copia completa ni escribió datos en GitHub. La regla de autonomía nivel 3 del usuario exige autorizar publicación/envío de datos y servicios adicionales; no se interpreta la pregunta sobre el respaldo como autorización para subir todos los archivos privados. Falta elegir el destino externo y aprobar el contenido concreto para cerrar el respaldo fuera del Mac.
