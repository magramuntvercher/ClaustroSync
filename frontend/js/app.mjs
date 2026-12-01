import { partialTimetablePlan } from './partial-timetable.mjs';
import { availablePdfTargets, pdfTargets } from './pdf-targets.mjs';
import { decodeSchoolLogo, readSchoolLogo } from './school-logo.mjs';
import { timetableReview } from './timetable-view.mjs';
import {
  applyReview, createReview, fetchPdf, loadReview, loadExportableReview, restoreReview, storeReview, undoReview,
} from './timetable-state.mjs';
import { loadConfiguration, request } from './api.mjs';
import {
  buildPayload, createState, editSessions, getRows, coverageRows, mergeAutomaticAssignments, parseSlot,
  PERIODS, setManualAssignment, slotKey, teacherDisplayName,
} from './state.mjs';
import { acceptProposal, changeProposal, makeProposal, proposalPayload, proposalView } from './teacher-proposal.mjs';
import { assignmentsView, coverageView } from './allocation-views.mjs';
import {
  exportConfiguration, importConfiguration, readConfiguration, resetConfiguration, saveConfiguration,
} from './configuration-files.mjs';
import {
  STEPS, esc, curriculumView, generateView, periodView, restrictionsView,
  teacherView, validationView,
} from './views.mjs';

const storageKey = 'claustrosync-editor-v1';
const storage = (() => {
  try { return window.localStorage; }
  catch { return null; }
})();
const screen = document.querySelector('#screen');
const steps = document.querySelector('#steps');
const topbar = document.querySelector('#topbar');
const actions = document.querySelector('#actions');
const validateStep = STEPS.indexOf('Validar');
const generateStep = STEPS.indexOf('Generar horarios');
const reviewStep = STEPS.indexOf('Revisar');
const allocationStep = STEPS.indexOf('Revisión / ajustes manuales');
const proposalStep = STEPS.indexOf('Propuesta automática de reparto docente');
const coverageStep = STEPS.indexOf('Cobertura');
let config;
let state;
let step = 0;
let busy = false;
let validation = null;
let result = null;
let review = null;
let exportSource = null;
let logoRequest = 0;
let reviewIssues = [];
const reviewSelection = { mode: 'group', group: '1.ºA', teacher: '', day: '', slot: '' };
let editor = {};
const pdf = { mode: 'current', selected: [] };
let alert = '';
let candidates = null;
let proposal = null;
let completion = null;
const selection = { teacher: '', subject: '' };
const filters = { grade: '', teacher: '', subject: '' };
const openPanels = new Set();

function invalidate() {
  validation = result = null;
  review = null;
  reviewIssues = [];
  editor = {};
  restoreSavedReview();
  candidates = proposal = completion = null;
  saveConfiguration(storage, storageKey, state);
}

function accessible(index) {
  if (busy) return false;
  if (index === validateStep) return !proposal && !coverageRows(config, state).some(row => !row.teacher);
  if (index === generateStep) return !proposal && Boolean(validation?.valid);
  if (index === reviewStep) return Boolean(result || exportSource);
  return index >= 0 && index < STEPS.length;
}

