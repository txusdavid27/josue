# Primer ensayo de entrenamiento — pendiente de presupuesto

Prerrequisito cerrado: nueve casos MLX nativos de máscara y supervisión vacía.

Se propone una única prueba de ejecución: 2 iteraciones, batch 1, contexto 512, 4 capas LoRA/rank 8, máscara de prompt y checkpointing. No es una prueba de mejora.

Límites propuestos: 600 s, vigilancia RSS 4096 MiB, guía de memoria MLX 3072 MiB, 256 MiB de salidas y gasto externo cero. La guía MLX no es un límite duro y el RSS es por muestreo; no se afirma una cuota absoluta de memoria total/GPU.

No se modificó la política actual de auditoría. Este archivo no autoriza ejecución ni aumenta presupuestos. El campo train sigue false. Primero se requiere aprobación explícita del usuario; después se debe aplicar supervisión y comprobar recursos antes de cargar pesos. Si no hay margen suficiente, se registra el bloqueo.

Salida nueva prevista: local_adapters/josue-nullability-smoke-v1. No existe al preparar la propuesta. No se reanuda ni sobrescribe un adaptador anterior. Sin servicios externos, sin descarga de modelo y sin cambios de main o benchmarks.
