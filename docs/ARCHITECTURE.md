# Arquitectura de ClaustroSync

| Capa | Ruta | Responsabilidad |
| --- | --- | --- |
| Interfaz | `frontend/` | Presentar datos y, cuando exista el contrato de horarios, consumir la API. |
| API | `backend/app/main.py` | Exponer el servicio. Por ahora ofrece `GET /health` para comprobar el arranque. |
| Reglas | `backend/app/rules/` | Albergar el modelo de dominio y las validaciones funcionales independientes de FastAPI y OR-Tools. |
| Solver | `backend/app/solver/` | Traducir el modelo de dominio y las reglas aprobadas a variables, restricciones y objetivos de OR-Tools CP-SAT. |
| Pruebas | `tests/` | Comprobar la API y, en fases posteriores, el dominio y el solver por separado. |

El flujo previsto es interfaz → API → dominio → solver. La API validará las entradas de transporte, el dominio validará los datos escolares y el solver devolverá sus resultados a la API mediante tipos del dominio. El contrato de generación se definirá al concretar el primer caso de uso.

## Desarrollo local

Desde la raíz del repositorio, con Python 3.12:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r tests/requirements.txt
python -m pytest
python -m uvicorn backend.app.main:app --reload --port 8000
```

Comprueba la API con `curl http://127.0.0.1:8000/health`. Para instalar solo el backend, usa `backend/requirements.txt`.

La base del frontend es HTML estático. Ábrela directamente o sírvela con `python -m http.server 8080 --directory frontend`.
