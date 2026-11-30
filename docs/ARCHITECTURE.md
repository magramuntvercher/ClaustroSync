# Arquitectura de ClaustroSync

| Capa | Ruta | Responsabilidad |
| --- | --- | --- |
| Interfaz | `frontend/` | Guiar la configuración y consumir la API del mismo origen. |
| API | `backend/app/main.py` | Exponer el servicio. Expone `GET /health`, `POST /validate` y `POST /solve`. |
| Reglas | `backend/app/rules.py`, `backend/app/validation.py` | Albergar el modelo de dominio y las validaciones funcionales independientes de FastAPI y OR-Tools. |
| Solver | `backend/app/solver/` | Traducir el modelo de dominio y las reglas aprobadas a variables, restricciones y objetivos de OR-Tools CP-SAT. |
| Pruebas | `tests/` | Comprobar la API, el dominio y el solver por separado. |

El flujo previsto es interfaz → API → dominio → solver. La API valida las entradas de transporte, el dominio valida los datos escolares y el solver devuelve sus resultados a la API mediante tipos del dominio. La API traduce el JSON al modelo `Plan`.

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

Abre `http://127.0.0.1:8000/` para usar el editor. FastAPI sirve el HTML, los estilos y los módulos JavaScript desde el mismo origen.

El editor carga `GET /configuration` para leer las franjas, el catálogo, los minutos oficiales y las sesiones de cada periodo. Envía el plan mediante `POST /validate` y, cuando la validación es correcta, mediante `POST /solve`. Solo el servidor decide si el plan cumple las reglas. La generación muestra actividad indeterminada mientras el servidor procesa la petición.

`frontend/js/state.mjs` adapta el estado editable al modelo de la API. `api.mjs` centraliza las peticiones, `views.mjs` presenta los pasos, `results.mjs` traduce diagnósticos y estados y `app.mjs` coordina la navegación. El navegador conserva localmente el equipo docente y los cambios de cada periodo. Las prioridades de asignación tienen un espacio en el estado y en el contrato de datos para su futura edición.

Ejecuta `node --test tests/frontend.test.mjs` para comprobar los módulos de interfaz y `python -m pytest` para la API y el solver.

## Validación de horarios

Cada `Plan` representa un periodo. El currículo y los cargos se declaran por separado de las sesiones. Los bloqueos, las reuniones y las sesiones fijas pueden reservar una franja para un docente o grupo. Las sesiones identificadas en `locked_sessions` conservan la asignación manual exacta.

`validate_plan(plan)` revisa los datos, los conflictos conocidos y las posibilidades individuales de cada actividad pendiente. `validate_plan(plan, complete=True)` comprueba además la cobertura de un horario presentado como completo. La disponibilidad individual de las actividades pendientes no garantiza que todas puedan colocarse juntas.

## Optimización y métricas

`backend/config/optimization_preferences.toml` contiene los pesos positivos, el umbral de paralelos y el multiplicador de equilibrio para materias de tres o más sesiones. `backend/app/optimization_preferences.py` valida esa configuración y define los once niveles en el orden aprobado en `RULES.md`.

El solver ejecuta primero la validación previa. Si es correcta, crea un modelo de viabilidad con restricciones duras y busca un horario completo sin objetivo. Solo después incorpora los objetivos y minimiza cada nivel por separado, fijando el óptimo demostrado antes de pasar al siguiente. Si termina por tiempo sin demostrar un óptimo, podrá devolver un horario factible con su estado y métricas, sin presentar esos niveles como óptimos. El score global es la tupla de penalizaciones ponderadas, ordenada de mayor a menor prioridad. Se compara lexicográficamente y un score menor es mejor. Los pesos escalan su componente y nunca compensan el empeoramiento de otro nivel.

