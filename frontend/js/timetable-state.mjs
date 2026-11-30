import { slotKey } from './state.mjs';

const prefix = 'claustrosync-review-v1:';

export function clearReviews(storage, periods) {
  for (const period of periods) storage.removeItem(prefix + period);
}

export function createReview(plan, manualRelations, original, current) {
  return { plan, manualRelations, original, generated: current, current, undo: [] };
}

export function storeReview(storage, period, review) {
  try {
    storage.setItem(prefix + period, JSON.stringify(review));
    return true;
  } catch { return false; }
}

export function loadExportableReview(storage, period) {
  try {
    const saved = JSON.parse(storage.getItem(prefix + period));
    return saved?.plan?.period === period && Array.isArray(saved.current?.assignments) ? saved : null;
  } catch { return null; }
}

export function loadReview(storage, plan, manualRelations = []) {
  try {
    const saved = loadExportableReview(storage, plan.period);
    return saved && JSON.stringify(saved.plan) === JSON.stringify(plan)
      && JSON.stringify(saved.manualRelations) === JSON.stringify(manualRelations) ? saved : null;
  } catch { return null; }
}

export function applyReview(review, current) {
  return { ...review, current, undo: [...review.undo.slice(-4), review.current] };
}

export function undoReview(review) {
  if (!review.undo.length) return review;
  return { ...review, current: review.undo.at(-1), undo: review.undo.slice(0, -1) };
}

export function restoreReview(review) {
  return { ...review, current: review.generated, undo: [] };
}

export function scheduleFor(assignments, mode, id) {
  return new Map(assignments.filter(row => row.slot && row[mode] === id).map(row => [slotKey(row.slot), row]));
}

export async function fetchPdf(payload, fetcher = fetch) {
  const response = await fetcher('/export-pdf', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error('No se pudo preparar el PDF. Comprueba la selección y el horario.');
  return response.blob();
}
