# Respaldo recuperable y puente opcional con OpenJarvis

Actualización del 9 de noviembre: el usuario completó la instalación de OpenJarvis. Se corrigieron la comprobación de audio en `--text` y el campo `model` obligatorio de su API. Se verificó el servidor real con motor simulado; consultar [QA del lanzador y API](OPENJARVIS_TEXT_FIX_QA.md). Las referencias a DNS bloqueado describen el intento anterior del 8 de noviembre.

La revisión 2 del puente anuncia el alias `josue-local` y traduce a la ruta de pesos únicamente dentro del motor MLX. Esto evita que OpenJarvis clasifique rutas con `/` como OpenRouter. Ante el error de clave OpenRouter, no añadas claves: cierra el proceso antiguo y reinicia `scripts/tony-openjarvis --text`. [Diagnóstico y pruebas](OPENJARVIS_LOCAL_ROUTING_QA.md).

Autorización del usuario: «Dale hazlo real, autorizo todo», 8 de noviembre de 2026. El alcance ejecutado es respaldo privado y piloto local. Main se conserva; no se entrenan modelos ni se activan proveedores de pago.

## Copia cifrada

```bash
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.backup create
```

La copia se crea en `~/.josue/backups/josue-<id>/`. La clave aleatoria separada se guarda en `~/.josue/backup-keys/josue-<id>.key` con modo 0600. **Guarda esa clave fuera del Mac, por ejemplo en un gestor de contraseñas. No la subas junto al archivo cifrado.** Sin ella, perder el equipo impide descifrar la copia aunque el archivo esté en GitHub.

Incluye fuentes y archivos del proyecto, adaptadores, datos, evidencia, voz, snapshot consistente de memoria SQLite e historial Git en bundle. Excluye `.git` como directorio, los pesos base descargables, entornos virtuales, cachés, enlaces simbólicos y nombres habituales de credenciales. Los pesos base requieren conservar su identificación/hash y volver a obtenerlos al restaurar; la copia no incluye las dependencias binarias ni todos los modelos de voz descargados en cachés externas al proyecto.

Formato: tar gzip cifrado con AES-256-CBC, PBKDF2-SHA256 200000 iteraciones, sal aleatoria de OpenSSL, y autenticación HMAC-SHA256 de cifrado completo. La clave HMAC se deriva con SHA256 del prefijo `josue-backup-auth-v1\0` más los bytes de la clave base64 sin salto de línea. Se verifica HMAC antes de descifrar. El manifiesto completo de nombres/hashes está dentro del cifrado.

Cada creación descifra y extrae temporalmente la copia en otro directorio, comprueba todos los hashes, verifica el bundle y ejecuta quick_check sobre la memoria SQLite restaurada. Esa prueba no ejecuta código restaurado ni carga modelos o perfiles de voz. Se conserva un recibo; no sustituye un ensayo completo de voz/inferencia en otra máquina.

Para volver a verificar una copia:

```bash
.venv/bin/python -m josue.backup verify --folder RUTA_CARPETA_COPIA --key RUTA_CLAVE
```

Si la copia se publica en fragmentos binarios de un repositorio privado, primero hay que reconstruir `snapshot.enc` concatenando los fragmentos en el orden del manifiesto remoto. Se verifican hashes de fragmentos y archivo completo antes de usar el comando anterior. El inventario y los recibos remotos no contienen la clave.

### Recuperación real desde GitHub

Con Python 3.12 o posterior y OpenSSL disponibles, y después de autenticarte en tu cuenta GitHub privada:

```bash
git clone --branch backup/private-artifacts-20261108 https://github.com/txusdavid27/josue.git josue-recovery
cd josue-recovery
python3 scripts/reconstruct-backup private-backups/josue-2d540525b6b44fb791f5594675e21b26 ../josue-encrypted
PYTHONPATH=src python3 -m josue.backup restore \
  --folder ../josue-encrypted \
  --key /RUTA/EXTERNA/josue-2d540525b6b44fb791f5594675e21b26.key \
  --destination ../josue-restored
```

Ambos destinos deben ser nuevos. El proyecto restaurado queda en `../josue-restored/project/`, la memoria en `../josue-restored/memory/memory.sqlite3` y el bundle en `../josue-restored/history.bundle`. No se cambia automáticamente tu base SQLite actual: primero verifica el destino restaurado y configura los entornos/modelos antes de reanudar. El archivo de clave debe recuperarse de tu gestor de contraseñas o medio externo, no de GitHub. La extracción comprobada localmente no equivale a haber probado micrófono/modelos en un segundo equipo.

## OpenJarvis separado de los entornos actuales

Se creó `.venv-openjarvis` con Python 3.13.2 existente. La instalación desde el commit revisado `9797c9c18b34ab6bc01f3128625fe8f83eee0842` se intentó, pero la terminal administrada no resuelve github.com. No se instaló OpenJarvis ni se ejecutó su servidor. Esta es una limitación de conectividad, no una solicitud adicional de autorización.

En una terminal con red, ejecutar:

```bash
cd /Users/jesus.traslavina/personal/josue-local
scripts/install-openjarvis
scripts/tony-openjarvis --text
```

El instalador utiliza únicamente `.venv-openjarvis` y guarda `installed-lock.txt` con las versiones resueltas, con copia en `local_openjarvis/requirements.lock.txt` para incluirla en futuros respaldos. Fija el código OpenJarvis por commit, pero las dependencias transitivas se resuelven en la primera instalación. No se afirma reproducibilidad de esas dependencias antes de ese primer lock. El comprobador rechaza distribuciones cuya metadata no corresponda al commit fijado.

El lanzador reutiliza un MLX que ya esté escuchando en 8765 o inicia uno con el modelo/adaptador actuales. Abre el servicio OpenJarvis en `127.0.0.1:8766` y lanza Tony con `--backend openjarvis`. Solo detiene los procesos que inició. Para micrófono/voz:

```bash
scripts/tony-openjarvis
```

Se requiere el entorno de voz original con TTS/Faster-Whisper/sounddevice; puede indicarse con `TONY_PYTHON`. La comprobación de ese entorno por el script original se mantiene. El adaptador por defecto sigue siendo `josue-v08-20iters`; no se promociona silenciosamente el de dos iteraciones.

El puente usa únicamente el motor MLX explícito, sin descubrimiento cloud ni agentes con herramientas. Desactiva analytics externo, elimina proxies y credenciales cloud del entorno de su propio proceso, y rechaza conexiones/DNS Python fuera de loopback. Estas medidas no son un sandbox de sistema operativo. El middleware permite únicamente GET models/health y POST chat, texto sin llamadas de herramientas, hasta 64 KiB de petición y 512 tokens de salida. Las otras rutas del framework quedan bloqueadas. Los traces locales se guardan en `local_openjarvis/` y no en Git.

El reloj, la personalidad, XTTS y el perfil de Tony permanecen en la interfaz de voz existente. El objetivo inicial es comprobar el puente, no cambiar la voz o otorgar shell/navegador. La latencia/RAM y el recorrido completo con OpenJarvis real siguen pendientes de instalación y ejecución nativa.

## Volver al funcionamiento anterior

Salir del piloto y ejecutar `scripts/tony` o `scripts/tony --text`. El backend por defecto continúa siendo MLX directo. El directorio OpenJarvis y su entorno están separados; no es necesario borrar nada para volver atrás. No se toca el parche de `.venv-training`.
