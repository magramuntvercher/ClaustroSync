import { buildPayload, subjectLabel } from './state.mjs';
import { esc, heading, issuesList, option } from './views.mjs';

const key = row => JSON.stringify([row.group, row.subject]);

export function proposalPayload(config, state) {
  const payload = buildPayload(config, state);
  const manual = new Set(state.plans[state.period].assignments.filter(row => row.source === 'manual').map(key));
  return { ...payload, assigned_teachers: payload.assigned_teachers.filter(row => manual.has(key(row))) };
}

export function makeProposal(payload, response) {
  const { allocation, candidates } = response;
  const manual = new Map(payload.assigned_teachers.map(row => [key(row), row.teachers[0]]));
  const automated = new Map(allocation.assignments.map(row => [key(row), row.teacher]));
  const equivalent = new Set(allocation.equivalent.map(key));
  const byRelation = new Map();
  for (const [teacher, relations] of Object.entries(candidates)) {
    for (const relation of relations) {
      const relationKey = key(relation);
      if (!byRelation.has(relationKey)) byRelation.set(relationKey, []);
      byRelation.get(relationKey).push(teacher);
    }
  }
  const rows = payload.curriculum.filter(row => row.sessions_required > 0).map(({ group, subject }) => {
    const id = key({ group, subject });
    const locked = manual.has(id);
    const teacher = manual.get(id) || automated.get(id) || '';
    return {
      group, subject, teacher, locked, candidates: byRelation.get(id) || [],
      source: locked ? 'manual' : 'automatic',
      confidence: !teacher ? 'missing' : equivalent.has(id) ? 'equivalent' : 'clear',
    };
  });
  return { rows, diagnostics: allocation.diagnostics, optimal: allocation.optimal, timedOut: allocation.timed_out, pendingIssues: allocation.uncovered || [], pendingOnly: false };
}

export function changeProposal(proposal, group, subject, teacher) {
  const row = proposal.rows.find(item => item.group === group && item.subject === subject);
  if (!row || row.locked || (teacher && !row.candidates.includes(teacher))) return false;
  row.teacher = teacher;
  row.source = teacher ? 'manual' : 'automatic';
  row.confidence = teacher ? 'clear' : 'missing';
  return true;
}

export function acceptProposal(plan, proposal) {
  if (!proposal || proposal.diagnostics.length) return false;
  plan.assignments = proposal.rows.filter(row => row.teacher)
    .map(({ group, subject, teacher, source }) => ({ group, subject, teacher, source }));
  return true;
}

export function pendingText(count) {
  return count === 1 ? 'Queda 1 relación sin profesor.' : `Quedan ${count} relaciones sin profesor.`;
}

export function proposalView(proposal, busy, staff, reviewing = false) {
  const title = reviewing ? 'Revisión / ajustes manuales' : 'Propuesta automática de reparto docente';
  const summary = reviewing
    ? 'Revisa el docente propuesto. Si lo cambias, la asignación se guardará como manual 🔒.'
    : 'Genera el reparto por grupo y asignatura. El horario se creará en un paso posterior.';
  const pending = proposal?.rows.filter(row => !row.teacher) || [];
  const rows = proposal?.rows.filter(row => proposal.pendingOnly ? !row.teacher : row.teacher) || [];
  return `${heading(title, summary)}
    <section class="panel allocation-panel">
      ${!reviewing ? `<button class="primary" data-action="generate-proposal" ${busy ? 'disabled' : ''}>Generar propuesta de reparto</button>` : ''}
      ${busy ? '<p role="status">Buscando un reparto compatible…</p>' : ''}
      ${proposal ? `<div class="allocation-actions">
        ${proposal.diagnostics.length ? issuesList(proposal.diagnostics, staff) : `
          <strong role="status">${pending.length ? pendingText(pending.length) : 'Todas las relaciones tienen docente propuesto.'}</strong>
          ${proposal.timedOut ? '<p>Se agotó el tiempo de búsqueda. Puedes aceptar las asignaciones compatibles que se encontraron.</p>' : !proposal.optimal ? '<p>Puede haber otras combinaciones compatibles.</p>' : ''}
          <button class="secondary" data-action="proposal-pending" ${!pending.length && !proposal.pendingOnly ? 'hidden' : ''}>
          ${proposal.pendingOnly ? 'Ver relaciones con propuesta' : 'Ver relaciones pendientes'}</button>
          ${reviewing ? '<button class="primary" data-action="accept-proposal">Aceptar propuesta</button>'
            : '<button class="secondary" data-action="review-proposal">Revisar propuesta</button>'}`}
        ${reviewing ? '<button class="text-button" data-action="discard-proposal">Descartar borrador</button>' : ''}</div>` : ''}
    </section>
    ${proposal?.pendingOnly && proposal.pendingIssues.length ? issuesList(proposal.pendingIssues, staff) : ''}
    ${proposal && !proposal.diagnostics.length && rows.length ? `<section class="panel"><div class="table-scroll" tabindex="0"
      aria-label="Propuesta de reparto"><table class="data-table"><thead><tr><th>Grupo</th><th>Asignatura</th>
      <th>Profesor propuesto</th><th>Origen</th><th>Confianza</th></tr></thead><tbody>${rows.map(row => {
        const label = row.confidence === 'clear' ? 'Asignación clara'
          : row.confidence === 'equivalent' ? 'Opciones equivalentes'
          : 'Sin profesor compatible en la propuesta';
        return `<tr><th scope="row">${esc(row.group)}</th><td>${esc(subjectLabel(row.subject))}</td>
        <td>${reviewing && !row.locked ? `<select aria-label="${esc(`${row.group} · ${subjectLabel(row.subject)}`)}"
          data-field="proposal-teacher" data-id="${esc(row.group)}" data-subject="${esc(row.subject)}">
          ${option('', 'Sin asignar', row.teacher)}
          ${row.candidates.map(id => option(id, staff[id] || id, row.teacher)).join('')}</select>`
          : esc(staff[row.teacher] || '—')}</td><td>${row.teacher ? (row.source === 'manual' ? '🔒 Manual' : 'Automático') : '—'}</td>
        <td><span class="confidence ${row.confidence}">${label}</span></td></tr>`;
      }).join('')}</tbody></table></div></section>` : ''}`;
}
