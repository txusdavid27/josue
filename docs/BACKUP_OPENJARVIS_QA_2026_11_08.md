# INFORME QA — JOSUÉ: respaldo y evaluación de OpenJarvis

**Objetivo:** comprobar si el aprendizaje reciente está respaldado en GitHub y evaluar el encaje de OpenJarvis con Tony.

**Cambios realizados:** inventario local en `experiments/proposals/backup-openjarvis-review-v1/inventory.json`, informes `BACKUP_STATUS_2026_11_08.md` y `OPENJARVIS_ASSESSMENT_2026_11_08.md`, y este QA. Sin cambios de código o configuración de voz, dependencias, main, pesos o datos experimentales.

**Validación:** revisión local de status, HEAD, ramas, remotos, git ls-files, .gitignore y código de voz. Consulta conectada de metadatos y ramas del repositorio GitHub privado: no existe la rama remota de Autopilot y las rutas nuevas están sin registrar. Inventario por tamaños y nombres sin leer audios ni contenido de memoria. Revisión de fuentes primarias de OpenJarvis en commit 9797c9c18b34ab6bc01f3128625fe8f83eee0842. Se confirmaron el rango Python incompatible con los entornos 3.14 actuales, rutas HTTP compatibles para un puente propuesto, fallbacks cloud y analytics opt-in. Dos rutas inicialmente supuestas dieron 404; se localizaron después los módulos reales mediante el árbol del repositorio. No se considera verificación nativa. `git diff --check` aprobado. No se repitieron tests de software por ser un cambio de informes/inventario; la batería anterior tiene 319 tests aprobados.

**Rendimiento:** carga, latencia, calidad vocal y RAM con OpenJarvis NO MEDIDO. Recuperación en otro equipo NO VERIFICADO. No se ejecutaron modelos, voz ni contenedores.

**Independencia:** evidencia de dependencia actual del Mac para los archivos recientes. Se propone Git privado para fuentes y copia cifrada externa para artefactos, sin afirmar que exista. La integración de OpenJarvis sería opcional y local, preservando Tony y MLX actuales.

**Economía:** no se instalaron dependencias ni activaron servicios de pago. Coste eléctrico y futuro almacenamiento/operación NO MEDIDO. Solo consultas de lectura a GitHub solicitadas para esta revisión; ningún archivo remoto escrito.

**Aprendizaje:** se distinguen pesos LoRA, datos de entrenamiento, memoria SQLite y pronunciación/frases de Tony. Un log, un cambio de diccionario o la instalación de un framework no actualiza por sí solo los pesos. No se entrenó durante esta tarea.

**Riesgos:** avance reciente sin copia remota comprobada; Git ignora los artefactos privados. El repositorio privado no equivale a copia completa restaurable. Integración OpenJarvis añade dependencias y posibles rutas cloud; su mejora para Tony no está demostrada. No se revisaron servicios de respaldo ajenos como Time Machine ni se hizo una auditoría exhaustiva de seguridad de OpenJarvis.

**Resultado:** APROBADO CON LIMITACIONES como auditoría/diseño. Respaldo reciente fuera del Mac NO VERIFICADO; integración OpenJarvis NO VERIFICADO y no instalada.

**Siguiente acción recomendada:** preparar una selección revisada de fuentes para commit/push en rama experimental y un snapshot privado cifrado de adaptadores/datos/voz/memoria con prueba de restauración. Autorizar el envío de datos a su destino concreto antes de publicar. Después preparar un piloto OpenJarvis aislado conservando la voz de Tony, con selección estrictamente local y métricas comparables.
