# Reglas funcionales de ClaustroSync

## Grupos

18 grupos de EP. Cada curso de 1.º a 6.º tiene tres paralelos.

| Curso | Grupos |
| --- | --- |
| 1.º | 1.ºA, 1.ºB, 1.ºC |
| 2.º | 2.ºA, 2.ºB, 2.ºC |
| 3.º | 3.ºA, 3.ºB, 3.ºC |
| 4.º | 4.ºA, 4.ºB, 4.ºC |
| 5.º | 5.ºA, 5.ºB, 5.ºC |
| 6.º | 6.ºA, 6.ºB, 6.ºC |

## Asignaturas

Lengua, Valenciano, Matemáticas, Tutoría, Conocimiento del Medio, Inglés, EF, Plástica, Música, Religión / Atención Educativa, Lectura, Valores Cívicos y Éticos y Libre disposición. Religión / Atención Educativa corresponde a una sola carga oficial en la tabla y usa la clave existente `Subject.RELIGION`.

## Carga curricular semanal

Los minutos oficiales se fijan por curso y asignatura. Se usan como objetivo en ambos periodos. El centro configura por separado el número de sesiones para cada periodo. Tres sesiones de 45 minutos suman 135 minutos y tres de 60 suman 180 minutos.

| Asignatura (minutos semanales) | 1.º | 2.º | 3.º | 4.º | 5.º | 6.º |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Conocimiento del Medio | 135 | 135 | 135 | 180 | 135 | 180 |
| Música | 90 | 90 | 90 | 90 | 90 | 90 |
| Plástica | 45 | 45 | 45 | 45 | 45 | 45 |
| EF | 135 | 135 | 135 | 135 | 135 | 135 |
| Valenciano | 225 | 225 | 180 | 180 | 180 | 180 |
| Lengua | 225 | 225 | 180 | 180 | 180 | 180 |
| Inglés | 135 | 135 | 135 | 135 | 135 | 135 |
| Matemáticas | 225 | 225 | 225 | 225 | 225 | 225 |
| Religión / Atención Educativa | 90 | 90 | 90 | 45 | 90 | 45 |
| Tutoría | 45 | 45 | 45 | 45 | 45 | 45 |
| Lectura | — | — | 90 | 90 | — | — |
| Valores Cívicos y Éticos | — | — | — | — | 45 | 45 |
| Libre disposición | — | — | — | — | 45 | 45 |

Cada entrada curricular contiene `weekly_minutes_required` y `sessions_required`. El resumen destinado a la aplicación añade `scheduled_minutes`, que suma la duración real de cada franja asignada, y `difference_minutes`, calculada como minutos programados menos minutos oficiales. Los minutos oficiales nunca determinan automáticamente el número de sesiones.

La desviación absoluta de la carga oficial se minimiza como primera preferencia. La validación previa admite la diferencia entre minutos programados y minutos oficiales.

## Configuración inicial de sesiones

Los recuentos iniciales se contrastaron con los horarios de A/B/C de los seis cursos en los dos periodos. Los tres paralelos de cada curso coinciden. El centro puede editar [`backend/config/weekly_sessions.toml`](../backend/config/weekly_sessions.toml) por periodo, curso y asignatura. Los paralelos heredan el reparto de su curso y los minutos oficiales se consultan por separado.

Cada celda indica las sesiones de Octubre–Mayo / Septiembre–Junio.

| Asignatura | 1.º | 2.º | 3.º | 4.º | 5.º | 6.º |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lengua | 5 / 4 | 5 / 4 | 5 / 4 | 5 / 4 | 4 / 3 | 4 / 3 |
| Matemáticas | 5 / 3 | 5 / 3 | 5 / 3 | 5 / 3 | 4 / 3 | 5 / 3 |
| Valenciano | 5 / 3 | 5 / 3 | 5 / 3 | 5 / 3 | 5 / 3 | 5 / 3 |
| Conocimiento del Medio | 3 / 2 | 3 / 2 | 3 / 2 | 4 / 2 | 4 / 2 | 4 / 2 |
| Inglés | 3 / 2 | 3 / 2 | 3 / 2 | 3 / 2 | 3 / 2 | 3 / 2 |
| EF | 3 / 2 | 3 / 2 | 3 / 2 | 3 / 2 | 3 / 2 | 3 / 2 |
| Música | 2 / 1 | 2 / 1 | 2 / 1 | 2 / 1 | 2 / 1 | 2 / 1 |
| Plástica | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| Religión / Atención Educativa | 2 / 1 | 2 / 1 | 2 / 1 | 1 / 1 | 2 / 1 | 1 / 1 |
| Tutoría | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| Valores Cívicos y Éticos | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 1 / 1 | 1 / 1 |
| **Total** | **30 / 20** | **30 / 20** | **30 / 20** | **30 / 20** | **30 / 20** | **30 / 20** |

