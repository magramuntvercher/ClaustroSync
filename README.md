# ClaustroSync

Generador de horarios y herramienta de planificación del claustro.

## Arranque en desarrollo

Requisitos: Python 3.12 y, para ejecutar las pruebas de JavaScript, Node.js.

1. Desde la raíz del repositorio, crea el entorno e instala las dependencias.

   ```bash
   python -m venv .venv
   .venv/bin/python -m pip install -r tests/requirements.txt
   ```

2. Arranca el backend.

   ```bash
   .venv/bin/python -m uvicorn backend.app.main:app --reload
   ```

3. El mismo proceso sirve el frontend, incluidos el HTML, los estilos y JavaScript. No requiere otro servidor ni compilación.
4. Abre [http://127.0.0.1:8000](http://127.0.0.1:8000) en el navegador.

En Windows, usa `.venv\Scripts\python.exe` en lugar de `.venv/bin/python`.

## Datos de partida

- `backend/config/centre.toml` contiene los 29 nombres de docente. Conserva los identificadores aunque se corrija un nombre. Las dos entradas «Amparo P.» tienen identificadores distintos y el editor las numera para poder distinguirlas.
- `backend/config/weekly_sessions.toml` contiene los recuentos reales de los 18 grupos para Octubre–Mayo y Septiembre–Junio.
- En **Curso y periodo → Logo del centro**, sube un PNG, JPG o WEBP de hasta 512 KB y 4096 × 4096 píxeles. La imagen se guarda en el navegador y viaja con el JSON de configuración. También puede definirse un logo inicial en `backend/config/school-logo.png`. El PDF funciona igualmente sin logo.
- El curso escolar se actualiza al recargar la aplicación a partir del 1 de septiembre (hora de Madrid). En **Curso y periodo** puedes indicar otro curso o volver a **Usar curso actual**. El curso se imprime en el PDF y el JSON conserva si se eligió el modo automático.
- El borrador se guarda en el navegador. Usa **Restablecer configuración inicial** para volver a los datos de partida y borrar el borrador y los horarios guardados en ese navegador. Exporta la configuración JSON antes si quieres conservarla.

## Primera prueba

Configura en **Profesorado** las tutorías, las materias autorizadas, las especialidades y los cursos. Añade obligaciones y bloqueos si corresponde. Después completa el reparto en **Cobertura**, valida, genera y abre **Revisar**. La configuración inicial solo aporta los nombres y las cargas de sesiones.

```bash
.venv/bin/python -m pytest
node --test tests/frontend.test.mjs
```