function render() {
  if (!state) return;
  const active = document.activeElement;
  const descriptor = active?.dataset.field ? [active.dataset.field, active.dataset.id, active.dataset.subject, active.value] : null;
  const plan = state.plans[state.period];
  const namedTeachers = state.teachers.map(teacher => ({ id: teacher.id, name: teacherDisplayName(state.teachers, teacher) }));
  const staff = Object.fromEntries([...namedTeachers, ...plan.roles, ...plan.blocks.map((block, index) => ({
    id: block.id, name: `Bloqueo ${index + 1}`,
  }))].map(item => [item.id, item.name]));
  steps.innerHTML = `<p class="nav-label">PLANIFICACIÓN</p><ol>${STEPS.map((title, index) =>
    `<li><button class="nav-step" data-action="step" data-step="${index}" ${step === index ? 'aria-current="step"' : ''}
      ${!accessible(index) ? 'disabled' : ''}><span class="step-number">${index + 1}</span><span>${title}</span></button></li>`).join('')}</ol>`;
  topbar.innerHTML = `<div class="breadcrumbs"><span>Horarios</span><span aria-hidden="true">/</span><strong>${STEPS[step]}</strong></div>
    <div class="file-actions"><button class="text-button" data-action="export-config" ${busy ? 'disabled' : ''}>Exportar configuración</button>
    <label class="text-button file-input">Importar configuración<input type="file" accept=".json,application/json"
      data-field="import-config" ${busy ? 'disabled' : ''}></label>
    <button class="text-button reset-button" data-action="reset-config" ${busy ? 'disabled' : ''}>Restablecer configuración inicial</button>
    <span class="period-pill"><i></i>${PERIODS[state.period]}</span></div>`;
  const content = [
    () => periodView(config, state), () => curriculumView(config, state), () => restrictionsView(config, state),
    () => teacherView(config, state),
    () => proposalView(proposal, busy, staff),
    () => proposal ? proposalView(proposal, busy, staff, true) : assignmentsView(config, state, selection, candidates, busy),
    () => coverageView(config, state, filters, staff, Boolean(proposal), completion, busy),
    () => validationView(validation, busy, staff),
    () => generateView(busy), () => timetableReview(config, state, result, review, reviewSelection, editor, staff, reviewIssues, { ...pdf, year: state.school_year }, exportSource),
  ][step]();
  screen.innerHTML = (alert ? `<p class="alert" role="alert">${esc(alert)}</p>` : '') + content;
  for (const panel of screen.querySelectorAll('details[data-panel]')) {
    panel.open = openPanels.has(panel.dataset.panel);
    panel.addEventListener('toggle', () => {
      if (!panel.isConnected) return;
      if (panel.open) openPanels.add(panel.dataset.panel);
      else openPanels.delete(panel.dataset.panel);
    });
  }
  if (descriptor) {
    const [field, id, subject, value] = descriptor;
    const matches = [...screen.querySelectorAll('[data-field]')].filter(
      el => el.dataset.field === field && el.dataset.id === id && el.dataset.subject === subject,
    );
    (matches.find(el => el.value === value) || matches[0])?.focus({ preventScroll: true });
  }
  const next = step <= validateStep;
  actions.innerHTML = `<div><span class="step-status">Paso ${step + 1} de ${STEPS.length}</span>
    ${step > 0 ? `<button class="text-button" data-action="step" data-step="${step - 1}" ${busy ? 'disabled' : ''}>← Atrás</button>` : ''}</div>
    ${next ? `<button class="primary" data-action="step" data-step="${step + 1}" ${accessible(step + 1) ? '' : 'disabled'}>
      <span>Continuar</span><span aria-hidden="true">→</span></button>` : ''}`;
}