Lectura y Libre disposición siguen disponibles para los cursos con carga oficial, con cero sesiones por defecto. Para programarlas, redistribuye las sesiones del curso dentro de las 30 franjas de `octmay` o las 20 de `sepjun`. Un cero explícito en una materia del catálogo sin carga oficial para ese curso se admite como marcador y no genera una entrada curricular.

`validate_weekly_sessions` indica el periodo, el curso y cuántas sesiones exceden la capacidad. `validate_plan` realiza la comprobación por grupo.

## Reglas duras

1. Un profesor solo puede ocupar una actividad por franja.
2. Un grupo solo puede tener una sesión por franja.
3. Un profesor deshabilitado por baja o ausencia queda excluido de la autoasignación, el horario y las sustituciones.
4. Las asignaciones manuales bloqueadas con 🔒 son obligatorias. Si el docente está deshabilitado, el plan se rechaza antes del solver. El usuario debe quitar el bloqueo o cambiar el docente.
5. Tutoría corresponde al tutor del grupo, salvo excepción manual explícita.
6. Un tutor puede impartir Lengua y Matemáticas en su grupo. Para impartirlas en otros grupos necesita una excepción manual explícita.
7. El patio y la comida interrumpen las rachas consecutivas. Por ejemplo, S2 y S3 quedan separadas por el patio, y S4 de mañana y S5 de tarde quedan separadas por la comida. Se prohíben tres sesiones consecutivas. Además, para cada grupo y asignatura, se permite un máximo de dos sesiones por día aunque estén separadas por pausas u otras sesiones.
8. Hay que completar el número configurado de sesiones curriculares obligatorias.
9. Hay que respetar bloqueos, reuniones, coordinaciones y sesiones fijas.
10. Una actividad que exige 60 minutos solo puede ocupar una franja de exactamente 60 minutos.
11. Cada profesor puede ser tutor de un solo grupo. Cada tutor debe tener una sesión de MATERIAL y una de ATENCIÓN PADRES.
12. Dictamen es una condición individual del docente. Si se activa `tiene_dictamen`, se requiere una sesión adicional de exactamente 60 minutos.
13. El MATERIAL de especialista se aplica a especialistas que tengan activada la opción individual y carezcan de tutoría. Un tutor que también es especialista conserva el único MATERIAL de tutoría.
14. Los cargos y coordinaciones admiten un número total de sesiones y sesiones fijas por día y franja. La configuración puede variar por periodo.

## Materias preferentemente impartidas por especialistas

Inglés, Plástica, EF y Música. Se prioriza con fuerza a especialistas compatibles. Un docente no especialista requiere autorización expresa para la materia o una excepción manual válida. Si ya hay una asignación manual válida que fija el docente, se respeta esa asignación.

## Preferencias de optimización

El solver solo compara horarios que cumplen todas las reglas duras y completan todas las sesiones curriculares. Cada objetivo prevalece sobre todos los que vienen después. La disponibilidad para sustituciones nunca justifica dejar currículo sin programar.

1. Minimizar la suma de las desviaciones absolutas respecto a los minutos oficiales semanales de cada grupo y asignatura.
2. Equilibrar los minutos entre A/B/C del mismo curso y asignatura. El objetivo es una diferencia máxima de 15 minutos. Se penaliza el exceso sobre ese objetivo y se informa de la diferencia real.
3. Repartir las sesiones de una asignatura entre distintos días.
4. Evitar que una asignatura quede íntegramente por la tarde.
5. Equilibrar mañana y tarde, con más importancia en asignaturas de tres o más sesiones.
6. Evitar dobles consecutivas de Lengua y Valenciano.
7. Permitir dobles de Matemáticas con una penalización mucho menor.
8. Evitar EF inmediatamente después del patio a partir de 3.º de EP.
9. Procurar que quede al menos un docente habilitado y disponible para sustituciones en cada franja.
10. Priorizar especialistas compatibles en Inglés, Plástica, EF y Música para las asignaciones que se pueden decidir. Las asignaciones manuales válidas y las preasignaciones únicas siguen siendo obligatorias.
11. Procurar que, para cada tutor, al menos una de sus sesiones de MATERIAL o ATENCIÓN PADRES dure 60 minutos. Si ninguna puede ocupar una franja de 60 minutos, ambas pueden colocarse en otras franjas válidas. Dictamen tiene su propia sesión obligatoria de 60 minutos.

