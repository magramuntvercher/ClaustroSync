import { partialTimetablePlan } from './partial-timetable.mjs';
import { buildPayload, coverageRows, subjectLabel, teacherDisplayName } from './state.mjs';
import { esc, heading, issuesList, option } from './views.mjs';

const teacherOptions = (teachers, id) => teachers.map(t => option(t.id, teacherDisplayName(teachers, t), id)).join('');
const subjectOptions = (subjects, value) => subjects.map(s => option(s, subjectLabel(s), value)).join('');

export function assignmentsView(config, state, selection, candidates, busy) {
  const teacher = state.teachers.find(t => t.id === selection.teacher);
  if (!teacher) return `${heading('Revisión / ajustes manuales', 'Fija qué docente impartirá cada asignatura y grupo.')}
    <p class="panel empty">Añade profesorado para fijar asignaciones.</p>`;
  const plan = state.plans[state.period];
  const permitted = new Set((candidates?.[teacher.id] || []).filter(row => row.subject === selection.subject).map(row => row.group));
  const assignments = plan.assignments.filter(row => row.subject === selection.subject);
  return `${heading('Revisión / ajustes manuales', 'Una asignación 🔒 fija el docente para todas las sesiones de esa materia y grupo.')}
    <section class="panel allocation-panel"><div class="form-grid">
      <label>Docente<select aria-label="Docente para asignar" data-field="allocation-teacher">${teacherOptions(state.teachers, teacher.id)}</select></label>
      <label>Asignatura<select aria-label="Asignatura para asignar" data-field="allocation-subject">${subjectOptions(config.subjects, selection.subject)}</select></label>
    </div>
    ${!teacher.enabled ? '<p class="alert">Este docente está deshabilitado. Revisa o quita sus asignaciones existentes.</p>' : ''}
    <div class="allocation-actions">
      <button class="secondary" data-action="lock-all" ${busy || !candidates ? 'disabled' : ''}>Seleccionar todos los grupos permitidos</button>
      <button class="text-button" data-action="unlock-subject">Limpiar asignaciones de esta materia</button>
    </div>
    ${busy ? '<p role="status">Consultando grupos permitidos…</p>' : ''}
    ${[1,2,3,4,5,6].map(grade => `<fieldset><legend>${grade}.º de Primaria</legend><div class="allocation-groups">
      ${Object.keys(config.groups).filter(group => config.groups[group] === grade).map(group => {
        const assigned = assignments.find(row => row.group === group);
        const own = assigned?.source === 'manual' && assigned.teacher === teacher.id;
        const blocked = assigned?.source === 'manual' && !own;
        const person = state.teachers.find(t => t.id === assigned?.teacher);
        const name = person && teacherDisplayName(state.teachers, person);
        return `<label><input type="checkbox" data-field="lock-group" data-id="${esc(group)}" ${own ? 'checked' : ''}
          ${busy || (!own && (blocked || !permitted.has(group))) ? 'disabled' : ''}>
          <strong>${esc(group)}</strong><small>${own ? '🔒 Fijado' : blocked ? '🔒 ' + esc(name || 'Otro docente') : assigned ? 'Automático' : permitted.has(group) ? 'Disponible' : 'No permitido'}</small>
        </label>`;
      }).join('')}</div></fieldset>`).join('')}
    </section>`;
}

