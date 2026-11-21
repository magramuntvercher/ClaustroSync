# Instrucciones para trabajar en ClaustroSync

1. Lee primero [docs/RULES.md](docs/RULES.md) antes de proponer o hacer cambios.
2. Señala explícitamente cualquier cambio de reglas funcionales. Actualiza `docs/RULES.md` en la misma tarea y explica el impacto en el resumen.
3. Ejecuta `python -m pytest` desde la raíz antes de finalizar e informa del resultado. Si alguna comprobación queda bloqueada, indica el motivo.
4. Mantén separadas la interfaz, las reglas de dominio y el solver. La UI consume la API, las reglas expresan el comportamiento funcional y el solver traduce las reglas aprobadas a CP-SAT.

Consulta [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) para preparar el entorno y [docs/CODEX_TASKS.md](docs/CODEX_TASKS.md) para conocer el siguiente trabajo previsto.
