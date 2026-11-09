# Diagnóstico de los nueve fallos compartidos

La auditoría de evidencia reconciliada confirma 22 verificaciones: base 1/11, LoRA 2/11. Esta revisión examina únicamente los nueve pares que fallaron en ambos. No se ejecutó código candidato otra vez ni se cambiaron contratos. El resultado operacional original sigue siendo `failed`; los resultados funcionales proceden de la evidencia completa verificada.

## Hallazgos por caso

| Caso | Primer fallo observado en ambos | Diagnóstico y alcance |
|---|---|---|
| `java-div-10` | No compila: `Collectors` no resuelto. | **Mixto: integración y semántica.** La salida trae imports y clase completa aunque se pide solo método; el extractor conserva el método y el wrapper no importa `java.util.stream.Collectors`. Además, al leer el cuerpo se ve ausencia de guarda para `codes=null` y una conversión final a minúsculas, contraria a la salida en mayúsculas solicitada. Añadir el import no basta. |
| `py-sft-12` | `parse_port("+42")` devuelve un valor aceptado cuando debe ser `None`. | **Validación demasiado permisiva.** `int(value)` se usa como validación completa, sin verificar primero cadena y caracteres ASCII. |
| `python-div-03` | `filter_positive(None)` lanza TypeError. | **Nulabilidad exterior.** Falta la guarda inicial para devolver `[]`. La selección con `isinstance` también admite bool; este segundo defecto se infiere del código y no fue el primer fallo ejecutado. |
| `py-sft-20` | `sum_cents(None)` lanza TypeError. | **Nulabilidad exterior.** Además, `isinstance(value,int)` admite bool y `return total if total else None` transforma el cero en `None`. Estos dos defectos son de revisión estática, no nuevas mediciones. |
| `java-div-06` | Se obtiene `6.3` en vez de `6.25`. | **Pérdida de exactitud decimal.** Se elige una sobrecarga de `divide` con redondeo y escala del dividendo. El contrato pide una división exacta entre 100. La advertencia de API obsoleta no es la causa del fallo. |
| `python-div-04` | Rechaza ` A@Example.COM ` en lugar de devolver `a@example.com`. | **Regla de validación mal traducida.** La regex exige un solo carácter después del último punto. No representa el contrato de contener un punto sin comenzar ni terminar con él. El contrato es el de este ejercicio, no una validación universal de email. |
| `java-refactor-01` | NullPointerException al recorrer `order.items()`. | **Nulabilidad anidada.** Se conserva la guarda para `order`, pero se pierde la de `items`. La llamada con literal double `0.90` también incumple una instrucción de estilo del enunciado; no se le atribuye un error numérico observado. |
| `py-sft-10` | `stable_unique(None)` lanza TypeError. | **Nulabilidad exterior.** Base y LoRA conservan el mismo algoritmo sin la guarda; solo difieren en imports/anotaciones. No se afirma que todas las aserciones posteriores pasen: el proceso paró en la primera. |
| `py-candidate-null-02` | TypeError al recorrer la lista nula de un grupo. | **Nulabilidad interior.** Se protege `groups=None`, pero no un valor `None` dentro del diccionario. Introduce un filtro innecesario para contar; no se afirma que el predicado descarte los cuatro falsy citados, porque sí los incluye. |

En Java `normalizedCodes`, la primera avería no prueba que se haya ejecutado la semántica del método. Las infracciones de null y mayúsculas se identifican por lectura, no por un contrafactual ejecutado con imports corregidos. No se altera el conteo histórico para eliminar o arreglar este caso.

## Patrón conjunto

- **5/9** tienen como primer fallo registrado una colección nula no protegida. Tres son contenedores Python exteriores, uno una colección Java interior y otro la lista de un grupo Python interior.
- **2/9** fallan primero por validación de entrada incorrecta: puertos y email.
- **1/9** falla por redondeo decimal que el contrato no solicita.
- **1/9** mezcla el formato/imports del wrapper Java con infracciones semánticas visibles.
- En **8/9**, las respuestas base y LoRA son idénticas byte por byte. El noveno tiene diferencias de anotaciones/imports, sin corregir la lógica responsable del fallo.
- Ninguna de las 22 respuestas terminó por el límite de longitud registrado. No hay evidencia para explicar estos nueve fallos por salida cortada. Tampoco puede concluirse que más contexto, más permisos o más iteraciones los arreglarían.

Las primeras aserciones detienen la ejecución. Por ello el informe JSON separa `observed_first_failure` de `source_review_only`: los defectos secundarios no se cuentan como nuevos fallos experimentales.

## Qué revisar a continuación

1. **Aclarar el contrato de empaquetado Java en una propuesta separada.** Especificar el entorno de imports o exigir nombres cualificados para tipos no importados. No ampliar el wrapper ni corregir la respuesta retrospectivamente para subir el resultado. Cualquier cambio de protocolo exige versión/evaluación nueva y condiciones idénticas para ambos modelos.
2. **Preparar práctica independiente de cumplimiento de contratos.** Priorizar guardas exteriores/interiores, distinción entre bool y tipos exactos, valores vacíos/identidades, validación antes de conversión y aritmética decimal exacta. Usar tareas distintas, sin copiar estos IDs, enunciados, soluciones, fixtures o contraejemplos específicos de validación a Teacher.
3. **Verificar los nuevos candidatos antes de admitirlos.** References y mutantes incorrectos, verificación aislada, revisión de separación y presupuesto explícito antes de entrenar. Esta tarea no crea esos candidatos ni autoriza entrenamiento.

Los once ejemplos actuales ya sirven para orientar el desarrollo: no son una estimación final independiente de generalización. Los benchmarks reservados permanecen intactos y excluidos del material Teacher. No se promociona el LoRA automáticamente; la evidencia mantiene su mejora localizada en SQL y sus nueve fallos compartidos.

El registro estructurado está en `experiments/proposals/nullability-failure-diagnosis-v1/diagnosis.json`, con hashes de ambos candidatos, checks, prompts, outputs de error y procedencia. Su propósito es `analysis_only_not_teacher` y `training_eligible=false`.
