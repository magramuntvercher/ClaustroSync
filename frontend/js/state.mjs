export const DAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes'];
export const PERIODS = { octmay: 'Octubre–Mayo', sepjun: 'Septiembre–Junio' };
export const subjectLabel = subject => ({
  'Religión': 'Religión / Atención Educativa', EF: 'Educación Física',
})[subject] || subject;

export function createState(configuration, saved = {}) {
  const plans = {};
  for (const period of Object.keys(configuration.periods)) {
    const previous = saved.plans?.[period];
    plans[period] = {
      edits: previous?.edits || {}, roles: previous?.roles || [], blocks: previous?.blocks || [],
      assignments: previous?.assignments || (previous?.priorities || [])
        .filter(row => row.teachers.length === 1)
        .map(row => ({ group: row.group, subject: row.subject, teacher: row.teachers[0], source: 'manual' })),
    };
  }
  // Legacy drafts stored the old default as an ordinary value.
  const automaticYear = !saved.school_year ||
    (saved.school_year_auto ?? (saved.school_year === '2026-27'));
  return {
    period: plans[saved.period] ? saved.period : 'octmay',
    grade: 1,
    school_year: automaticYear ? configuration.school_year ?? '' : saved.school_year,
    school_year_auto: automaticYear,
    school_logo: saved.school_logo,
    teachers: saved.teachers ?? (configuration.teachers || []).map(({ id, name }) => ({
      id, name, enabled: true, tutor: '', courses: [], subjects: [], specialties: [],
      specialist_material: false, tiene_dictamen: false,
    })),
    plans,
  };
}

export function getRows(configuration, state, grade) {
  const edits = state.plans[state.period].edits[grade] || {};
  return configuration.periods[state.period].curriculum[grade].map(row => ({
    ...row, sessions_required: edits[row.subject] ?? row.sessions_required,
  }));
}

export function editSessions(state, grade, subject, rawValue) {
  if (!/^\d+$/.test(String(rawValue))) return false;
  const value = Number(rawValue);
  if (!Number.isSafeInteger(value)) return false;
  const edits = state.plans[state.period].edits;
  (edits[grade] ??= {})[subject] = value;
  return true;
}

export function buildPayload(configuration, state) {
  const plan = state.plans[state.period];
  const teachers = Object.fromEntries(state.teachers.map(teacher => [teacher.id, {
    enabled: teacher.enabled, courses: teacher.courses, subjects: teacher.subjects,
    specialties: teacher.specialties, specialist_material: teacher.specialist_material,
    tiene_dictamen: teacher.tiene_dictamen,
  }]));
  return {
    period: state.period,
    teachers,
    tutors: Object.fromEntries(state.teachers.filter(t => t.tutor).map(t => [t.tutor, t.id])),
    curriculum: Object.entries(configuration.groups).flatMap(([group, grade]) =>
      getRows(configuration, state, grade).map(row => ({ group, ...row }))),
    assigned_teachers: plan.assignments.map(({ group, subject, teacher }) =>
      ({ group, subject, teachers: [teacher] })),
    roles: Object.fromEntries(plan.roles.map(role => [role.id, {
      teacher: role.teacher, total_sessions: role.total_sessions, fixed_slots: role.fixed_slots,
    }])),
    sessions: plan.blocks.map(block => ({
      id: block.id, activity: 'Bloqueo', teacher: block.teacher, slot: block.slot,
    })),
  };
}

export const slotKey = slot => `${slot.day}:${slot.number}`;
export const parseSlot = key => {
  const [day, number] = key.split(':').map(Number);
  return { day, number };
};


export function setManualAssignment(plan, group, subject, teacher, checked) {
  const row = plan.assignments.find(item => item.group === group && item.subject === subject);
  if (row?.source === 'manual' && row.teacher !== teacher) return;
  if (!checked && (row?.teacher !== teacher || row.source !== 'manual')) return;
  plan.assignments = plan.assignments.filter(item => item !== row);
  if (checked) plan.assignments.push({ group, subject, teacher, source: 'manual' });
}

export function mergeAutomaticAssignments(plan, rows) {
  for (const row of rows) {
    if (!plan.assignments.some(item => item.group === row.group && item.subject === row.subject)) {
      plan.assignments.push({ ...row, source: 'automatic' });
    }
  }
}

export function coverageRows(configuration, state) {
  const assignments = state.plans[state.period].assignments;
  const rows = buildPayload(configuration, state).curriculum
    .filter(row => row.sessions_required > 0)
    .map(({ group, subject }) => assignments.find(item => item.group === group && item.subject === subject)
      || { group, subject, source: 'uncovered' });
  return [...rows, ...assignments.filter(item => !rows.includes(item))];
}


export function teacherDisplayName(teachers, teacher) {
  const matching = teachers.filter(item => item.name === teacher.name);
  return matching.length < 2 ? teacher.name
    : `${teacher.name} (${matching.findIndex(item => item.id === teacher.id) + 1})`;
}
