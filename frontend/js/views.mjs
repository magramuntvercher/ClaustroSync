import { DAYS, PERIODS, getRows, slotKey, subjectLabel, teacherDisplayName } from './state.mjs';
import { logoPreview } from './school-logo.mjs';
import { readableIssue, validationSummary } from './results.mjs';

export const STEPS = ['Curso y periodo', 'Plan lectivo', 'Cargos y restricciones', 'Profesorado', 'Propuesta automática de reparto docente', 'Revisión / ajustes manuales', 'Cobertura', 'Validar', 'Generar horarios', 'Revisar'];

export const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
export const option = (value, label, selected) =>
  `<option value="${esc(value)}" ${String(value) === String(selected) ? 'selected' : ''}>${esc(label)}</option>`;
export const heading = (title, intro) => `<header class="screen-heading"><h1>${title}</h1><p>${intro}</p></header>`;
const personOptions = (teachers, selected) => option('', 'Selecciona un docente', selected)
  + teachers.map(t => option(t.id, teacherDisplayName(teachers, t), selected)).join('');
const slotOptions = (slots, selected) => option('', 'Selecciona una franja', selected)
  + slots.map(s => option(slotKey(s), `${DAYS[s.day - 1]} · S${s.number} · ${s.start}–${s.end}`, selected)).join('');

export function timetable(slots, lookup = () => '', label = 'Franjas semanales', palette = {}) {
  const numbers = [...new Set(slots.map(s => s.number))];
  return `<div class="table-scroll" tabindex="0" aria-label="${esc(label)}"><table class="schedule">
    <thead><tr><th scope="col">Franja</th>${DAYS.map(day => `<th scope="col">${day}</th>`).join('')}</tr></thead>
    <tbody>${numbers.map(n => `${n === 3 ? `<tr class="recess" style="--recess-colour:${esc(palette.Patio || '#deedfa')}"><th scope="row">Patio</th><td colspan="5">10:15–10:45</td></tr>` : ''}
      <tr><th scope="row">S${n}</th>${DAYS.map((_, i) => {
        const slot = slots.find(s => s.day === i + 1 && s.number === n);
        return slot ? `<td><div class="slot ${slot.start >= '14:00' ? 'afternoon' : ''}"><time>${slot.start}–${slot.end}</time>${lookup(slot)}</div></td>` : '<td class="no-slot">—</td>';
      }).join('')}</tr>`).join('')}</tbody></table></div>`;
}

export function periodView(config, state) {
  const slots = config.periods[state.period].slots;
  const logo = logoPreview(config, state);
  return `${heading('Curso y periodo', 'Elige el periodo lectivo para preparar los horarios del centro.')}
  <section class="panel"><div class="panel-head centre-header">
    <label>Curso escolar <input type="text" aria-label="Curso escolar" data-field="school-year"
      maxlength="35" value="${esc(state.school_year)}" required></label>
    <button class="text-button" data-action="school-year-auto" ${state.school_year_auto ? 'disabled' : ''}>Usar curso actual</button>
  </div></section>
  <section class="panel allocation-panel"><h2>Logo del centro</h2>
    <div class="allocation-actions">
      ${logo ? `<img class="school-logo" src="${esc(logo)}" alt="Vista previa del logo del centro">
        <span>${esc(state.school_logo?.name || 'Logo de la configuración del centro')}</span>` : ''}
      <label class="secondary file-input">${logo ? 'Cambiar logo' : 'Seleccionar logo'}
        <input type="file" data-field="school-logo" accept="image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp">
      </label>
      ${logo ? '<button class="text-button" data-action="remove-logo">Quitar logo</button>' : ''}
    </div><p>PNG, JPG o WEBP · hasta 512 KB</p>
  </section>
  <section class="section"><h2>Periodo lectivo</h2><div class="period-grid" role="radiogroup" aria-label="Periodo lectivo">
    ${Object.entries(PERIODS).map(([key, title]) => `<label class="period-card ${state.period === key ? 'selected' : ''}">
      <span class="calendar-icon" aria-hidden="true"></span>
      <span><strong>${title}</strong><small>${config.periods[key].slots.length} franjas semanales · ${key === 'octmay' ? 'mañana y tarde' : 'solo mañana'}</small></span>
      <input type="radio" name="period" value="${key}" ${state.period === key ? 'checked' : ''}></label>`).join('')}
  </div></section>
  <section class="panel schedule-panel"><div class="panel-head"><div><h2>Franjas semanales</h2><p>Mapa de la jornada lectiva · ${PERIODS[state.period]}</p></div>
    <span class="quiet-badge"><i></i> ${slots.length} franjas</span></div>${timetable(slots)}</section>`;
}

