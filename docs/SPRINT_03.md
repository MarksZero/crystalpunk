# Sprint 3 — Progresión

- Asistente para previsualizar y aplicar una subida de nivel sin modificar antes de confirmar.
- PV iniciales a nivel 1; cálculo de incrementos por promedio, dado o introducción manual final.
- Registro persistente de progresión y decisiones de personaje; avisos sobre ASI/dotes, rasgos y hechizos pendientes.
- La automatización usa los rasgos que los catálogos contienen; **las 12 clases base no tienen rasgos estructurados suficientes**.
- Las listas completas de hechizos, dotes y reglas de progresión necesitan fuentes autorizadas y validación; no se inventan.
- Todo se publica en `desarrollo-sprints`; `master` sigue estable.

Verificación manual: crear un Fighter nivel 1, calcular PV iniciales si estaban en cero, previsualizar nivel 2, confirmar, guardar, cargar y comprobar PV, nivel y registro de cambios.