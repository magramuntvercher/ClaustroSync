/** Scope an already confirmed allocation to its covered curriculum. */
export function partialTimetablePlan(plan) {
  const key = row => JSON.stringify([row.group, row.subject]);
  const active = plan.curriculum.filter(row => row.sessions_required > 0);
  const covered = new Set(plan.assigned_teachers.filter(row => row.teachers.length === 1).map(key));
  const curriculum = active.filter(row => covered.has(key(row)));
  if (!curriculum.length || curriculum.length === active.length) return null;

  const relations = new Set(curriculum.map(key));
  const groups = new Set(curriculum.map(row => row.group));
  const assigned_teachers = plan.assigned_teachers.filter(row => relations.has(key(row)));
  const teachers = new Set(assigned_teachers.flatMap(row => row.teachers));
  const participants = entries => Object.fromEntries(Object.entries(entries).filter(([id]) => teachers.has(id)));
  return {
    ...plan, curriculum, assigned_teachers,
    teachers: participants(plan.teachers),
    tutors: Object.fromEntries(Object.entries(plan.tutors).filter(([, teacher]) => teachers.has(teacher))),
    roles: Object.fromEntries(Object.entries(plan.roles).filter(([, role]) => teachers.has(role.teacher))),
    sessions: plan.sessions.filter(row => teachers.has(row.teacher) || groups.has(row.group)),
    partial_scope: { included: curriculum.length, pending: active.length - curriculum.length },
  };
}
