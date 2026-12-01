import assert from 'node:assert/strict';
import test from 'node:test';

import { loadConfiguration, request } from '../frontend/js/api.mjs';
import { buildPayload, createState, editSessions, getRows } from '../frontend/js/state.mjs';
import { readableIssue, solveSummary, validationSummary } from '../frontend/js/results.mjs';

const makeConfig = () => ({
  groups: { '1.ºA': 1, '1.ºB': 1, '1.ºC': 1 },
  periods: {
    octmay: { curriculum: { 1: [{ subject: 'Lengua', sessions_required: 5, weekly_minutes_required: 225 }] } },
    sepjun: { curriculum: { 1: [{ subject: 'Lengua', sessions_required: 4, weekly_minutes_required: 225 }] } },
  },
});

test('loads initial school configuration from the backend', async () => {
  const data = makeConfig();
  const result = await loadConfiguration(async path => {
    assert.equal(path, '/configuration');
    return { ok: true, json: async () => data };
  });
  assert.equal(getRows(result, createState(result), 1)[0].sessions_required, 5);
});

test('session edits preserve official minutes and stay in their selected period', () => {
  const config = makeConfig();
  const state = createState(config);
  assert(editSessions(state, 1, 'Lengua', '3'));
  assert(!editSessions(state, 1, 'Lengua', '-1'));
  assert(!editSessions(state, 1, 'Lengua', '2.5'));
  assert.equal(getRows(config, state, 1)[0].weekly_minutes_required, 225);
  assert.equal(getRows(config, state, 1)[0].sessions_required, 3);
  state.period = 'sepjun';
  assert.equal(getRows(config, state, 1)[0].sessions_required, 4);
});

test('payload includes parallels, disabled teachers, roles, and teacher blocks', () => {
  const config = makeConfig();
  const state = createState(config);
  state.teachers = [{
    id: 'ana', enabled: false, tutor: '1.ºA', courses: [1], subjects: ['Lengua'],
    specialties: [], specialist_material: false, tiene_dictamen: true,
  }];
  editSessions(state, 1, 'Lengua', '2');
  const slot = { day: 1, number: 4 };
  state.plans.octmay.roles.push({ id: 'coord', teacher: 'ana', total_sessions: 1, fixed_slots: [slot] });
  state.plans.octmay.blocks.push({ id: 'bloqueo', teacher: 'ana', slot });
  const payload = buildPayload(config, state);
  assert.equal(payload.teachers.ana.enabled, false);
  assert.equal(payload.teachers.ana.tiene_dictamen, true);
  assert.equal(payload.tutors['1.ºA'], 'ana');
  assert.equal(payload.curriculum.length, 3);
  assert(payload.curriculum.every(row => row.sessions_required === 2 && row.weekly_minutes_required === 225));
  assert.deepEqual(payload.roles.coord.fixed_slots, [slot]);
  assert.deepEqual(payload.sessions[0], { id: 'bloqueo', activity: 'Bloqueo', teacher: 'ana', slot });
});

test('validation messages translate codes and identify the number of problems', () => {
  assert.equal(validationSummary({ valid: true }).title, 'Configuración correcta');
  const issue = { code: 'teacher_overlap', detail: 'docente-1' };
  const translated = readableIssue(issue, { 'docente-1': 'Ana' });
  assert.equal(translated.detail, 'Ana');
  assert.match(translated.title, /coinciden/);
  assert.equal(validationSummary({ valid: false, diagnostics: [issue] }).title, 'Hay que corregir 1 problema');
});

test('generation distinguishes complete, unproven, and impossible schedules', () => {
  assert(solveSummary({ status: 'OPTIMAL' }).usable);
  const feasible = solveSummary({ status: 'FEASIBLE' });
  assert(feasible.usable);
  assert.match(feasible.detail, /pequeñas mejoras/);
  assert(!solveSummary({ status: 'INFEASIBLE' }).usable);
  assert.notEqual(solveSummary({ status: 'UNKNOWN' }).title, solveSummary({ status: 'INFEASIBLE' }).title);
});

test('POST sends JSON and rejects malformed requests with an actionable message', async () => {
  await assert.rejects(request('/validate', { period: 'octmay' }, async (path, options) => {
    assert.equal(path, '/validate');
    assert.equal(options.method, 'POST');
    assert.deepEqual(JSON.parse(options.body), { period: 'octmay' });
    return { ok: false, status: 422 };
  }), /Revisa la configuración/);
});