function navigate(index) {
  if (!accessible(index)) return;
  step = index;
  alert = '';
  if (step === allocationStep && !proposal) {
    if (!state.teachers.some(t => t.id === selection.teacher)) selection.teacher = state.teachers[0]?.id || '';
    selection.subject ||= config.subjects[0];
    if (!candidates && selection.teacher) void loadCandidates();
  }
  render();
  document.querySelector('#contenido').focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

async function submit(generating, partial = false) {
  if (partial ? busy || proposal : !accessible(generating ? generateStep : validateStep)) return;
  const fullPlan = { ...buildPayload(config, state), require_teacher_coverage: true };
  const payload = partial ? partialTimetablePlan(fullPlan) : fullPlan;
  if (!payload) return;
  alert = '';
  busy = true;
  render();
  try {
    if (generating) {
      const generated = await request('/solve', { ...payload, time_limit_seconds: 30 });
      result = partial ? { ...generated, partial_scope: payload.partial_scope } : generated;
      editor = {};
      reviewIssues = [];
      review = null;
      step = reviewStep;
      if (result.assignments?.some(row => row.slot)) {
        exportSource = { plan: payload, current: { assignments: result.assignments } };
        prepareExportSelectors();
      }
      if (['OPTIMAL', 'FEASIBLE'].includes(result.status)) {
        const manual = manualRelations(payload);
        const current = await request('/review', {
          plan: payload, manual_relations: manual, assignments: result.assignments,
        });
        reviewIssues = current.issues;
        if (!current.issues.length) {
          review = createReview(payload, manual, result, current);
          prepareReviewSelectors();
          keepReview();
        }
      }
      window.scrollTo(0, 0);
    } else {
      validation = await request('/validate', payload);
    }
  } catch (error) {
    alert = error.message === 'Failed to fetch' ? 'No se pudo conectar. Vuelve a intentarlo.' : error.message;
  } finally {
    busy = false;
    render();
    if (generating && result) document.querySelector('#contenido').focus({ preventScroll: true });
  }
}

async function loadCandidates() {
  busy = true;
  render();
  try {
    candidates = await request('/teacher-options', buildPayload(config, state));
  } catch (error) {
    alert = error instanceof TypeError ? 'No se pudo conectar. Vuelve a intentarlo.' : error.message;
  } finally {
    busy = false;
    render();
  }
}

async function completeAllocation() {
  busy = true;
  alert = '';
  completion = null;
  render();
  try {
    const payload = { ...buildPayload(config, state), prefer_group_tutors: true };
    const outcome = await request('/assign-teachers', payload);
    mergeAutomaticAssignments(state.plans[state.period], outcome.assignments);
    invalidate();
    completion = outcome;
  } catch (error) {
    alert = error instanceof TypeError ? 'No se pudo conectar. Vuelve a intentarlo.' : error.message;
  } finally {
    busy = false;
    render();
  }
}

async function generateProposal() {
  busy = true;
  alert = '';
  render();
  try {
    const payload = proposalPayload(config, state);
    const outcome = await request('/teacher-proposal', payload);
    const updated = makeProposal(payload, outcome);
    const covered = draft => draft.rows.filter(row => row.teacher).length;
    if (outcome.allocation.timed_out && proposal &&
        (updated.diagnostics.length || covered(proposal) > covered(updated))) {
      proposal.timedOut = true;
      alert = 'La nueva búsqueda agotó el tiempo. Se conserva el borrador anterior.';
    } else {
      proposal = updated;
    }
  } catch (error) {
    alert = error instanceof TypeError ? 'No se pudo conectar. Vuelve a intentarlo.' : error.message;
  } finally {
    busy = false;
    render();
  }
}

function downloadConfiguration() {
  const url = URL.createObjectURL(new Blob([exportConfiguration(state)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'claustrosync-configuracion.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function openConfiguration(file) {
  if (!file) return;
  try {
    const imported = importConfiguration(config, await file.text());
    if (imported.school_logo) await decodeSchoolLogo(imported.school_logo);
    if (!window.confirm('¿Cargar el archivo y sustituir la configuración guardada en este navegador?')) return;
    state = imported;
    logoRequest += 1;
    selection.teacher = '';
    Object.keys(filters).forEach(key => { filters[key] = ''; });
    openPanels.clear();
    invalidate();
    navigate(0);
  } catch {
    alert = 'El archivo no contiene una configuración JSON compatible de ClaustroSync.';
    render();
  }
}

function resetToDefaults() {
  if (!window.confirm('¿Restablecer la configuración inicial? Se borrarán el borrador y los horarios guardados de ambos periodos en este navegador.')) return;
  try {
    state = resetConfiguration(storage, storageKey, config);
    exportSource = null;
    logoRequest += 1;
    selection.teacher = '';
    Object.keys(filters).forEach(key => { filters[key] = ''; });
    Object.assign(reviewSelection, { mode: 'group', group: '1.ºA', teacher: '', day: '', slot: '' });
    pdf.mode = 'current';
    pdf.selected = [];
    openPanels.clear();
    invalidate();
    navigate(0);
  } catch {
    alert = 'No se pudo borrar la configuración guardada en este navegador.';
    render();
  }
}

function manualRelations(plan) {
  return state.plans[state.period].assignments.filter(row => row.source === 'manual' &&
    (!plan || plan.assigned_teachers.some(item => item.group === row.group && item.subject === row.subject)))
    .map(({ group, subject }) => ({ group, subject }));
}

function prepareReviewSelectors() {
  if (!review.plan.teachers[reviewSelection.teacher]) {
    reviewSelection.teacher = Object.keys(review.plan.teachers)[0] || '';
  }
  if (!Object.hasOwn(config.groups, reviewSelection.group)) reviewSelection.group = Object.keys(config.groups)[0];
  pdf.selected = [];
}

function prepareExportSelectors() {
  if (!exportSource) return;
  const availability = availablePdfTargets(exportSource.current.assignments,
    config.periods[state.period].slots, exportSource.plan.teachers);
  if (!availability.groups.includes(reviewSelection.group)) reviewSelection.group = availability.groups[0] || '1.ºA';
  if (!availability.teachers.includes(reviewSelection.teacher)) reviewSelection.teacher = availability.teachers[0] || '';
  if (reviewSelection.mode === 'group' && !availability.groups.length && availability.teachers.length) {
    reviewSelection.mode = 'teacher';
  } else if (reviewSelection.mode === 'teacher' && !availability.teachers.length && availability.groups.length) {
    reviewSelection.mode = 'group';
  }
}

function restoreSavedReview() {
  if (exportSource?.plan.period !== state.period) exportSource = loadExportableReview(storage, state.period);
  prepareExportSelectors();
  const plan = { ...buildPayload(config, state), require_teacher_coverage: true };
  const scoped = exportSource?.plan.partial_scope ? partialTimetablePlan(plan) : plan;
  const restored = scoped && loadReview(storage, scoped, manualRelations(scoped));
  if (restored) {
    review = restored;
    result = restored.original;
    prepareReviewSelectors();
  }
}

function keepReview() {
  exportSource = review;
  if (!storeReview(storage, state.period, review)) {
    alert = 'El navegador no pudo guardar este horario. Puedes seguir trabajando en esta pestaña.';
  }
}

function reviewPayload(extra = {}) {
  return {
    plan: review.plan, manual_relations: review.manualRelations,
    assignments: review.current.assignments, ...extra,
  };
}

async function editReview(action, slot) {
  busy = true;
  alert = '';
  reviewIssues = [];
  try {
    const data = await request('/review', reviewPayload({
      action, session_id: editor.id, target: slot ? parseSlot(slot) : null, other_id: editor.other || null,
    }));
    reviewIssues = data.issues;
    if (!data.issues.length) {
      if (action === 'suggest') editor.suggestions = data.suggestions;
      else {
        review = applyReview(review, data);
        editor = {};
        keepReview();
      }
    }
  } catch {
    alert = 'No se pudo comprobar la edición. Vuelve a intentarlo.';
  } finally {
    busy = false;
    render();
    if (reviewIssues.length) document.querySelector('#screen .issues')?.scrollIntoView({ block: 'nearest' });
  }
}

async function downloadPdf() {
  const source = review || exportSource;
  if (!source) return;
  const availability = availablePdfTargets(source.current.assignments, config.periods[state.period].slots, source.plan.teachers);
  const targets = pdfTargets(availability, reviewSelection, pdf);
  if (!targets.length) return;
  if (!state.school_year.trim()) {
    alert = 'Indica el curso escolar antes de descargar el PDF.';
    return render();
  }
  busy = true;
  try {
    const blob = await fetchPdf({
      schedule: { plan: { period: source.plan.period, teachers: source.plan.teachers },
        assignments: source.current.assignments },
      school_year: state.school_year.trim(), targets,
      logo_data_url: state.school_logo === undefined ? undefined : state.school_logo?.dataUrl ?? null,
      teacher_names: Object.fromEntries(state.teachers.map(teacher => [teacher.id, teacherDisplayName(state.teachers, teacher)])),
      role_names: Object.fromEntries(state.plans[state.period].roles.map(role => [role.id, role.name])),
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'claustrosync-horarios.pdf';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    alert = error instanceof TypeError ? 'No se pudo conectar para descargar el PDF.' : error.message;
  } finally {
    busy = false;
    render();
  }
}

function handleReviewAction(action, data) {
  switch (action) {
    case 'review-edit':
      editor = { id: data.id };
      reviewIssues = [];
      render();
      document.querySelector('[aria-label="Editar sesión"]')?.scrollIntoView({ block: 'nearest' });
      return true;
    case 'review-close': editor = {}; reviewIssues = []; render(); return true;
    case 'review-move': void editReview('move', editor.target); return true;
    case 'review-swap': void editReview('swap'); return true;
    case 'review-pending': void editReview('pending'); return true;
    case 'review-suggest': void editReview('suggest'); return true;
    case 'apply-suggestion': void editReview('move', data.slot); return true;
    case 'review-undo':
    case 'review-restore':
      if (action === 'review-restore' && !window.confirm('¿Descartar las ediciones y recuperar el horario generado?')) return true;
      review = action === 'review-undo' ? undoReview(review) : restoreReview(review);
      editor = {};
      reviewIssues = [];
      keepReview();
      render();
      return true;
    default: return false;
  }
}

document.addEventListener('click', event => {
  const button = event.target.closest('[data-action]');
  if (!button || !state || busy) return;
  const { action, id, step: target } = button.dataset;
  if (action === 'export-pdf') return void downloadPdf();
  if (action === 'remove-logo') {
    logoRequest += 1;
    state.school_logo = null;
    saveLogo();
    return;
  }
  if (review && handleReviewAction(action, button.dataset)) return;
  if (action === 'step') return navigate(Number(target));
  if (action === 'generate-partial') return void submit(true, true);
  if (action === 'validate' || action === 'generate') return void submit(action === 'generate');
  if (action === 'auto-assign' && !proposal) return void completeAllocation();
  if (action === 'open-proposal') return navigate(proposalStep);
  if (action === 'generate-proposal') return void generateProposal();
  if (action === 'review-proposal') return navigate(allocationStep);
  if (action === 'proposal-pending' && proposal) {
    proposal.pendingOnly = !proposal.pendingOnly;
    return render();
  }
  if (action === 'show-uncovered') {
    filters.grade = filters.subject = '';
    filters.teacher = 'uncovered';
    return render();
  }
  if (action === 'discard-proposal') {
    proposal = null;
    return navigate(allocationStep);
  }
  if (action === 'accept-proposal' && acceptProposal(state.plans[state.period], proposal)) {
    invalidate();
    filters.grade = filters.teacher = filters.subject = '';
    return navigate(coverageStep);
  }
  if (action === 'school-year-auto') {
    state.school_year = config.school_year;
    state.school_year_auto = true;
    saveConfiguration(storage, storageKey, state);
    return render();
  }
  if (action === 'export-config') return downloadConfiguration();
  if (action === 'reset-config') return resetToDefaults();
  if (action === 'edit-teacher-locks') {
    selection.teacher = id;
    return navigate(allocationStep);
  }

  const plan = state.plans[state.period];
  const newId = () => globalThis.crypto?.randomUUID?.() || `item-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  switch (action) {
    case 'add-teacher': {
      const id = newId();
      state.teachers.push({
        id, name: `Docente ${state.teachers.length + 1}`, enabled: true, tutor: '',
        courses: [], subjects: [], specialties: [], specialist_material: false, tiene_dictamen: false,
      });
      openPanels.add(id);
      break;
    }
    case 'clear-specialties': {
      const teacher = state.teachers.find(item => item.id === id);
      teacher.specialties = [];
      teacher.specialist_material = false;
      break;
    }
    case 'lock-all':
      for (const row of candidates?.[selection.teacher] || []) {
        if (row.subject === selection.subject) setManualAssignment(plan, row.group, row.subject, selection.teacher, true);
      }
      break;
    case 'unlock-subject':
      plan.assignments = plan.assignments.filter(row => row.source !== 'manual'
        || row.subject !== selection.subject || row.teacher !== selection.teacher);
      break;
    case 'clear-relation':
      plan.assignments = plan.assignments.filter(row =>
        row.group !== button.dataset.group || row.subject !== button.dataset.subject);
      break;
    case 'remove-teacher': state.teachers = state.teachers.filter(t => t.id !== id); break;
    case 'add-role':
      plan.roles.push({ id: newId(), name: 'Coordinación', teacher: id || '', total_sessions: 1, fixed_slots: [] });
      if (id) {
        invalidate();
        return navigate(STEPS.indexOf('Cargos y restricciones'));
      }
      break;
    case 'remove-role': plan.roles = plan.roles.filter(role => role.id !== id); break;
    case 'add-block': plan.blocks.push({ id: newId(), teacher: '', slot: null }); break;
    case 'remove-block': plan.blocks = plan.blocks.filter(block => block.id !== id); break;
    default: return;
  }
  const options = candidates;
  invalidate();
  if (step === allocationStep) candidates = options;
  render();
});

function toggleValue(array, value, checked) {
  return checked ? [...new Set([...array, value])] : array.filter(item => item !== value);
}

function saveLogo() {
  alert = saveConfiguration(storage, storageKey, state) ? '' : 'El navegador no pudo guardar el logo.';
  render();
}

async function selectLogo(file) {
  if (!file) return;
  const requestId = ++logoRequest;
  try {
    const logo = await readSchoolLogo(file);
    if (requestId !== logoRequest) return;
    state.school_logo = logo;
    saveLogo();
  } catch (error) {
    if (requestId !== logoRequest) return;
    alert = error.message;
    render();
  }
}

document.addEventListener('change', event => {
  const input = event.target;
  if (!state || busy) return;
  if (input.name === 'period') {
    state.period = input.value;
    invalidate();
    return render();
  }
  const { field, id, subject } = input.dataset;
  if (field === 'school-logo') {
    void selectLogo(input.files[0]);
    input.value = '';
    return;
  }
  if (field === 'import-config') {
    void openConfiguration(input.files[0]);
    input.value = '';
    return;
  }
  if (!field) return;
  const { value, checked } = input;
  const plan = state.plans[state.period];
  const teacher = state.teachers.find(t => t.id === id);
  const role = plan.roles.find(r => r.id === id);
  const block = plan.blocks.find(b => b.id === id);
  alert = '';
  switch (field) {
    case 'proposal-teacher':
      if (proposal) changeProposal(proposal, id, subject, value);
      return render();
    case 'allocation-teacher': selection.teacher = value; return render();
    case 'allocation-subject': selection.subject = value; return render();
    case 'filter-grade': filters.grade = value; return render();
    case 'filter-teacher': filters.teacher = value; return render();
    case 'filter-subject': filters.subject = value; return render();
    case 'lock-group': {
      setManualAssignment(plan, id, selection.subject, selection.teacher, checked);
      const options = candidates;
      invalidate();
      candidates = options;
      return render();
    }
    case 'grade': state.grade = Number(value); return render();
    case 'review-group': reviewSelection.group = value; return render();
    case 'review-teacher': reviewSelection.teacher = value; return render();
    case 'review-mode': reviewSelection.mode = value; editor = {}; return render();
    case 'sub-day': reviewSelection.day = value; return render();
    case 'sub-slot': reviewSelection.slot = value; return render();
    case 'move-target': editor.target = value; return render();
    case 'swap-target': editor.other = value; return render();
    case 'school-year':
    case 'pdf-year':
      if (value.trim()) {
        state.school_year = value.trim();
        state.school_year_auto = false;
        saveConfiguration(storage, storageKey, state);
      }
      input.value = state.school_year;
      return;
    case 'pdf-current-target': {
      const divider = value.indexOf('|');
      const kind = value.slice(0, divider);
      reviewSelection.mode = kind;
      reviewSelection[kind] = value.slice(divider + 1);
      return render();
    }
    case 'pdf-mode': pdf.mode = value; return render();
    case 'pdf-target': pdf.selected = toggleValue(pdf.selected, value, checked); return render();
    case 'sessions':
      if (!editSessions(state, state.grade, subject, value)) {
        alert = 'Introduce un número entero de sesiones igual o superior a cero.';
        return render();
      }
      break;
    case 'name': teacher.name = value.trim() || teacher.name; break;
    case 'tutor': teacher.tutor = value; break;
    case 'enabled':
    case 'tiene_dictamen':
    case 'specialist_material': teacher[field] = checked; break;
    case 'courses':
    case 'subjects':
    case 'specialties':
      teacher[field] = toggleValue(teacher[field], field === 'courses' ? Number(value) : value, checked);
      break;
    case 'role-name': role.name = value.trim() || role.name; break;
    case 'role-teacher': role.teacher = value; break;
    case 'role-total':
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value))) {
        alert = 'Introduce un número entero de sesiones igual o superior a cero.';
        return render();
      }
      role.total_sessions = Number(value);
      break;
    case 'role-slot':
      role.fixed_slots = toggleValue(role.fixed_slots.map(slotKey), value, checked).map(parseSlot);
      break;
    case 'block-teacher': block.teacher = value; break;
    case 'block-slot': block.slot = value ? parseSlot(value) : null; break;
    default: return;
  }
  invalidate();
  // Text inputs commit on blur. Keep neighboring controls in the DOM so the
  // click that caused the blur can still navigate or submit.
  if (['name', 'sessions', 'role-name', 'role-total'].includes(field)) {
    screen.querySelector('.alert')?.remove();
    if (field === 'name') {
      for (const panel of screen.querySelectorAll('.teacher')) {
        const item = state.teachers.find(t => t.id === panel.dataset.panel);
        panel.querySelector('summary strong').textContent = teacherDisplayName(state.teachers, item);
      }
      input.value = teacher.name;
    }
    if (field === 'role-name') input.value = role.name;
    if (field === 'sessions') {
      const count = getRows(config, state, state.grade).reduce((sum, row) => sum + row.sessions_required, 0);
      const limit = config.periods[state.period].slots.length;
      const total = screen.querySelector('[data-total]');
      total.textContent = `${count} de ${limit} franjas`;
      total.classList.toggle('error-text', count > limit);
    }
    for (const button of steps.querySelectorAll('[data-step]')) {
      button.disabled = !accessible(Number(button.dataset.step));
    }
    return;
  }
  render();
});

try {
  config = await loadConfiguration();
  state = createState(config, readConfiguration(storage, storageKey));
  restoreSavedReview();
  render();
} catch (error) {
  screen.innerHTML = '<p role="alert" class="alert">No se pudo cargar la configuración del centro. Recarga la página para volver a intentarlo.</p>';
}
