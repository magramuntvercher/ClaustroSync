import { slotKey } from './state.mjs';

export function availablePdfTargets(assignments, slots, teachers = {}) {
  const validSlots = new Set(slots.map(slotKey));
  const placed = assignments.filter(row => row.slot && validSlots.has(slotKey(row.slot)));
  return {
    groups: [...new Set(placed.map(row => row.group).filter(Boolean))].sort(),
    teachers: [...new Set(placed.map(row => row.teacher).filter(Boolean))].sort(),
    substitutes: placed.length > 0 && (Object.keys(teachers).length > 0 || placed.some(row => row.teacher)),
  };
}

export function pdfTargets(available, view, pdf) {
  const all = [
    ...available.groups.map(id => ({ kind: 'group', id })),
    ...available.teachers.map(id => ({ kind: 'teacher', id })),
  ];
  if (pdf.mode === 'groups') return all.filter(row => row.kind === 'group');
  if (pdf.mode === 'teachers') return all.filter(row => row.kind === 'teacher');
  if (pdf.mode === 'selection') return all.filter(row => pdf.selected.includes(`${row.kind}|${row.id}`));
  if (pdf.mode === 'substitutes' || view.mode === 'substitutes') return available.substitutes ? [{ kind: 'substitutes' }] : [];
  return all.filter(row => row.kind === view.mode && row.id === view[view.mode]);
}

export function pdfNotice(available, targets, groups) {
  if (!targets.length) return 'No hay horarios disponibles para esta selección.';
  const count = targets.length;
  const missing = groups - available.groups.length;
  const exported = targets[0].kind === 'substitutes' ? 'Se exportará la tabla de sustituciones.'
    : count === 1 ? 'Se exportará 1 horario disponible.' : `Se exportarán ${count} horarios disponibles.`;
  return exported + (missing === 1 ? ' Hay 1 grupo sin horario generado.'
    : missing > 0 ? ` Hay ${missing} grupos sin horario generado.` : '');
}