test('manual locks cannot be replaced and auto-completion fills only empty rows', async () => {
  const { setManualAssignment, mergeAutomaticAssignments, coverageRows } = await import('../frontend/js/state.mjs');
  const config = makeConfig();
  const state = createState(config);
  const plan = state.plans.octmay;
  setManualAssignment(plan, '1.ºA', 'Lengua', 'ana', true);
  setManualAssignment(plan, '1.ºA', 'Lengua', 'bea', true);
  mergeAutomaticAssignments(plan, [
    { group: '1.ºA', subject: 'Lengua', teacher: 'bea' },
    { group: '1.ºB', subject: 'Lengua', teacher: 'bea' },
  ]);
  assert.deepEqual(coverageRows(config, state).map(row => [row.source, row.teacher]), [
    ['manual', 'ana'], ['automatic', 'bea'], ['uncovered', undefined],
  ]);
  assert.deepEqual(buildPayload(config, state).assigned_teachers, [
    { group: '1.ºA', subject: 'Lengua', teachers: ['ana'] },
    { group: '1.ºB', subject: 'Lengua', teachers: ['bea'] },
  ]);
  setManualAssignment(plan, '1.ºA', 'Lengua', 'ana', false);
  assert.equal(coverageRows(config, state)[0].source, 'uncovered');
});

test('configuration JSON preserves periods, staff status and assignment source', async () => {
  const { exportConfiguration, importConfiguration } = await import('../frontend/js/configuration-files.mjs');
  const config = makeConfig();
  config.subjects = ['Lengua'];
  config.specialist_subjects = [];
  for (const period of Object.values(config.periods)) period.slots = [{ day: 1, number: 4 }];
  const state = createState(config);
  state.period = 'sepjun';
  state.teachers.push({
    id: 'ana', name: 'Ana', enabled: false, tutor: '1.ºA', courses: [1], subjects: ['Lengua'],
    specialties: [], specialist_material: false, tiene_dictamen: true,
  });
  editSessions(state, 1, 'Lengua', '2');
  state.plans.sepjun.assignments.push({ group: '1.ºA', subject: 'Lengua', teacher: 'ana', source: 'manual' });
  state.plans.octmay.assignments.push({ group: '1.ºB', subject: 'Lengua', teacher: 'ana', source: 'automatic' });
  assert.deepEqual(importConfiguration(config, exportConfiguration(state)), state);
  assert.throws(() => importConfiguration(config, '{"version":9}'), /compatible/);
  state.plans.sepjun.assignments.push({ ...state.plans.sepjun.assignments[0] });
  assert.throws(() => importConfiguration(config, exportConfiguration(state)), /compatible/);
});

test('local persistence restores assignment and survives unavailable storage', async () => {
  const { readConfiguration, saveConfiguration } = await import('../frontend/js/configuration-files.mjs');
  const config = makeConfig();
  const state = createState(config);
  state.plans.octmay.assignments.push({ group: '1.ºA', subject: 'Lengua', teacher: 'ana', source: 'manual' });
  const entries = new Map();
  const storage = { getItem: entries.get.bind(entries), setItem: entries.set.bind(entries) };
  saveConfiguration(storage, 'draft', state);
  assert.deepEqual(createState(config, readConfiguration(storage, 'draft')), state);
  assert.deepEqual(readConfiguration({ getItem() { throw new Error('unavailable'); } }, 'draft'), {});
});

test('group and teacher views reflect the same edited assignment', async () => {
  const { scheduleFor } = await import('../frontend/js/timetable-state.mjs');
  const row = { id: 'a', group: '1.ºA', teacher: 'ana', slot: { day: 1, number: 1 } };
  const before = [row];
  const after = [{ ...row, slot: { day: 2, number: 3 } }];
  assert.equal(scheduleFor(before, 'group', '1.ºA').get('1:1'), row);
  assert.equal(scheduleFor(after, 'group', '1.ºA').get('2:3'), after[0]);
  assert.equal(scheduleFor(after, 'teacher', 'ana').get('2:3'), after[0]);
  assert.equal(scheduleFor(after, 'teacher', 'ana').has('1:1'), false);
});