| Métrica | Cálculo previsto |
| --- | --- |
| Desviación oficial total | Suma de diferencias absolutas entre minutos oficiales y programados por grupo y asignatura del currículo. |
| Máxima diferencia entre paralelos | Máximo de las diferencias entre el mayor y menor total de minutos de A/B/C para cada curso y asignatura comparable. Se publica el valor bruto y el score usa su exceso sobre el umbral. |
| Repeticiones en el mismo día | Suma de sesiones que exceden la primera del día por asignatura y grupo. |
| Concentración por la tarde | Número de pares grupo-asignatura con sesiones exclusivamente de tarde. |
| Desequilibrio mañana/tarde | Suma de diferencias absolutas entre los recuentos de mañana y de tarde por grupo y asignatura. Multiplica la contribución de las materias de tres o más sesiones por el factor configurado. |
| Dobles de Lengua y Valenciano | Número de pares consecutivos de la misma asignatura por grupo. |
| Dobles de Matemáticas | Número de pares consecutivos de Matemáticas por grupo. |
| EF tras el patio | Número de sesiones de EF a partir de 3.º en la primera franja tras el patio. |
| Franjas sin sustituto | Número de franjas sin un docente habilitado y disponible, teniendo en cuenta sesiones y bloqueos. |
| Asignaciones a docentes no especialistas | Sesiones de las cuatro materias preferentes asignadas a un docente habilitado y autorizado sin esa especialidad cuando existe un especialista compatible. Se excluyen las asignaciones fijas, las excepciones manuales y las preasignaciones únicas. |
| Tutores sin franja de 60 minutos | Tutores habilitados para los que ni MATERIAL ni ATENCIÓN PADRES dura 60 minutos. Dictamen tiene su propia regla dura y queda fuera de esta métrica. |
| Score global | Una tupla ordenada de once penalizaciones obtenida de `OptimizationPreferences.score`. |

Los minutos programados proceden de las duraciones reales del calendario. Patio y comida interrumpen los pares consecutivos. Septiembre/Junio aporta cero a ambas métricas de mañana/tarde. El viernes de Octubre/Mayo las franjas lectivas son de mañana.

Las preferencias de especialistas y de tutoría son los dos últimos niveles, después de sustituciones. `assignment_preference_metrics` calcula sus valores a partir del plan de entrada y un horario factible. La elegibilidad docente, las asignaciones fijas y las obligaciones de tutoría, Dictamen y MATERIAL opcional se validan antes de comparar la calidad.

## Generación de horarios y API

`backend/app/solver/model.py` agrupa las sesiones curriculares intercambiables y crea variables solo para combinaciones de franja y docente compatibles. Para un docente único se usan únicamente las variables de sus franjas. Las sesiones fijas se representan como ocupaciones constantes. El límite diario de dos sesiones también impide cualquier racha de tres en el mismo día.

`backend/app/solver/objectives.py` construye las expresiones de calidad y recalcula las métricas a partir del horario entregado. El solver conserva un horario válido como punto de partida y usa sus decisiones como sugerencias al optimizar. Si el modelo prueba inviabilidad, usa un conjunto suficiente de demandas incompatibles como diagnóstico cuando está disponible. Ese conjunto puede incluir más demandas que las estrictamente necesarias para explicar el conflicto.

`POST /validate` y `POST /solve` reciben un objeto con `period` (`octmay` o `sepjun`), `teachers`, `tutors`, `roles`, `sessions` y `locked_sessions`. Las listas `curriculum` y `assigned_teachers` identifican cada relación mediante `group` y `subject`. La primera usa `sessions_required` y, opcionalmente, `weekly_minutes_required`. La segunda usa `teachers`. Omitir `curriculum` carga el currículo del periodo, mientras que enviar `[]` permite resolver un plan sin currículo implícito. La documentación OpenAPI describe el esquema completo en `/docs`.

`/validate` comprueba los datos y devuelve diagnósticos sin ejecutar CP-SAT. `/solve` añade `time_limit_seconds`, `workers` y `optimize`. El resultado incluye las sesiones y reservas solicitadas y colocadas, las asignaciones, las métricas, el score, los diagnósticos, las advertencias y los niveles cuyo óptimo se demostró. Un plan rechazado por la validación o probado inviable devuelve `INFEASIBLE`. Sin horario ni prueba de inviabilidad, devuelve `UNKNOWN`. Si hay un horario válido y queda algún nivel por demostrar, devuelve `FEASIBLE`.