export function curriculumView(config, state) {
  const rows = getRows(config, state, state.grade);
  const count = rows.reduce((sum, row) => sum + row.sessions_required, 0);
  const limit = config.periods[state.period].slots.length;
  return `${heading('Plan lectivo', 'Ajusta las sesiones semanales de cada curso. Los minutos oficiales son de solo lectura.')}
    <section class="panel"><div class="panel-head"><div><h2>Asignaturas por curso</h2><p>El reparto se aplica a los grupos A, B y C del mismo curso.</p></div>
      <label>Curso <select aria-label="Curso" data-field="grade">${[1, 2, 3, 4, 5, 6].map(n => option(n, `${n}.º de Primaria`, state.grade)).join('')}</select></label></div>
    <div class="table-scroll"><table class="data-table"><thead><tr><th scope="col">Asignatura</th><th scope="col">Sesiones semanales</th><th scope="col">Minutos oficiales</th></tr></thead>
    <tbody>${rows.map(row => `<tr><th scope="row">${esc(subjectLabel(row.subject))}</th>
      <td><input class="number" type="number" min="0" step="1" inputmode="numeric" aria-label="Sesiones de ${esc(subjectLabel(row.subject))}"
        data-field="sessions" data-subject="${esc(row.subject)}" value="${row.sessions_required}" required></td>
      <td>${row.weekly_minutes_required} min</td></tr>`).join('')}</tbody>
    <tfoot><tr><th scope="row">Sesiones del curso</th><td data-total class="${count > limit ? 'error-text' : ''}" colspan="2">${count} de ${limit} franjas</td></tr></tfoot>
    </table></div></section>`;
}

function checks(values, selected, field, id, labels) {
  return `<div class="check-grid">${values.map(value => `<label>
    <input type="checkbox" data-field="${field}" data-id="${esc(id)}" value="${esc(value)}"
    ${selected.includes(value) ? 'checked' : ''}> ${esc(labels(value))}</label>`).join('')}</div>`;
}

export function teacherView(config, state) {
  return `${heading('Profesorado', 'Añade el personal del centro y configura sus tutorías, especialidades y permisos.')}
    <section class="panel"><div class="panel-head"><div><h2>Equipo docente</h2><p>${state.teachers.length} docentes configurados</p></div>
    <button class="primary" data-action="add-teacher">+ Añadir docente</button></div>
    ${state.teachers.length ? state.teachers.map(t => `<details class="teacher" data-panel="${esc(t.id)}">
      <summary><strong>${esc(teacherDisplayName(state.teachers, t))}</strong><span class="quiet-badge">${t.enabled ? 'Habilitado' : 'De baja'}${t.tutor ? ' · ' + esc(t.tutor) : ''}</span></summary>
      <div class="teacher-body"><div class="form-grid">
        <label>Nombre<input type="text" data-field="name" data-id="${esc(t.id)}" value="${esc(t.name)}"></label>
        <label>Tutor de<select aria-label="Tutor de" data-field="tutor" data-id="${esc(t.id)}">
          ${option('', 'Sin tutoría', t.tutor)}${Object.keys(config.groups).filter(group => group === t.tutor ||
            !state.teachers.some(other => other.tutor === group)).map(group => option(group, group, t.tutor)).join('')}
        </select></label></div>
        <div class="check-grid">${[['enabled','Habilitado'],['specialist_material','MATERIAL de especialista'],['tiene_dictamen','Dictamen']]
          .map(([key, label]) => `<label><input type="checkbox" data-field="${key}" data-id="${esc(t.id)}" ${t[key] ? 'checked' : ''}> ${label}</label>`).join('')}</div>
        <fieldset><legend>Cursos permitidos</legend>${checks([1,2,3,4,5,6], t.courses, 'courses', t.id, n => `${n}.º`)}</fieldset>
        <fieldset><legend>Especialidades</legend><p>${t.specialties.length ? 'Especialista' : 'No especialista'}</p>
          ${t.specialties.length ? `<button class="text-button" data-action="clear-specialties" data-id="${esc(t.id)}">Marcar como no especialista</button>` : ''}
          ${checks(config.specialist_subjects, t.specialties, 'specialties', t.id, subjectLabel)}</fieldset>
        <p class="teacher-roles">Cargos del periodo · ${esc(state.plans[state.period].roles.filter(role => role.teacher === t.id).map(role => role.name).join(', ') || 'Sin cargos')}</p>
        <div class="allocation-actions"><button class="secondary" data-action="edit-teacher-locks" data-id="${esc(t.id)}">Editar asignaciones 🔒</button>
          <button class="text-button" data-action="add-role" data-id="${esc(t.id)}">Añadir cargo al docente</button></div>
        <fieldset><legend>Asignaturas que puede impartir</legend>${checks(config.subjects, t.subjects, 'subjects', t.id, subjectLabel)}</fieldset>
        <button class="text-button danger" data-action="remove-teacher" data-id="${esc(t.id)}">Quitar docente</button>
      </div></details>`).join('') : '<p class="empty">Añade un docente para empezar a configurar el equipo.</p>'}</section>`;
}