test('review draft survives reload and can undo or restore the generated version', async () => {
  const { applyReview, createReview, loadReview, restoreReview, storeReview, undoReview } =
    await import('../frontend/js/timetable-state.mjs');
  const plan = { period: 'octmay', teachers: { ana: {} } };
  const original = { assignments: [{ id: 'a', slot: { day: 1, number: 1 } }] };
  const manual = [{ group: '1.ºA', subject: 'Lengua' }];
  let review = createReview(plan, manual, original, original);
  const moved = { assignments: [{ id: 'a', slot: { day: 2, number: 2 } }] };
  review = applyReview(review, moved);
  const entries = new Map();
  const storage = { getItem: entries.get.bind(entries), setItem: entries.set.bind(entries) };
  assert(storeReview(storage, 'octmay', review));
  const saved = loadReview(storage, plan, manual);
  assert.deepEqual(saved.current, moved);
  assert.deepEqual(undoReview(saved).current, original);
  assert.deepEqual(restoreReview(saved).current, original);
  assert.deepEqual(restoreReview(saved).undo, []);
  assert.equal(loadReview(storage, plan, []), null);
});

test('PDF download uses the backend response as a PDF Blob', async () => {
  const { fetchPdf } = await import('../frontend/js/timetable-state.mjs');
  const payload = { targets: [{ kind: 'group', id: '1.ºA' }] };
  const blob = await fetchPdf(payload, async (path, options) => {
    assert.equal(path, '/export-pdf');
    assert.deepEqual(JSON.parse(options.body), payload);
    return { ok: true, blob: async () => new Blob(['%PDF-'], { type: 'application/pdf' }) };
  });
  assert.equal(blob.type, 'application/pdf');
});

test('school defaults load distinct duplicate names without invented teaching permissions', async () => {
  const { teacherDisplayName } = await import('../frontend/js/state.mjs');
  const config = makeConfig();
  config.school_year = '2026-27';
  config.teachers = [{ id: 'first', name: 'Amparo P.' }, { id: 'second', name: 'Amparo P.' }];
  const state = createState(config);
  assert.equal(state.school_year, '2026-27');
  assert.deepEqual(state.teachers.map(t => teacherDisplayName(state.teachers, t)),
    ['Amparo P. (1)', 'Amparo P. (2)']);
  assert(state.teachers.every(t => !t.tutor && !t.courses.length && !t.subjects.length
    && !t.specialties.length && !t.tiene_dictamen && !t.specialist_material));
  assert.equal(createState(config, { teachers: [] }).teachers.length, 0);
});

test('school year survives JSON export and old JSON inherits the default', async () => {
  const { exportConfiguration, importConfiguration } = await import('../frontend/js/configuration-files.mjs');
  const config = makeConfig();
  config.school_year = '2026-27';
  config.subjects = ['Lengua'];
  config.specialist_subjects = [];
  Object.values(config.periods).forEach(period => { period.slots = []; });
  const state = createState(config, { school_year: '2027-28' });
  const exported = JSON.parse(exportConfiguration(state));
  assert.equal(importConfiguration(config, JSON.stringify(exported)).school_year, '2027-28');
  delete exported.school_year;
  assert.equal(importConfiguration(config, JSON.stringify(exported)).school_year, '2026-27');
});

test('reset removes both saved timetables and restores centre defaults without clearing other storage', async () => {
  const { resetConfiguration } = await import('../frontend/js/configuration-files.mjs');
  const { createReview, storeReview, loadReview } = await import('../frontend/js/timetable-state.mjs');
  const config = makeConfig();
  config.school_year = '2026-27';
  config.teachers = [{ id: 'mario', name: 'Mario A.' }];
  const entries = new Map([['draft', 'edited'], ['unrelated', 'keep']]);
  const storage = {
    getItem: entries.get.bind(entries), setItem: entries.set.bind(entries), removeItem: entries.delete.bind(entries),
  };
  for (const period of Object.keys(config.periods)) {
    const plan = { period };
    storeReview(storage, period, createReview(plan, [], {}, { assignments: [] }));
  }
  const reset = resetConfiguration(storage, 'draft', config);
  assert.equal(entries.get('unrelated'), 'keep');
  assert(!entries.has('draft'));
  assert.equal(loadReview(storage, { period: 'sepjun' }), null);
  assert.equal(loadReview(storage, { period: 'octmay' }), null);
  assert.equal(reset.school_year, '2026-27');
  assert.deepEqual(reset.teachers.map(t => t.name), ['Mario A.']);
  assert(Object.values(reset.plans).every(plan => !plan.assignments.length));
});

