# INFORME QA — JOSUÉ: enrutamiento local y nombres con barras

**Objetivo:** corregir el mensaje OPENROUTER_API_KEY al conversar con el modelo MLX local desde Tony.

**Causa comprobada:** la versión fijada de OpenJarvis (9797c9c18b34ab6bc01f3128625fe8f83eee0842), en server/cloud_router.py, clasifica como OpenRouter los IDs con `/` salvo determinadas organizaciones conocidas. El puente anterior entregaba la ruta local de los pesos como ID público. server/routes.py elige stream_cloud antes de invocar el motor MLX para esos nombres. El log del usuario confirma esa ruta y el error de clave ausente. No corresponde añadir credenciales cloud. El test anterior solo usaba `local-qwen`, sin barras, y no cubría la integración real con un nombre de archivo.

**Cambios realizados:** `LocalModelEngine` anuncia únicamente `josue-local` a OpenJarvis. Lista de modelos, modelo predeterminado, peticiones normalizadas y respuestas síncronas usan ese alias. Solo al llamar al motor MLX de loopback se traduce al ID/ruta original obtenido del servidor. Se conservan el modelo/adaptador, la clasificación global de OpenJarvis y la dependencia instalada. El wrapper rechaza otros modelos y parámetros de herramientas. Se eliminan también variables de credenciales OpenRouter/Gemini/Minimax/AtlasCloud del entorno de este proceso. El health/check anuncia bridge_revision 2 para identificar el proceso nuevo.

**Validación:** el test nativo de FastAPI/OpenJarvis se cambió primero a una ruta absoluta representativa y falló con la implementación anterior (lista vacía de modelos). Después del arreglo pasa: GET models ofrece `josue-local`; POST streaming sin model responde correctamente; POST sin streaming funciona; la ruta local antigua como entrada se normaliza al alias; el motor subyacente recibe la ruta original exacta. Se intercepta `_load_keys` con una excepción y se comprueba que nunca se llama, y que no se invoca descubrimiento de otros modelos. Un modelo ajeno, tools y otros endpoints siguen bloqueados.

`PYTHONPATH=src:tests .venv-openjarvis/bin/python -m unittest test_backup_openjarvis test_tony_launcher test_openjarvis_native -v`: 14 tests aprobados en 8.858 s. El servidor OpenJarvis y sus rutas son reales, con motor de inferencia simulado. El check de la instalación real devuelve ready y bridge_revision 2. `git diff --check` aprobado. No se repitió la batería general por este cambio acotado; sus fallos intermitentes anteriores constan en OPENJARVIS_TEXT_FIX_QA.md y no se declaran resueltos.

**Rendimiento:** latencia, RAM y calidad con el modelo real NO MEDIDO. El intento de acceder desde las herramientas a 127.0.0.1:8765 devolvió Operation not permitted; no se afirma haber generado una respuesta con los pesos reales. Se requiere reiniciar el proceso que conserva el puente antiguo y comprobarlo desde la terminal del usuario.

**Independencia:** el único destino configurado continúa siendo el servidor MLX por loopback. No se solicitaron claves, activaron proveedores de pago ni instalaron paquetes. Se mantienen guard de conexiones Python y restricciones de rutas/cuerpo/tokens; no son un sandbox del sistema operativo.

**Economía:** cero inferencia real nueva y ningún servicio cloud utilizado durante esta tarea. Electricidad NO MEDIDO. El error observado ocurría antes de disponer de una clave; no prueba un envío de datos exitoso a un proveedor.

**Aprendizaje:** se añade un caso de regresión de integración con rutas locales reales en forma. No se entrenan pesos ni se incorpora conversación/error a Teacher. Los snapshots cifrados anteriores se conservan; la corrección de código se versiona en la rama de respaldo privada.

**Riesgos:** validar todavía la conexión al MLX real desde la terminal del usuario. Debe cerrarse la sesión anterior con salir o Ctrl+C para cargar el código nuevo. Sigue documentada la ausencia del rate limiter Rust opcional del framework; no se ha añadido ni afirmado su funcionamiento.

**Resultado:** APROBADO CON LIMITACIONES para el enrutamiento comprobado con servidor real y motor simulado. Voz e inferencia real completas pendientes de la comprobación del usuario.

**Siguiente acción recomendada:** salir del chat antiguo, ejecutar `scripts/tony-openjarvis --text`, confirmar que el inicio muestra bridge_revision 2 y model josue-local, y enviar un saludo. No hace falta reinstalar ni configurar OpenRouter.