export function restrictionsView(config, state) {
  const plan = state.plans[state.period];
  const slots = config.periods[state.period].slots;
  return `${heading('Cargos y restricciones', 'Indica qué coordinaciones y bloqueos deben respetarse en este periodo.')}
    <section class="panel"><div class="panel-head"><div><h2>Cargos y coordinaciones</h2></div>
      <button class="secondary" data-action="add-role">+ Añadir cargo</button></div>
      ${plan.roles.map(role => `<div class="restriction"><div class="form-grid">
        <label>Nombre del cargo<input data-field="role-name" data-id="${esc(role.id)}" value="${esc(role.name)}"></label>
        <label>Docente<select aria-label="Docente" data-field="role-teacher" data-id="${esc(role.id)}">${personOptions(state.teachers, role.teacher)}</select></label>
        <label>Sesiones totales<input class="number" type="number" min="0" step="1" data-field="role-total" data-id="${esc(role.id)}" value="${role.total_sessions}"></label>
      </div><details data-panel="${esc(role.id)}"><summary>Franjas fijas · ${role.fixed_slots.length} seleccionadas</summary>
      ${checks(slots.map(slotKey), role.fixed_slots.map(slotKey), 'role-slot', role.id, key => {
        const slot = slots.find(s => slotKey(s) === key);
        return `${DAYS[slot.day - 1]} S${slot.number} · ${slot.start}–${slot.end}`;
      })}</details><button class="text-button danger" data-action="remove-role" data-id="${esc(role.id)}">Quitar cargo</button></div>`).join('')
      || '<p class="empty">No hay cargos configurados para este periodo.</p>'}</section>
    <section class="panel"><div class="panel-head"><div><h2>Bloqueos del profesorado</h2></div>
      <button class="secondary" data-action="add-block">+ Añadir bloqueo</button></div>
      ${plan.blocks.map(block => `<div class="restriction"><div class="form-grid">
        <label>Docente<select aria-label="Docente" data-field="block-teacher" data-id="${esc(block.id)}">${personOptions(state.teachers, block.teacher)}</select></label>
        <label>Franja<select aria-label="Franja" data-field="block-slot" data-id="${esc(block.id)}">${slotOptions(slots, block.slot && slotKey(block.slot))}</select></label>
      </div><button class="text-button danger" data-action="remove-block" data-id="${esc(block.id)}">Quitar bloqueo</button></div>`).join('')
      || '<p class="empty">No hay franjas bloqueadas para este periodo.</p>'}</section>`;
}

export function issuesList(issues, staff) {
  if (!issues.length) return '';
  return `<ul class="issues">${issues.map(issue => {
    const item = readableIssue(issue, staff);
    return `<li><strong>${esc(item.title)}</strong>${item.detail ? `<p>${esc(item.detail)}</p>` : ''}
      <details><summary>Detalle técnico</summary><code>${esc(item.code)}</code></details></li>`;
  }).join('')}</ul>`;
}

export function validationView(result, busy, staff) {
  const summary = result && validationSummary(result);
  return `${heading('Validar', 'Comprueba el plan y las restricciones antes de generar.')}
    <section class="panel status-panel" aria-live="polite">
      ${busy ? '<p>Comprobando la configuración…</p>' : summary ? `<h2>${summary.title}</h2>
        ${result.valid ? '<ul class="success-list"><li>✓ Todos los grupos tienen cobertura</li><li>✓ No se detectan docentes sobrecargados</li><li>✓ No se detectan reuniones incompatibles</li></ul><p>La generación comprobará si todas las condiciones pueden cumplirse a la vez.</p>' : issuesList(summary.issues, staff)}`
      : '<p>La comprobación detecta problemas de cobertura y conflictos conocidos de disponibilidad.</p>'}
      <button class="secondary" data-action="validate" ${busy ? 'disabled' : ''}>${result ? 'Volver a validar' : 'Validar configuración'}</button>
    </section>`;
}

export function generateView(busy) {
  return `${heading('Generar horarios', 'Con la configuración validada, ya puedes buscar un horario completo.')}
    <section class="panel status-panel" aria-live="polite">
      ${busy ? `<div class="indeterminate" role="progressbar" aria-label="Generando horarios"></div>
        <ol class="progress-stages"><li>Preparando horario <span>✓</span></li><li>Buscando una solución válida</li><li>Optimizando el horario, cuando haya una solución</li></ol>
        <p>La búsqueda y la optimización pueden tardar. El estado se actualizará cuando termine.</p>`
      : '<h2>Generación del horario</h2><p>El sistema buscará un horario completo y tratará de mejorarlo dentro del tiempo disponible.</p><button class="primary" data-action="generate">Generar horarios</button>'}
    </section>`;
}