test('draft edits only affect the accepted payload after explicit confirmation', async () => {
  const { acceptProposal, changeProposal, makeProposal, proposalPayload } =
    await import('../frontend/js/teacher-proposal.mjs');
  const config = makeConfig();
  const state = createState(config);
  const plan = state.plans.octmay;
  plan.assignments = [
    { group: '1.ºA', subject: 'Lengua', teacher: 'ana', source: 'manual' },
    { group: '1.ºB', subject: 'Lengua', teacher: 'old', source: 'automatic' },
  ];
  const payload = proposalPayload(config, state);
  assert.equal(payload.assigned_teachers.length, 1);
  const draft = makeProposal(payload, {
    allocation: { assignments: [{ group: '1.ºB', subject: 'Lengua', teacher: 'bea' }],
      equivalent: [{ group: '1.ºB', subject: 'Lengua', teacher: 'ce' }], diagnostics: [], optimal: true },
    candidates: { ce: [{ group: '1.ºB', subject: 'Lengua' }] },
  });
  assert.deepEqual(draft.rows.map(r => r.confidence), ['clear', 'equivalent', 'missing']);
  assert(!changeProposal(draft, '1.ºA', 'Lengua', 'ce'));
  assert(!changeProposal(draft, '1.ºB', 'Lengua', 'unknown'));
  assert(changeProposal(draft, '1.ºB', 'Lengua', 'ce'));
  assert.equal(buildPayload(config, state).assigned_teachers[1].teachers[0], 'old');
  assert(acceptProposal(plan, draft));
  assert.deepEqual(plan.assignments.map(r => [r.teacher, r.source]), [['ana', 'manual'], ['ce', 'manual']]);
  assert.equal(buildPayload(config, state).assigned_teachers[1].teachers[0], 'ce');
});

test('accepting keeps automatic assignments distinguishable and rejects invalid drafts', async () => {
  const { acceptProposal } = await import('../frontend/js/teacher-proposal.mjs');
  const plan = { assignments: [] };
  const rows = [{ group: '1.ºA', subject: 'Lengua', teacher: 'ana', source: 'automatic' }];
  assert(!acceptProposal(plan, { rows, diagnostics: [{ code: 'incompatible' }] }));
  assert.deepEqual(plan.assignments, []);
  assert(acceptProposal(plan, { rows, diagnostics: [] }));
  assert.equal(plan.assignments[0].source, 'automatic');
});

test('partial export counts only placed groups and teachers and filters stale selections', async () => {
  const { availablePdfTargets, pdfTargets, pdfNotice } = await import('../frontend/js/pdf-targets.mjs');
  const slot = { day: 1, number: 1 };
  const available = availablePdfTargets([
    {group: '1.ºA', teacher: 'ana', slot},
    {group: '1.ºB', teacher: 'ana', slot},
    {group: '1.ºC', teacher: 'pending', slot: null},
    {group: '2.ºA', teacher: 'bad-slot', slot: {day: 7, number: 1}},
  ], [slot]);
  assert.deepEqual(available.groups, ['1.ºA', '1.ºB']);
  assert.deepEqual(available.teachers, ['ana']);
  const groups = pdfTargets(available, {}, {mode: 'groups'});
  assert.equal(pdfNotice(available, groups, 18), 'Se exportarán 2 horarios disponibles. Hay 16 grupos sin horario generado.');
  const selection = pdfTargets(available, {}, {mode: 'selection', selected: ['teacher|ana', 'group|1.ºC']});
  assert.deepEqual(selection, [{kind: 'teacher', id: 'ana'}]);
  assert.equal(pdfTargets(available, {mode: 'group', group: '1.ºC'}, {mode: 'current'}).length, 0);
});

