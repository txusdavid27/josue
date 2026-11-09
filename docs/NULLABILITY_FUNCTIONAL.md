# Comparación funcional de los once enunciados de validación

El primer ensayo terminó sus 22 verificaciones, pero registró un fallo de lectura RSS en el supervisor. Su evidencia completa se verificó por separado, conservando el fallo original. Para ese ensayo usa `.venv/bin/python -m josue.autopilot.functional_recovery report`; no repitas `run`. Detalles en [informe de recuperación](NULLABILITY_FUNCTIONAL_RECOVERY_QA.md).

Se generan 11 respuestas base y 11 LoRA, con el adaptador de dos pasos. Después se ejecutan los contratos existentes en Docker. No se entrena, no se instala nada, no se cambia main y no se usan los benchmarks reservados para generación en este ensayo.

## Comandos para tu terminal

Abre Docker Desktop y espera a que el motor esté listo. Las imágenes `python:3.11-alpine` y `eclipse-temurin:17-jdk` deben estar en la caché local, como en las verificaciones anteriores. El evaluador no descarga imágenes ni cambia permisos del socket. Cierra antes chats u otros procesos que estén usando el modelo.

```bash
cd /Users/jesus.traslavina/personal/josue-local
.venv/bin/python -m josue.autopilot.functional_compare check && .venv/bin/python -m josue.autopilot.functional_compare run
.venv/bin/python -m josue.autopilot.functional_compare report
```

`check` comprueba los hashes, recursos, referencia de entrenamiento y comparación de pérdida anterior, sin cargar modelos. La comprobación Docker ocurre al principio de `run`, antes de cualquier generación. Si falla, queda un registro `blocked` y no se consume inferencia.

El proceso se mantiene en primer plano, con logs y progreso en disco. No cierres la terminal hasta finalizar. No necesitas mantener esta conversación abierta. El informe terminal contiene `base_passed`, `lora_passed`, `improvements`, `regressions`, `net_gain`, `both_passed` y `both_failed`, dentro de `comparison`.

## Configuración y separación

`experiments/proposals/nullability-functional-v1/prompts.jsonl` contiene únicamente los mensajes de sistema y usuario de los once ejemplos. Se excluyen todos los mensajes assistant, referencias, fixtures y tests. El trabajador de generación lee solo ese archivo y los pesos/configuración locales; las soluciones no forman parte de su contexto. Esto no elimina la información que el modelo pueda haber adquirido durante su preentrenamiento ni convierte validación en un test independiente.

Se usan greedy/temperatura cero, seed 42, máximo 512 tokens de salida y máximo 1536 tokens de entrada. Se rechazan entradas mayores en lugar de truncarlas. Cada ejemplo utiliza una caché nueva; base y LoRA se cargan en procesos separados. Se guardan hash de mensajes, hash de tokens y respuesta original, incluido `finish_reason` para identificar respuestas limitadas por longitud. Ambos reciben exactamente el mismo contexto. No se ajusta el prompt después de ver un resultado.

Para verificar se extrae el primer bloque de código Markdown si existe, con el extractor ya usado en el proyecto. Se prepara una copia del contrato original sustituyendo únicamente la solución candidata. Python/Java/SQL generados no se ejecutan ni compilan en el host. No se ejecutan instrucciones del modelo como comandos del orquestador.

Docker conserva `--network none`, imágenes fijadas por ID, `--pull never`, usuario sin privilegios, raíz y entrada de solo lectura, eliminación de capabilities, no-new-privileges, límites de CPU/PID/memoria/swap y directorios temporales acotados. Cada candidato se ejecuta en su contenedor y se comprueba su limpieza. Docker es defensa adicional, no una frontera de seguridad absoluta. Los contratos y extractores tampoco prueban semántica completa ni resistencia absoluta a candidatos adversariales que intenten eludir tests.

## Presupuesto

Se conserva el techo de 600 segundos para generación base, LoRA y verificación juntas, RSS vigilado de 4 GiB en generación y guía MLX 3072 MiB. Caché libre MLX 64 MiB. Durante verificación, el trabajador tiene 256 MiB RSS vigilado y el contenedor 256 MiB de memoria/swap máxima. No se solapa la inferencia con contenedores. Salidas máximas vigiladas 16 MiB, payloads Docker acumulados 4 MiB, sin gasto externo. Se requiere margen previo de 2 GiB libre más inactivo y 1 GiB de disco; no garantiza que todos los recursos quepan en memoria.

Los watchdogs RSS y disco agregado son por muestreo cada 20 ms; pueden existir excesos entre observaciones. La guía MLX no es un límite duro de memoria unificada/GPU. Se aplican límites POSIX de CPU y tamaño por archivo antes de cargar dependencias en los trabajadores. El reloj total del supervisor detiene el trabajo al agotarse; la limpieza de emergencia puede añadir hasta tres operaciones Docker de dos segundos cada una, como en el sandbox existente. Offline de Hugging Face y denegación de conexiones Python durante generación son medidas adicionales, no un aislamiento de red del host.

## Evidencia, fallos y recuperación

Todos los resultados nuevos quedan en `local_autopilot/functional-nullability-smoke-v1/`: inicio, comprobación Docker, `base.jsonl`, `lora.jsonl`, logs, `checks.jsonl`, `verification.json`, payloads de contenedores, recibo de limpieza y `summary.json`. El informe específico verifica hashes y reconstruye conteos. No se modifica ni sobrescribe el adaptador ni los experimentos previos.

Una extracción fallida es un fallo del candidato. Errores Docker, OOM, timeout de infraestructura o limpieza no verificada son fallos de infraestructura, no una regresión funcional atribuible al modelo. Se detiene tras dos errores consecutivos de infraestructura o inmediatamente ante limpieza fallida; si faltan comprobaciones no se produce una comparación completa engañosa. Una regresión funcional no detiene el resto: se necesita observar los once pares.

Ctrl+C intenta detener el trabajador y limpiar el contenedor propio desde el supervisor. Un cierre abrupto puede dejar estado `incomplete`. No se regenera ni se sobrescribe automáticamente ningún ensayo, incluso si fue bloqueado. Conserva el directorio para revisión antes de un nuevo ID. El informe genérico de Autopilot no integra aún este ensayo: usa `functional_compare report`.

Solo si se informa limpieza fallida o un cierre abrupto durante verificación, después de confirmar que el proceso ya terminó, puedes ejecutar la recuperación limitada al contenedor propio de este ensayo:

```bash
.venv/bin/python -m josue.autopilot.functional_compare cleanup
.venv/bin/python -m josue.autopilot.functional_compare report
```

La recuperación comprueba la etiqueta de propiedad y nunca elimina otros contenedores, archivos o resultados; añade un recibo nuevo y conserva el estado histórico original. No reanuda la generación. Una mejora en estos once contratos será evidencia de desarrollo sobre esta muestra; no promociona automáticamente el adaptador ni demuestra mejora general.
