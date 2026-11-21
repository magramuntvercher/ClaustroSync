# Prueba integral de 18 grupos

## Escenario

El escenario usa las cargas reales cargadas del centro y un reparto docente simulado. Los 18 grupos tienen tutor. Tres tutores también imparten una especialidad. Hay ocho especialistas por tramos de cursos, tres docentes de apoyo y un profesor deshabilitado. El especialista de Música de 4.º–6.º tiene MATERIAL activado. El especialista de Música de 1.º–3.º lo tiene desactivado. Un tutor tiene Dictamen y otro tutor especialista tiene activada la opción de MATERIAL para comprobar que recibe una sola sesión.

El plan incluye tres bloqueos docentes, una reunión, cuatro asignaciones manuales, una excepción explícita de Tutoría, dos coordinaciones con franjas fijas y una relación de Inglés con dos docentes permitidos. Una coordinación tiene una sesión adicional en Octubre–Mayo.

Para reproducirlo desde la raíz, con el entorno de desarrollo activado:

```bash
python -m examples.centre_demo sepjun --seconds 30
python -m examples.centre_demo octmay --seconds 30
```

La ejecución devuelve métricas en JSON y falla si el horario incumple la auditoría independiente. Se usó OR-Tools 9.15.6755 con cuatro trabajadores. Se ejecutaron ambos periodos con 30 segundos de presupuesto por búsqueda.

## Resultados

| Medida | Septiembre–Junio | Octubre–Mayo |
| --- | ---: | ---: |
| Estado | `OPTIMAL` | `FEASIBLE` |
| Tiempo del solver | 15,68 s | 30,03 s |
| Actividades solicitadas | 405 | 586 |
| Actividades colocadas | 405 | 586 |
| Sesiones curriculares incluidas | 360 | 540 |
| Desviación total respecto a minutos oficiales | 4.590 min | 3.510 min |
| Máxima diferencia A/B/C | 15 min | 15 min |
| Repeticiones de asignatura el mismo día | 0 | 1 |
| Pares grupo-asignatura solo por la tarde | 0 | 11 |
| Desequilibrio ponderado mañana/tarde | 0 | 478 |
| Dobles de Lengua y Valenciano | 0 | 0 |
| Dobles de Matemáticas | 0 | 0 |
| EF tras el patio desde 3.º | 3 | 6 |
| Franjas sin sustituto disponible | 0 | 0 |
| Asignaciones a no especialistas con especialista compatible | 0 | 3 |
| Tutores con MATERIAL y ATENCIÓN PADRES de menos de 60 min | 0 | 9 |
| Score global | `(4590, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0)` | `(3510, 0, 1, 11, 478, 0, 0, 6, 0, 30, 90)` |
| Niveles con óptimo demostrado | 11 de 11 | 2 de 11 |
| Auditoría independiente | Superada | Superada |

Las actividades incluyen currículo, MATERIAL, ATENCIÓN PADRES, Dictamen, cargos y reservas. El tiempo incluye el proceso del solver y su comprobación interna. La auditoría independiente se ejecuta después.

En Septiembre–Junio, las tres EF tras el patio permanecen en el óptimo lexicográfico de este escenario. Las métricas de mañana/tarde son cero porque ese periodo carece de sesiones de tarde.

En Octubre–Mayo se demostraron los óptimos de desviación oficial y equilibrio A/B/C. El tiempo se agotó durante el tercer nivel, con una repetición en el mismo día. Los niveles posteriores quedaron sin prueba de óptimo. Entre los resultados mejorables sin certificar están la concentración de tarde, el equilibrio mañana/tarde, EF tras el patio, la preferencia de especialistas y las franjas de 60 minutos de los tutores. El horario completo pasó la auditoría, por lo que no se repitió con 60 segundos.

## Auditoría y estabilidad

La auditoría reconstruye ocupaciones, cargas y métricas a partir de las asignaciones y de las duraciones del calendario. Comprueba solapes docentes y de grupo, bajas, permisos, tutorías y excepciones, bloqueos, asignaciones manuales, Dictamen, cargos y deberes docentes. También comprueba los recuentos exactos de currículo, los máximos diarios y consecutivos, los minutos reales, la diferencia entre paralelos y el score. Las pruebas de regresión verifican ambos periodos y comprueban que la auditoría rechaza un docente deshabilitado o una métrica alterada.

La primera distribución de prueba sobrecargaba al tutor de 1.ºA en Septiembre–Junio. La validación detectó 18 sesiones para 17 franjas docentes disponibles. El escenario definitivo redistribuye Conocimiento del Medio en los tres grupos con tutores especialistas. No se detectaron defectos del backend en la ejecución final.

El backend está en condiciones de iniciar una migración incremental de la interfaz. Aún queda medir el rendimiento con el reparto docente, los bloqueos y los cargos reales, y comprobar que la interfaz distingue un horario válido con optimización parcial de un óptimo demostrado.
