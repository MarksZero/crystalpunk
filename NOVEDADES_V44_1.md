# Crystalpunk v44.1 — Asistente de atributos (candidata)

## Métodos

- **Manual**: mantiene la edición de los seis campos como en v42/v44.0.
- **Arreglo estándar**: valores **15, 14, 13, 12, 10 y 8**, cada uno usado una vez.
- **Tiradas**: seis resultados de **4d6 descartando el dado menor**; se muestran los cuatro dados de cada tirada. Puedes volver a tirar si así lo permiten las reglas de tu partida.

Elige un valor por atributo. Si un valor ya está asignado a otro, los dos intercambian su posición. Dos tiradas con resultados iguales son entradas diferentes y no se pierden.

Los valores son un borrador hasta presionar **Aplicar valores a la ficha**. Ese botón reemplaza los seis campos, preservando bonificaciones raciales fijas **ya aplicadas al linaje actual** y los incrementos ASI manuales registrados por Builder. Los aumentos manuales hechos directamente sobre campos (sin registrar su origen) no se pueden reconstruir: revisa los atributos antes de pulsar Aplicar en un personaje avanzado.

La elección de método, los cuatro dados de cada tirada y la asignación se guardan con el personaje en JSON, además de los valores finales. Se respeta el guardado local sin AWS.

## Actualización sin perder personajes

1. Cierra Crystalpunk.
2. Copia `characters/` y `exports/` como respaldo.
3. Sobre tu carpeta `C:\Users\pablo\PycharmProjects\crystalpunk`, reemplaza solo `app.py`, `iniciar.py` y `requirements.txt`; agrega `ability_generation.py` y `NOVEDADES_V44_1.md`. Los JSON y `characters/` permanecen.
4. Con la `.venv` ya funcionando, no necesitas reinstalar si ya resolviste las dependencias, pero puedes ejecutar `python -m pip install -r requirements.txt`.
5. Ejecuta `python iniciar.py` como antes.

## Estado

La sintaxis, cálculos y persistencia del generador se prueban automáticamente. Falta la prueba visual de los dropdowns con Flet en Windows; por eso sigue siendo una **versión candidata**.
