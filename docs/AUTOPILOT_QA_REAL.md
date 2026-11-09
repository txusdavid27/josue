# INFORME QA — JOSUÉ: primera verificación Docker real

**Objetivo:** confirmar ejecución, evidencia y limpieza reales del backend Docker,
tras los bloqueos del entorno gestionado. La ejecución fue iniciada por el usuario
en su terminal; esta revisión inspeccionó los artefactos locales sin repetirla.

**Cambios realizados:** únicamente este informe y enlaces de estado en la
documentación. Sin cambios de código, main, política, contratos, datasets,
benchmarks, adaptadores o resultados originales.

**Validación:** ejecución `ap-00395a8834484c6c9adff5c7d1292dae`, con timestamp UTC
`2026-10-28T03:05:09.916818+00:00` (27 de octubre en Colombia).
Los seis contratos v2 se ejecutaron para base y LoRA: **12 verificaciones**, todas
con estados funcionales `passed`/`failed`, sin fallos de infraestructura.
Se recalcularon y coincidieron los hashes de implementación, resultado canónico,
evidencia original, benchmark, módulos de contrato y todos los inputs retenidos.
El journal registra eliminación del contenedor tras cada una de las 12 ejecuciones
y la confirmación independiente final del controlador registra `absent`.
`report` no muestra intentos incompletos ni limpieza pendiente para esa ejecución.
Esta confirmación se basa en recibos persistidos, no en una nueva consulta al daemon.
No se volvió a ejecutar la suite: no hubo cambios de código; el último resultado
previo de 126 pruebas aprobadas se conserva como antecedente, no como prueba nueva.

**Resultados:** base **2/6**, LoRA **2/6**; ganancia neta 0. Mejora localizada en
`py-v2-01`, regresión en `py-v2-02`. `verify: ok` significa que la evaluación se
completó correctamente; no que todas las respuestas fueran correctas. La parada
`regression` es la respuesta esperada de la política.

**Rendimiento:** 5,064 s para el intento completo. RSS máximo muestreado del worker:
24,92 MiB; no es el consumo total de Docker/VM ni un pico exacto. Sin medición nueva
de latencia de inferencia, GPU, energía o comparación controlada de rendimiento.

**Independencia:** socket Unix local, imágenes locales identificadas por hash,
red desactivada en los contenedores y sin servicios externos ni dependencias nuevas.

**Economía:** no se aumentaron presupuestos. El journal registra 128 MiB de límite
de memoria por contenedor y soporte declarado del daemon para CPU/memoria/swap/PIDs.
No se realizaron pruebas de saturación de cuotas en este intento. Gasto externo 0;
costo eléctrico NO MEDIDO.

**Aprendizaje:** no hubo inferencia ni entrenamiento. Se verificaron respuestas
que ya existían; no se demuestra aprendizaje neuronal ni mejora global del LoRA.
No se incorporaron contratos o respuestas reservadas a Teacher.

**Riesgos:** la ejecución normal y la limpieza del backend quedan verificadas en
este intento. Las cancelaciones, saturaciones y fallos deliberados siguen cubiertos
por mocks, no por pruebas Docker reales nuevas. Persisten los límites del watchdog
por muestreo y la ausencia de cuota dura integral del host/controlador/clientes.
Docker no es una frontera de seguridad absoluta. MLX integrado sigue pendiente.

**Resultado:** APROBADO CON LIMITACIONES para la ruta normal de verificación Docker
real de respuestas guardadas. El adaptador no debe promoverse como mejora del modelo:
se reprodujo la regresión y no hubo ganancia neta.

**Siguiente acción recomendada:** analizar por separado los fallos de manejo de None
y NULL y diseñar casos de desarrollo independientes, sin copiar los holdouts a
Teacher. Mantener entrenamiento y promoción deshabilitados hasta contar con una
propuesta revisable y evidencia de mejora sin regresiones.

Continuación: se prepararon [casos independientes de nulabilidad](NULLABILITY_DEVELOPMENT.md),
con [informe QA propio](NULLABILITY_QA.md). Su validación funcional es una etapa
separada y no se deduce de la ejecución del holdout descrita en este informe.
