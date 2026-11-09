# INFORME QA — JOSUÉ: respaldo cifrado y puente OpenJarvis

**Objetivo:** ejecutar la autorización de respaldo privado fuera del Mac y preparar el piloto de OpenJarvis conservando la voz Tony y main.

**Cambios realizados:** `josue.backup` crea una copia autenticada/cifrada, prueba restauración y permite extraer a un destino nuevo. `scripts/reconstruct-backup` ensambla fragmentos con hashes. El código reciente de Autopilot/Tony se registró en commit local 9349eca y se publicó mediante el conector GitHub en `backup/autopilot-v0.9-20261108`; el árbol remoto inicial b6f177a10f9ca720f0e36a7d0b1b16f1f5cd7d83 coincide exactamente con el árbol local de ese commit. No se alteró main. Se añadió backend OpenJarvis opcional a Brain, instalador fijado por commit y lanzador de procesos propios. El backend predeterminado, modelo/adaptador y XTTS continúan como antes.

**Validación:** los tests prueban cifrado/descifrado real con OpenSSL, rechazo de modificación antes de descifrar, exclusión de claves/symlinks, snapshot SQLite coherente, verificación del bundle, no sobrescritura y backend de chat con mocks. Se cifró el proyecto real en snapshot `josue-2d540525b6b44fb791f5594675e21b26`: 122,033,328 bytes y SHA-256 c762d4f89019513828edca6572157b4722fd46e127c231429cdf9871c2963536. Se extrajeron y verificaron 1.200 archivos en un directorio temporal diferente, quick_check SQLite correcto. Los 166 fragmentos cifrados se aceptaron en GitHub con su hash de objeto idéntico al calculado localmente. La verificación del árbol y rama de artefactos se conserva en un recibo local al finalizar. La clave no se incluye en GitHub.

**Pruebas:** primera batería completa, 326 tests aprobados en 29.640 s; el test adicional de restauración persistente pasa en la batería focal. La batería final se registra al finalizar la implementación. Persisten advertencias ResourceWarning de conexiones SQLite de tests anteriores. Bash syntax y git diff --check aprobados. No se cargaron modelos ni se ejecutó audio real durante esta tarea.

**Rendimiento:** copia/restauración física y verificación de hashes comprobadas; latencia, memoria y calidad vocal del piloto OpenJarvis NO MEDIDO. La copia excluye pesos base descargables, entornos y cachés externas. Deben recuperarse a partir de sus identificadores/versiones/configuración; no se afirma restauración totalmente offline de todas las dependencias.

**Independencia:** la transferencia de respaldo usa el repositorio privado existente, con fuentes y artefactos cifrados separados por ramas. La recuperación sigue exigiendo acceso a GitHub y la clave externa. El archivo de clave permanece con permisos 0600 en `~/.josue/backup-keys/`; su conservación fuera del Mac por el usuario está pendiente. Hasta entonces persiste un punto único de fallo para descifrar tras pérdida total del equipo.

**Economía:** no se activaron servicios de pago ni se entrenó. Se transfirieron unos 122 MB de cifrado al repositorio privado. Electricidad y consumo de cuenta GitHub NO MEDIDO; no se configuró un plan o servicio nuevo de pago.

**Aprendizaje:** se preservaron adaptadores, SFT, experimentos, datos de voz y memoria en la copia. No se actualizó ningún peso ni se convirtió una respuesta sin verificar en Teacher. No se promocionó el adaptador experimental de dos pasos.

**Riesgos y bloqueo nativo:** existe autorización explícita para instalar, pero la terminal administrada no resuelve github.com, tanto por SSH como por HTTPS. El entorno Python 3.13.2 se creó; OpenJarvis no quedó instalado. Se entrega `scripts/install-openjarvis` para una terminal con red. El código de puente y sus validadores están probados con mocks, pero el framework real, las rutas ASGI y el recorrido Tony/MLX/XTTS completo siguen NO VERIFICADO. No se elude el bloqueo deshabilitando protecciones. Los hooks Python contra conexiones externas no son un sandbox de red del sistema operativo. Los secretos no se imprimen ni se guardan en el código, y la clave de cifrado no se envía con la copia.

**Resultado:** respaldo cifrado/restauración local y transferencia por hashes APROBADOS CON LIMITACIONES. Cierre de recuperación ante pérdida del Mac pendiente de clave externa. Piloto OpenJarvis preparado, instalación nativa bloqueada por DNS.

**Siguiente acción recomendada:** guardar la clave en el gestor de contraseñas/medio externo elegido, comprobar el recibo remoto y ejecutar en una terminal con red `scripts/install-openjarvis`, luego `scripts/tony-openjarvis --text`. Solo después medir voz y recursos con el piloto real.
