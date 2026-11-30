import { availablePdfTargets, pdfNotice, pdfTargets } from './pdf-targets.mjs';
import { DAYS, slotKey, subjectLabel } from './state.mjs';
import { esc, heading, issuesList, option, timetable } from './views.mjs';
import { solveSummary } from './results.mjs';
import { scheduleFor } from './timetable-state.mjs';

const activity = (row, staff) => row.activity === 'Sustitución'
  ? 'REFUERZO / SUSTITUCIÓN'
  : row.role ? staff[row.role] || row.activity : subjectLabel(row.activity);
const duration = slot => {
  const minutes = time => { const [hours, remainder] = time.split(':').map(Number); return 60 * hours + remainder; };
  return minutes(slot.end) - minutes(slot.start);
};
const slotLabel = slot => `${DAYS[slot.day - 1]} · S${slot.number} · ${slot.start}–${slot.end}`;

function metricCards(metrics) {
  return `<dl class="stats">${[
    ['Desviación oficial', metrics.official_minutes_deviation, ' min'],
    ['Máxima diferencia A/B/C', metrics.max_parallel_gap_minutes, ' min'],
    ['Repeticiones en un día', metrics.same_day_repeats, ''],
    ['Asignaturas solo de tarde', metrics.afternoon_only_subjects, ''],
    ['Desequilibrio mañana y tarde', metrics.morning_afternoon_imbalance, ''],
    ['Dobles de Lengua y Valenciano', metrics.language_doubles, ''],
    ['Dobles de Matemáticas', metrics.math_doubles, ''],
    ['EF después del patio', metrics.pe_after_recess, ''],
    ['Franjas sin sustituto', metrics.slots_without_substitute, ''],
  ].map(([title, value, suffix]) => `<div><dt>${title}</dt><dd>${value}${suffix}</dd></div>`).join('')}</dl>`;
}

function coverageView(slots, rows, selection, staff) {
  const filtered = rows.filter(row => (!selection.day || Number(selection.day) === row.slot.day)
    && (!selection.slot || Number(selection.slot) === row.slot.number));
  const personList = people => people.map(id => esc(staff[id] || id)).join(', ') || '—';
  return `<section class="panel"><div class="panel-head"><h2>Disponibilidad para sustituciones</h2>
    <div class="review-controls"><label>Día <select aria-label="Filtrar día" data-field="sub-day">${option('', 'Todos', selection.day)}
    ${DAYS.map((day, i) => option(i + 1, day, selection.day)).join('')}</select></label>
    <label>Franja <select aria-label="Filtrar franja" data-field="sub-slot">${option('', 'Todas', selection.slot)}
    ${[...new Set(slots.map(slot => slot.number))].map(n => option(n, `S${n}`, selection.slot)).join('')}</select></label></div></div>
    <div class="table-scroll"><table class="data-table"><thead><tr><th>Franja</th><th>Hueco libre</th><th>Refuerzo / Sustitución</th><th>Cobertura</th></tr></thead>
    <tbody>${filtered.map(row => {
      const interval = slots.find(slot => slotKey(slot) === slotKey(row.slot));
      return `<tr><th scope="row">${slotLabel(interval)}</th><td>${personList(row.free)}</td><td>${personList(row.support)}</td>
      <td>${row.free.length || row.support.length ? '✓ Cobertura' : '⚠ Sin sustituto disponible'}</td></tr>`;
    }).join('') || '<tr><td colspan="4">No hay franjas para esos filtros.</td></tr>'}</tbody></table></div></section>`;
}

