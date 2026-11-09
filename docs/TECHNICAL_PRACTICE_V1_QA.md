# INFORME QA — JOSUÉ: preparación del siguiente ciclo técnico

**Objetivo:** continuar hacia otro entrenamiento con práctica independiente sobre debilidades conocidas y comandos de verificación ejecutables por el usuario.

**Cambios realizados:** nuevo `technical_cycle.py`, tests `test_autopilot_technical_cycle.py`, cuatro candidatos y ocho mutantes en `experiments/proposals/technical-practice-v1/`, manifiesto de integridad, pin del código/verificador y propuesta de entrenamiento inactiva. Documentación `TECHNICAL_PRACTICE_V1.md`. Se conserva `feat/autopilot-v0.9` y el trabajo existente, sin cambios en main, fuentes históricas fijadas, adaptadores, datos o benchmarks reservados.

**Validación:** la auditoría previa `functional_recovery report` confirmó de nuevo la evidencia base 1/11 y LoRA 2/11. `technical_cycle check` real devuelve ready con cuatro referencias y ocho mutantes, sin coincidencias exactas normalizadas contra los conjuntos existentes. El wrapper Java especifica cero imports y tipos cualificados. `PYTHONPATH=src .venv-training/bin/python -m unittest discover -s tests`: 319 pruebas aprobadas en 25.258 s, incluidas ocho nuevas con mocks. Cubren protocolo Java, fuentes como datos sin ejecución en host, referencias/mutantes, mutantes supervivientes, fallos de infraestructura, watchdog ilegible, no sobrescritura e interrupción incompleta. Persisten advertencias ResourceWarning de SQLite de la batería existente. `git diff --check` aprobado. La corrección funcional nativa de estas cuatro referencias y sensibilidad de sus tests quedan NO VERIFICADO hasta que el usuario ejecute verify; los mocks no constituyen esa prueba.

**Rendimiento:** el nuevo módulo no carga modelos. Tiempo/memoria de QA Docker y del próximo entrenamiento NO MEDIDO. Verificación propuesta bajo 60 s, trabajador RSS 256 MiB y contenedor 256 MiB. No se incrementan los techos del flujo de verificación anterior; no se altera la política general de auditoría.

**Independencia:** ejecución local con Docker e imágenes existentes. Sin instalaciones, descargas, nuevos servicios ni APIs. Se conserva la capacidad de trabajar offline.

**Economía:** cero gasto externo, ningún entrenamiento ejecutado en esta preparación. Electricidad NO MEDIDO. Se priorizan cuatro referencias acotadas sobre otro entrenamiento sin nuevos datos verificados.

**Aprendizaje:** candidatos sobre guardas, tipos estrictos, exactitud decimal y protocolo Java. Se comparte la habilidad general, sin copiar los casos usados para evaluar. Los candidatos siguen sin elegibilidad Teacher; no se actualizan pesos ni se incorpora la validación a train.

**Riesgos:** exclusión exacta no elimina similitud semántica ni sesgo al desarrollar contra una validación conocida. Cuatro referencias son un bloque inicial pequeño. Tests nativos pendientes; no asumir que los mutantes son rechazados hasta observar Docker. RSS y almacenamiento agregado son límites vigilados por muestreo, no aislamiento absoluto. El supervisor falla cerrado si un proceso activo pierde observabilidad de RAM; contempla la carrera de terminación con confirmación acotada.

**Resultado:** APROBADO CON LIMITACIONES para integridad y orquestación probada con mocks. Admisión de datos, QA nativo y siguiente entrenamiento pendientes. La propuesta de 20 iteraciones permanece inactiva; requiere aprobar el aumento de presupuesto y verificar previamente su lanzador.

**Siguiente acción recomendada:** el usuario ejecuta check, verify y report. Si obtiene cuatro referencias correctas y ocho mutantes rechazados, revisar admisión y crear una exportación SFT nueva antes de aprobar y ejecutar el entrenamiento de 20 iteraciones.
