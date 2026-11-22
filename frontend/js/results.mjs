const ISSUE_LABELS = {
  no_enabled_teacher: 'No hay profesores habilitados',
  missing_allocation_tutor: 'Falta el tutor del grupo',
  no_teacher_for_course: 'El curso queda fuera de los permisos docentes',
  no_teacher_for_subject: 'Falta un docente autorizado para la materia',
  allocation_fixed_conflict: 'Franjas ocupadas por bloqueos o actividades fijas',
  allocation_overload: 'Capacidad docente insuficiente',
  allocation_timeout: 'Asignación pendiente de comprobar por tiempo',

  fixed_session: 'La sesión no se puede mover',
  changed_lock: 'Una sesión fija debe conservar su franja',
  daily_subject_limit: 'La asignatura superaría dos sesiones en el día',
  three_consecutive: 'La asignatura tendría tres sesiones consecutivas',
  duration: 'La sesión requiere una franja de 60 minutos',
  invalid_swap: 'Intercambio no válido',
  parallel_gap_increased: 'Aumenta la diferencia entre paralelos',
  quality_decreased: 'Empeora un criterio de calidad',

  uncovered_relation: 'Asignatura y grupo sin docente',
  inactive_teacher_assignment: 'Asignación sin sesiones en el plan lectivo',
  ambiguous_teacher_assignment: 'Hay que elegir un único docente',
  allocation_infeasible: 'El reparto fijado es incompatible',
  allocation_unproven: 'Comprobación del reparto pendiente',
  unavailable_preassigned_teacher: 'Un docente asignado está deshabilitado o ya no existe',
  ineligible_preassigned_teacher: 'Un docente asignado no puede impartir esa materia en el curso',

  no_available_placement: 'Actividad sin franja o docente disponible',
  teacher_capacity: 'Profesorado sobrecargado',
  group_capacity: 'Grupo sin franjas suficientes',
  curriculum_group_capacity: 'Demasiadas sesiones en el plan lectivo',
  group_overlap: 'Dos actividades coinciden para el mismo grupo',
  teacher_overlap: 'Dos actividades coinciden para el mismo docente',
  fixed_role_conflict: 'Un cargo fijo coincide con otra actividad',
  invalid_role: 'Revisa el docente y las franjas del cargo',
  unavailable_teacher: 'Docente deshabilitado o sin configurar',
  ineligible_teacher: 'Docente incompatible con la asignatura o el grupo',
  invalid_reservation: 'Bloqueo incompleto',
  invalid_slot: 'Franja inválida para el periodo',
  conflicting_demand: 'Demanda incompatible con el resto del horario',
  optimization_timeout: 'Se alcanzó el límite de tiempo para buscar mejoras',
  feasibility_unproven: 'Se agotó el tiempo de búsqueda',
};

export function readableIssue(issue, staff = {}) {
  let detail = issue.detail
    .replace(/Slot\(day=<Day\.[A-Z]+: (\d+)>, number=(\d+)\)/g,
      (_, day, number) => `${['', 'Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes'][day]} · S${number}`)
    .replace(/<Subject\.[A-Z_]+: '([^']+)'>/g, '$1');
  for (const [id, name] of Object.entries(staff)) detail = detail.replaceAll(id, () => name);
  return {
    title: ISSUE_LABELS[issue.code] || 'Revisa esta incidencia',
    detail: issue.code === 'optimization_timeout' ? '' : detail,
    code: issue.code,
  };
}

export function validationSummary(result) {
  if (result.valid) return { title: 'Configuración correcta', issues: [] };
  const count = result.diagnostics.length;
  return {
    title: count === 1 ? 'Hay que corregir 1 problema' : `Hay que corregir ${count} problemas`,
    issues: result.diagnostics,
  };
}

export function solveSummary(result) {
  switch (result.status) {
    case 'OPTIMAL': return { title: 'Horario completo generado', detail: 'Se han comprobado todos los objetivos de calidad.', usable: true };
    case 'FEASIBLE': return { title: 'Horario completo generado', detail: 'El sistema podría encontrar pequeñas mejoras dedicando más tiempo.', usable: true };
    case 'INFEASIBLE': return { title: 'No se puede completar el horario', detail: 'Revisa las incompatibilidades de la configuración.', usable: false };
    default: return { title: 'La búsqueda no ha concluido', detail: 'Todavía no se ha encontrado un horario válido. Puedes intentarlo con más tiempo.', usable: false };
  }
}