function editorView(slots, assignments, fixed, editor, staff) {
  const row = assignments.find(item => item.id === editor.id);
  if (!row) return '';
  const swappable = assignments.filter(item => item.id !== row.id && item.slot && row.slot && !fixed.has(item.id)
    && slotKey(item.slot) !== slotKey(row.slot));
  const bySlot = new Map(slots.map(slot => [slotKey(slot), slot]));
  return `<section class="panel status-panel" aria-label="Editar sesión"><h2>${esc(activity(row, staff))} ${esc(row.group || '')}</h2>
    <p>${esc(staff[row.teacher] || '')} · ${row.slot ? slotLabel(bySlot.get(slotKey(row.slot))) : 'Pendiente de colocar'}</p>
    <div class="review-controls"><label>Nueva franja <select aria-label="Nueva franja" data-field="move-target">
      ${option('', 'Selecciona una franja', editor.target)}${slots.filter(slot => !row.slot || slotKey(slot) !== slotKey(row.slot))
        .map(slot => option(slotKey(slot), slotLabel(slot), editor.target)).join('')}</select></label>
      <button class="primary" data-action="review-move" ${editor.target ? '' : 'disabled'}>Mover sesión</button></div>
    ${swappable.length ? `<div class="review-controls"><label>Intercambiar con <select aria-label="Intercambiar con" data-field="swap-target">
      ${option('', 'Selecciona otra sesión', editor.other)}${swappable.map(item => option(item.id,
        [activity(item, staff), item.group, staff[item.teacher], slotLabel(bySlot.get(slotKey(item.slot)))].filter(Boolean).join(' · '),
        editor.other)).join('')}</select></label><button class="secondary" data-action="review-swap" ${editor.other ? '' : 'disabled'}>Intercambiar</button></div>` : ''}
    <div class="review-controls"><button class="secondary" data-action="review-suggest">Buscar hueco compatible</button>
      ${row.slot ? '<button class="text-button" data-action="review-pending">Dejar pendiente</button>' : ''}
      <button class="text-button" data-action="review-close">Cerrar edición</button></div>
    ${editor.suggestions ? `<h3>Huecos compatibles, por calidad</h3><ul class="suggestions">
      ${editor.suggestions.map(item => `<li><button class="secondary" data-action="apply-suggestion" data-slot="${slotKey(item.slot)}">
        ${slotLabel(bySlot.get(slotKey(item.slot)))}</button>
        ${item.warnings.length ? `<small>${esc(item.warnings.map(w => w.detail).join(' '))}</small>` : '<small>Sin empeoramientos de calidad.</small>'}</li>`).join('')
          || '<li>No hay huecos compatibles.</li>'}</ul>` : ''}
  </section>`;
}

export function pdfControls(config, state, staff, source, selection, pdf, savedOnly = false) {
  const available = availablePdfTargets(source.current.assignments, config.periods[state.period].slots, source.plan.teachers);
  const selected = pdfTargets(available, selection, pdf);
  const targets = [
    ...available.groups.map(id => ({ key: `group|${id}`, label: `Grupo ${id}` })),
    ...available.teachers.map(id => ({ key: `teacher|${id}`, label: staff[id] || id })),
  ];
  return `<section class="panel status-panel"><h2>Exportar a PDF</h2>
    <div class="review-controls"><label>Curso escolar<input aria-label="Curso escolar" data-field="pdf-year" maxlength="35" value="${esc(pdf.year)}"></label>
    <label>Contenido<select aria-label="Contenido del PDF" data-field="pdf-mode">${[
      ['current', 'Horario actual'], ['groups', 'Todos los grupos disponibles'], ['teachers', 'Todos los profesores disponibles'],
      ['selection', 'Selección múltiple'], ['substitutes', 'Tabla de sustituciones'],
    ].map(([key, title]) => option(key, title, pdf.mode)).join('')}</select></label>
    ${savedOnly && pdf.mode === 'current' && targets.length ? `<label>Horario guardado<select data-field="pdf-current-target">
      ${targets.map(target => option(target.key, target.label, `${selection.mode}|${selection[selection.mode]}`)).join('')}
      </select></label>` : ''}
    <button class="primary" data-action="export-pdf" ${!selected.length ? 'disabled' : ''}>Descargar PDF</button></div>
    ${savedOnly ? '<p>Se usarán las sesiones del último horario disponible de este periodo.</p>' : ''}
    <p role="status">${pdfNotice(available, selected, Object.keys(config.groups).length)}</p>
    ${pdf.mode === 'selection' ? `<fieldset><legend>Grupos y profesores</legend><div class="check-grid">${targets.map(target =>
      `<label><input type="checkbox" data-field="pdf-target" value="${esc(target.key)}"
      ${pdf.selected.includes(target.key) ? 'checked' : ''}> ${esc(target.label)}</label>`).join('')}</div></fieldset>` : ''}</section>`;
}