## Reparto docente previo

La interfaz permite configurar el profesorado y los cargos, fijar relaciones en **Asignaciones 🔒**, completar las vacantes y revisar el resultado en **Cobertura**. Las relaciones manuales y automáticas guardan su origen en el navegador. Ambas se convierten en preasignaciones de un único docente para la validación y la generación. El borrador local y el JSON exportado mantienen los dos periodos separados.

`POST /teacher-options` devuelve las relaciones que un docente puede impartir según las reglas de elegibilidad. `POST /assign-teachers` conserva las preasignaciones y propone un único docente por relación libre. Usa las restricciones de disponibilidad del modelo de horario para garantizar que las asignaciones devueltas pueden coexistir con el reparto fijo, los bloqueos y las obligaciones docentes. Optimiza cobertura, especialidades y carga máxima ocupada, en ese orden. La respuesta incluye las relaciones libres que siguen sin cubrir y solo devuelve el reparto, sin franjas ni horario.

El editor activa `require_teacher_coverage` al validar o generar. En ese modo, una relación curricular activa debe tener un docente asignado. Antes de habilitar la generación, la validación también comprueba la viabilidad del reparto fijado. Una configuración incoherente o de viabilidad aún indeterminada muestra diagnósticos y conserva el borrador.

## Revisión, sustituciones y exportación

Las vistas por grupo y docente proyectan la misma lista de sesiones. El borrador de revisión se guarda por periodo, junto con la configuración con la que se generó. Conserva una copia del horario generado y permite deshacer hasta cinco ediciones recientes o restaurar el original.

`POST /review` valida traslados, intercambios y sesiones pendientes sin ejecutar CP-SAT. Vuelve a comprobar las restricciones y recalcula la calidad y la disponibilidad. La búsqueda de huecos prueba las franjas del periodo y ordena las opciones por el score. Las sesiones pendientes permanecen en el borrador con docente, actividad y grupo, pero sin franja.

`POST /export-pdf` devuelve un PDF A4 horizontal del borrador activo. El colegio puede configurar su logotipo colocando un PNG en `backend/config/school-logo.png`. La paleta se define en `backend/config/activity_palette.json` y se comparte entre la interfaz y la exportación.


El editor usa `POST /teacher-proposal` para proponer el reparto y conserva el borrador en memoria hasta **Aceptar propuesta**. El cliente envía las asignaciones manuales como preasignaciones y recalcula las automáticas. La respuesta contiene relaciones, sin franjas. El indicador amarillo identifica alternativas comprobadas sobre las mismas franjas internas, con la misma categoría de especialista y la misma carga máxima. El verde indica que esa comprobación no detectó una alternativa equivalente.

El reparto construye primero una solución inicial: coloca las obligaciones fijadas y, en las relaciones libres, prueba especialistas, tutorías y el resto de materias. Revalida todas las sesiones de ese reparto parcial con las reglas duras antes de usarlo como punto de partida del optimizador. Si el optimizador se queda sin tiempo, se devuelve el mejor reparto ya comprobado y únicamente las vacantes restantes. La API separa el estado de cobertura del agotamiento de tiempo y devuelve un diagnóstico por relación pendiente. En Cobertura, **Completar automáticamente lo que falta** incorpora solo las nuevas relaciones comprobadas al reparto vigente. La pantalla de Propuesta mantiene su confirmación independiente.


La exportación PDF toma las sesiones colocadas del horario disponible, sin ejecutar la validación global. Los destinos se filtran por franjas reales, tanto en el editor como en el servidor. Si una edición de la configuración impide reabrir el horario para validarlo, sigue disponible su última copia guardada del mismo periodo para exportar. El logo personalizado se guarda como Data URL acotada en el borrador y en el JSON. El servidor comprueba el formato y ajusta la imagen proporcionalmente a su recuadro.

Cobertura permite generar un horario parcial con las relaciones confirmadas cuando aún quedan vacantes. El editor envía a la misma API solo el currículo cubierto y las obligaciones y reservas que afectan a sus docentes y grupos. El resultado se identifica como parcial y conserva ese alcance al editarlo o volver a abrirlo.