test('school logo selection yields a preview and persists through configuration export and removal', async () => {
  const { readSchoolLogo, logoPreview } = await import('../frontend/js/school-logo.mjs');
  const { exportConfiguration, importConfiguration, readConfiguration, saveConfiguration } = await import('../frontend/js/configuration-files.mjs');
  const data = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLttAAAAABJRU5ErkJggg==', 'base64');
  const file = new File([data], 'colegio.png', {type: 'image/png'});
  const config = makeConfig();
  config.school_logo_url = '/school-logo';
  config.school_year = '2026-27';
  const state = createState(config);
  const entries = new Map();
  const storage = { getItem: entries.get.bind(entries), setItem: entries.set.bind(entries) };
  assert.equal(logoPreview(config, state), '/school-logo');
  state.school_logo = await readSchoolLogo(file, async logo => assert.equal(logo.name, 'colegio.png'));
  assert.match(logoPreview(config, state), /^data:image\/png/);
  assert.equal(importConfiguration(config, exportConfiguration(state)).school_logo.name, 'colegio.png');
  saveConfiguration(storage, 'draft', state);
  assert.deepEqual(createState(config, readConfiguration(storage, 'draft')).school_logo, state.school_logo);
  state.school_logo = null;
  saveConfiguration(storage, 'draft', state);
  assert.equal(logoPreview(config, createState(config, readConfiguration(storage, 'draft'))), undefined);
  assert.equal(importConfiguration(config, exportConfiguration(state)).school_logo, null);
  await assert.rejects(readSchoolLogo(new File(['fake'], 'colegio.png', {type: 'image/png'}), async () => {}),
    /PNG, JPG o WEBP válido/);
  await assert.rejects(readSchoolLogo(new File(['<svg>'], 'colegio.svg', {type: 'image/svg+xml'})),
    /PNG, JPG o WEBP válido/);
});

test('saved timetable remains accessible for export after configuration changes', async () => {
  const { loadReview, loadExportableReview } = await import('../frontend/js/timetable-state.mjs');
  const snapshot = {plan: {period: 'octmay', teachers: {}}, current: {assignments: [{group: '1.ºA'}]}, manualRelations: []};
  const storage = { getItem: () => JSON.stringify(snapshot) };
  assert.equal(loadReview(storage, {period: 'octmay', teachers: {new: {}}}), null);
  assert.deepEqual(loadExportableReview(storage, 'octmay'), snapshot);
});

test('partial timetable includes only confirmed relations and their scheduling constraints', async () => {
  const { partialTimetablePlan } = await import('../frontend/js/partial-timetable.mjs');
  const assigned = { group: '1.ºA', subject: 'Lengua', teachers: ['ana'] };
  const teacherBlock = { teacher: 'ana', slot: {day: 1, number: 1} };
  const groupBlock = { group: '1.ºA', slot: {day: 2, number: 1} };
  const plan = {
    curriculum: [
      { group: '1.ºA', subject: 'Lengua', sessions_required: 3 },
      { group: '1.ºA', subject: 'EF', sessions_required: 2 },
      { group: '1.ºB', subject: 'Lengua', sessions_required: 0 },
    ],
    assigned_teachers: [assigned, {group: '1.ºB', subject: 'Lengua', teachers: ['bea']}],
    teachers: { ana: {}, bea: {} },
    tutors: { '1.ºA': 'ana', '1.ºB': 'bea' },
    roles: { relevant: {teacher: 'ana'}, other: {teacher: 'bea'} },
    sessions: [teacherBlock, groupBlock, {teacher: 'bea'}],
    require_teacher_coverage: true,
  };
  const scoped = partialTimetablePlan(plan);
  assert.deepEqual(scoped.curriculum, [plan.curriculum[0]]);
  assert.deepEqual(scoped.assigned_teachers, [assigned]);
  assert.deepEqual(scoped.teachers, { ana: {} });
  assert.deepEqual(scoped.tutors, { '1.ºA': 'ana' });
  assert.deepEqual(scoped.roles, { relevant: {teacher: 'ana'} });
  assert.deepEqual(scoped.sessions, [teacherBlock, groupBlock]);
  assert.deepEqual(scoped.partial_scope, { included: 1, pending: 1 });
  assert.equal(partialTimetablePlan({...plan, assigned_teachers: []}), null);
  assert.equal(partialTimetablePlan({...plan, curriculum: [plan.curriculum[0]]}), null);
  assert.equal(plan.curriculum.length, 3);
});

test('automatic school year rolls forward while a deliberate override stays in place', () => {
  const config = {...makeConfig(), school_year: '2028-29'};
  assert.equal(createState(config, {school_year: '2026-27'}).school_year, '2028-29');
  assert.equal(createState(config, {school_year: '2027-28', school_year_auto: true}).school_year, '2028-29');
  assert.equal(createState(config, {school_year: '2026-27', school_year_auto: false}).school_year, '2026-27');
});
