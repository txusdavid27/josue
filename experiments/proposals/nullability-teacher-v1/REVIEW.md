# Propuesta Teacher — nulabilidad v1

ID: nullability-teacher-v1

Seis candidatos: tres Python y tres SQLite. Solo referencias correctas; no contiene mutantes.

Validación de origen: ap-ebcc3277783948a4839e7612cb2b8a02; referencias 6/6 y mutantes rechazados 12/12.

Estado: propuesta para revisión, training_eligible=false. No combina ni sustituye los 50 Teacher, no crea train/valid y no entrena.

Las referencias están anidadas bajo candidate; los lectores Teacher/SFT actuales rechazan este formato. La promoción requiere una transformación y validación separadas, sin usar los benchmarks como material Teacher.

Los hashes verifican integridad respecto al journal local, no autenticidad frente a un atacante que pueda reescribir todos los artefactos. No se afirma mejora del modelo ni independencia semántica universal.