export function timetableReview(config, state, original, review, selection, editor, staff, issues, pdf, exportSource) {
  const summary = original ? solveSummary(original) : null;
  if (!review) return `${heading('Revisar', 'Consulta el resultado de la generación.')}
    ${summary ? `<section class="panel status-panel"><h2>${summary.title}</h2><p>${summary.detail}</p>
      ${issuesList([...issues, ...original.diagnostics, ...original.warnings], staff)}</section>` : ''}
    ${exportSource ? pdfControls(config, state, staff, exportSource, selection, pdf, true) : ''}`;
  const slots = config.periods[state.period].slots;
  const { current } = review;
  const assignments = current.assignments;
  const fixed = new Set(current.fixed_ids);
  const id = selection.mode === 'group' ? selection.group : selection.teacher;
  const bySlot = scheduleFor(assignments, selection.mode, id);
  const pending = assignments.filter(row => !row.slot);
  const warnings = [...original.warnings, ...current.warnings];
  return `${heading('Revisar', 'Consulta el horario, ajusta las sesiones y prepara la exportación.')}
    <section class="panel status-panel"><h2>${pending.length ? 'Horario con sesiones pendientes' : original.partial_scope ? 'Horario parcial generado' : summary.title}</h2>
      <p>${review.current === review.generated || !review.undo.length ? 'Horario generado' : 'Horario editado'}
      · ${assignments.length - pending.length} de ${original.requested_sessions} actividades colocadas
      · ${Number(original.elapsed_seconds).toFixed(1).replace('.', ',')} s de generación</p>
      ${original.partial_scope ? `<p>Incluye ${original.partial_scope.included} relaciones. Quedan fuera ${original.partial_scope.pending} relaciones sin asignar.</p>` : ''}
      ${!review.undo.length && !original.partial_scope ? `<p>${summary.detail}</p>` : ''}
      <div class="review-controls"><button class="secondary" data-action="review-undo" ${review.undo.length ? '' : 'disabled'}>Deshacer último cambio</button>
        <button class="text-button" data-action="review-restore" ${review.undo.length ? '' : 'disabled'}>Restaurar horario generado</button></div>
      ${issuesList([...issues, ...warnings], staff)}
    </section>
    ${pending.length ? `<section class="panel status-panel"><h2>Sesiones pendientes</h2><ul>${pending.map(row =>
      `<li><button class="text-button" data-action="review-edit" data-id="${esc(row.id)}">${esc(activity(row, staff))} · ${esc(row.group || staff[row.teacher])}</button></li>`).join('')}</ul></section>` : ''}
    ${editorView(slots, assignments, fixed, editor, staff)}
    <section class="panel status-panel"><div class="review-controls">
      <label>Vista <select aria-label="Vista de horario" data-field="review-mode">
        ${[['group','Por grupo'], ['teacher','Por profesor'], ['substitutes','Sustituciones']].map(([key, title]) => option(key, title, selection.mode)).join('')}</select></label>
      ${selection.mode === 'group' ? `<label>Grupo <select aria-label="Grupo" data-field="review-group">${Object.keys(config.groups).map(g => option(g, g, id)).join('')}</select></label>`
        : selection.mode === 'teacher' ? `<label>Docente <select aria-label="Docente" data-field="review-teacher">${Object.keys(review.plan.teachers).map(t => option(t, staff[t] || t, id)).join('')}</select></label>` : ''}
    </div></section>
    ${selection.mode === 'substitutes' ? coverageView(slots, current.coverage, selection, staff)
      : `<section class="panel"><div class="panel-head"><h2>${esc(selection.mode === 'group' ? id : staff[id] || id)}</h2></div>
      ${timetable(slots, slot => {
        const row = bySlot.get(slotKey(slot));
        if (!row) return `<small>${duration(slot)} min${selection.mode === 'teacher' ? ' · Hueco libre' : ''}</small>`;
        const locked = fixed.has(row.id);
        const colour = config.activity_palette?.[row.activity] || '#eef4f4';
        const title = activity(row, staff);
        const detail = selection.mode === 'group' ? staff[row.teacher] : row.group;
        const info = `<strong>${locked ? '🔒 ' : ''}${esc(title)}</strong><small>${esc(detail || '')}${detail ? ' · ' : ''}${duration(slot)} min</small>`;
        return locked ? `<div class="session-card fixed-session" style="--activity-colour:${esc(colour)}">${info}</div>`
          : `<button class="session-card" style="--activity-colour:${esc(colour)}" data-action="review-edit"
            data-id="${esc(row.id)}" aria-label="Editar ${esc(title)} · ${slotLabel(slot)}">${info}</button>`;
      }, `Horario de ${id}`, config.activity_palette)} </section>`}
    <section class="panel status-panel"><h2>Calidad del horario</h2>${metricCards(current.metrics)}
      <details data-panel="review-score"><summary>Puntuación por prioridad</summary><p>${current.score.join(' · ')}</p></details>
      ${selection.mode === 'group' ? `<details data-panel="review-minutes"><summary>Minutos por asignatura</summary>
        <div class="table-scroll"><table class="data-table"><thead><tr><th>Asignatura</th><th>Oficiales</th><th>Programados</th><th>Diferencia</th></tr></thead>
        <tbody>${current.curriculum_minutes.filter(row => row.group === id).map(row => `<tr><th scope="row">${esc(subjectLabel(row.subject))}</th>
          <td>${row.weekly_minutes_required}</td><td>${row.scheduled_minutes}</td><td>${row.difference_minutes}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
    </section>${pdfControls(config, state, staff, review, selection, pdf)}`;
}