La desviación oficial y la diferencia entre paralelos se calculan con los minutos reales de las franjas. Las preferencias de mañana y tarde se aplican en Octubre/Mayo, que tiene sesiones de tarde. Los pesos y el umbral de equilibrio están en [`optimization_preferences.toml`](../backend/config/optimization_preferences.toml).

## Reparto de profesores

La fase previa permite configurar qué profesores están habilitados, sus tutorías y especialidades, cursos y materias permitidos, grupos y materias prioritarios y asignaciones manuales 🔒. Una lista de docentes permitidos limita las asignaciones automáticas. Cuando una relación asignatura-grupo tiene un único docente preasignado, o todos sus bloqueos fijan al mismo docente compatible sin contradecir una preasignación, el solver conserva ese docente para la relación. Si está deshabilitado o su asignación incumple una regla dura, el plan se considera inválido. El sistema informa del error y mantiene la asignación para que el usuario la revise.

## Periodos

Los planes Septiembre/Junio y Octubre/Mayo son independientes. El patio figura como referencia y queda fuera de las franjas lectivas.

| Franja | Septiembre/Junio, L–V | Octubre/Mayo, L–X | Octubre/Mayo, J | Octubre/Mayo, V |
| --- | --- | --- | --- | --- |
| S1 | 08:45–09:30 | 08:45–09:30 | 08:45–09:30 | 08:45–09:30 |
| S2 | 09:30–10:15 | 09:30–10:15 | 09:30–10:15 | 09:30–10:15 |
| Patio | 10:15–10:45 | 10:15–10:45 | 10:15–10:45 | 10:15–10:45 |
| S3 | 10:45–11:45 | 10:45–11:30 | 10:45–11:30 | 10:45–11:30 |
| S4 | 11:45–12:45 | 11:30–12:30 | 11:30–12:30 | 11:30–12:30 |
| S5 | | 14:45–15:45 | 14:45–15:25 | 12:30–13:15 |
| S6 | | 15:45–16:45 | 15:25–16:05 | |
| S7 | | | 16:05–16:45 | |

## Completar el reparto docente

El reparto automático añade un docente por relación asignatura-grupo sin cubrir. Las asignaciones 🔒 y los docentes ya asignados se conservan. Se busca la mayor cobertura posible, se prefieren especialistas compatibles y se procura repartir la carga. Se comprueba la disponibilidad en las franjas, con los cargos, Dictamen, MATERIAL, ATENCIÓN PADRES y bloqueos. Si una relación queda sin docente, se señala en Cobertura. En el flujo de preparación del reparto, todas las relaciones activas deben estar cubiertas antes de generar.

## Revisión del horario generado

Se puede mover o intercambiar una sesión flexible si el resultado cumple las reglas duras. La revisión conserva la franja de reuniones, bloqueos, coordinaciones fijas, Dictamen y sesiones explícitamente fijadas. En el editor, las relaciones marcadas 🔒 también conservan las franjas que se generaron para ellas. Dejarlas pendientes o cambiarlas requiere revisar primero la configuración y volver a generar.

La disponibilidad muestra por separado los docentes con hueco libre y los que están en REFUERZO / SUSTITUCIÓN. Ambos aportan cobertura. Los docentes de baja y quienes tengan otras actividades en esa franja quedan fuera.


## Propuesta de reparto antes de validar

La propuesta trabaja sobre las relaciones grupo-asignatura-docente. Respeta las asignaciones manuales 🔒. Para Tutoría, Lengua y Matemáticas elige al tutor del grupo. Si el tutor carece de disponibilidad, la relación queda pendiente. El centro puede fijar explícitamente a otro docente compatible para Lengua o Matemáticas. Las nuevas asignaciones tienen en cuenta las obligaciones docentes y las restricciones ya configuradas.

El borrador se puede ajustar antes de aceptarlo. Un cambio explícito de docente se guarda como manual 🔒 al aceptar. Solo el reparto confirmado se usa para validar y generar. La revisión muestra un resumen de relaciones pendientes y permite abrir esa lista.