export function coverageView(config, state, filters, staff, hasDraft, completion, busy) {
  const rows = coverageRows(config, state);
  const shown = rows.filter(row => (!filters.grade || config.groups[row.group] === Number(filters.grade))
    && (!filters.subject || row.subject === filters.subject)
    && (filters.teacher === 'uncovered' ? !row.teacher : row.teacher && (!filters.teacher || row.teacher === filters.teacher)));
  const manual = rows.filter(row => row.source === 'manual').length;
  const auto = rows.filter(row => row.source === 'automatic').length;
  const uncovered = rows.length - manual - auto;
  const partial = !hasDraft && partialTimetablePlan(buildPayload(config, state));
  return `${heading('Cobertura docente', 'Consulta el reparto confirmado por grupo y asignatura.')}
    <section class="panel allocation-panel">
      <div class="allocation-actions">
        ${uncovered && !hasDraft ? `<button class="primary" data-action="auto-assign" ${busy ? 'disabled' : ''}>Completar automáticamente lo que falta</button>` : ''}
        ${busy ? '<span role="status">Completando el reparto…</span>' : ''}
        ${hasDraft ? '<button class="secondary" data-action="review-proposal">Revisar y aceptar el borrador</button>' : ''}
        ${uncovered ? `<strong role="status">${uncovered === 1 ? 'Queda 1 relación sin profesor.' : `Quedan ${uncovered} relaciones sin profesor.`}</strong>
        <button class="secondary" data-action="show-uncovered">Ver relaciones pendientes</button>
        <button class="text-button" data-action="open-proposal">Ir a la propuesta</button>` : ''}</div>
      ${partial ? `<div class="allocation-actions">
        <button class="secondary" data-action="generate-partial" ${busy ? 'disabled' : ''}>Generar horario parcial</button>
        <span>Coloca solo las relaciones ya asignadas. Las otras ${partial.partial_scope.pending} seguirán pendientes.</span></div>` : ''}
      ${completion ? completionNotice(completion, filters.teacher === 'uncovered', staff) : ''}
      <dl class="stats"><div><dt>Manual 🔒</dt><dd>${manual}</dd></div><div><dt>Automático</dt><dd>${auto}</dd></div><div><dt>Sin cubrir</dt><dd>${uncovered}</dd></div></dl>
      <div class="form-grid">
        <label>Curso<select aria-label="Filtrar por curso" data-field="filter-grade">${option('', 'Todos', filters.grade)}${[1,2,3,4,5,6].map(n => option(n, `${n}.º`, filters.grade)).join('')}</select></label>
        <label>Profesorado<select aria-label="Filtrar por docente" data-field="filter-teacher">${option('', 'Docentes asignados', filters.teacher)}
          ${option('uncovered', 'Sin cubrir', filters.teacher)}${teacherOptions(state.teachers, filters.teacher)}</select></label>
        <label>Asignatura<select aria-label="Filtrar por asignatura" data-field="filter-subject">${option('', 'Todas', filters.subject)}
          ${subjectOptions(config.subjects, filters.subject)}</select></label>
      </div></section>
    <section class="panel"><div class="table-scroll" tabindex="0" aria-label="Reparto docente"><table class="data-table">
      <thead><tr><th>Grupo</th><th>Asignatura</th><th>Docente</th><th>Origen</th><th></th></tr></thead>
      <tbody>${shown.map(row => `<tr><th scope="row">${esc(row.group)}</th><td>${esc(subjectLabel(row.subject))}</td>
        <td>${esc(staff[row.teacher] || (row.teacher ? 'Docente eliminado' : '—'))}</td>
        <td>${row.source === 'manual' ? '🔒 Manual' : row.source === 'automatic' ? 'Automático' : 'Sin cubrir'}</td>
        <td>${row.teacher ? `<button class="text-button" data-action="clear-relation" data-group="${esc(row.group)}" data-subject="${esc(row.subject)}"
          aria-label="Quitar asignación de ${esc(row.group)} para ${esc(subjectLabel(row.subject))}">Quitar</button>` : ''}</td></tr>`).join('')
        || '<tr><td colspan="5">No hay relaciones que coincidan con los filtros.</td></tr>'}</tbody>
    </table></div></section>`;
}


function completionNotice(result, showPending, staff) {
  const labels = {
    complete: 'Reparto completado',
    partial: result.assignments.length ? 'Reparto parcialmente completado' : 'Reparto incompleto',
    unproven: 'Reparto sin demostrar en el tiempo disponible',
    infeasible: 'Reparto imposible con las obligaciones fijadas',
  };
  const count = result.assignments.length;
  return `<div class="status-panel" role="status"><strong>${labels[result.status]}</strong>
    <p>${count === 1 ? 'Se cubrió 1 relación nueva.' : `Se cubrieron ${count} relaciones nuevas.`}</p>
    ${result.timed_out && count ? '<p>Se agotó el tiempo de búsqueda. Las asignaciones comprobadas se han guardado.</p>' : ''}
    ${issuesList(result.diagnostics, staff)}
    ${showPending ? issuesList(result.uncovered, staff) : ''}</div>`;
}
