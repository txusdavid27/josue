# Corrección candidata de máscara — no aplicada

Cambia únicamente el límite superior de índices de targets: <= por <. La dependencia instalada se conserva intacta y se fija por SHA-256.

Nueve casos CPU con la función instalada y adaptador NumPy, cinco con padding contado indebidamente. El candidato coincide con un oráculo independiente en los nueve. MLX nativo sigue NO VERIFICADO porque Metal no está accesible desde el entorno gestionado.

No hay autorización de entrenamiento, aplicación automática del parche ni medición de mejora del modelo. Debe verificarse también el tratamiento de batches sin objetivos supervisados.
