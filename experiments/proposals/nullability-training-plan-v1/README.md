# Propuesta de configuración — sin entrenamiento

512 tokens cubren los 56 ejemplos; el máximo observado es 325.

Parámetros candidatos: batch 1, 4 capas, rank 8, mask_prompt=true y grad_checkpoint=true, por continuidad con el experimento anterior. No se demuestra ajuste de memoria ni optimalidad. Iteraciones y salida de adaptador quedan sin definir.

No es una configuración lista para ejecutar. train=false y training_authorized=false. Antes de entrenar se deben resolver los presupuestos y revisar el límite de máscara/padding de la versión MLX instalada. No se modificó ninguna dependencia o adaptador.
