import { createState } from './state.mjs';
import { validSchoolLogo } from './school-logo.mjs';
import { clearReviews } from './timetable-state.mjs';

const key = value => typeof value === 'string' && value.length > 0
  && !['__proto__', 'constructor', 'prototype'].includes(value);
const count = value => Number.isSafeInteger(value) && value >= 0;
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const arrayOf = (value, predicate) => Array.isArray(value) && value.every(predicate);
const unique = values => new Set(values).size === values.length;

export function exportConfiguration(state) {
  return JSON.stringify({
    version: 1, period: state.period, school_year: state.school_year, school_year_auto: state.school_year_auto, school_logo: state.school_logo, teachers: state.teachers, plans: state.plans,
  }, null, 2);
}

export function importConfiguration(configuration, text) {
  const data = JSON.parse(text);
  const invalid = () => { throw new Error('El archivo no contiene una configuración compatible de ClaustroSync.'); };
  if (!record(data) || data.version !== 1 || !record(data.plans)
      || !Object.keys(configuration.periods).includes(data.period)) invalid();
  if (data.school_year_auto !== undefined && typeof data.school_year_auto !== 'boolean') invalid();
  if (data.school_year !== undefined && (typeof data.school_year !== 'string'
      || data.school_year.length > 35 || (configuration.school_year && !data.school_year.trim()))) invalid();
  if (data.school_logo != null && !validSchoolLogo(data.school_logo)) invalid();
  if (!arrayOf(data.teachers, t => record(t) && key(t.id) && key(t.name)
    && typeof t.enabled === 'boolean' && typeof t.tiene_dictamen === 'boolean'
    && typeof t.specialist_material === 'boolean'
    && (t.tutor === '' || Object.hasOwn(configuration.groups, t.tutor))
    && arrayOf(t.courses, grade => [1, 2, 3, 4, 5, 6].includes(grade))
    && arrayOf(t.subjects, subject => configuration.subjects.includes(subject))
    && arrayOf(t.specialties, subject => configuration.specialist_subjects.includes(subject)))) invalid();
  if (!unique(data.teachers.map(t => t.id)) || !unique(data.teachers.map(t => t.tutor).filter(Boolean))) invalid();
  for (const [period, spec] of Object.entries(configuration.periods)) {
    const plan = data.plans[period];
    const validSlot = slot => record(slot) && spec.slots.some(s => s.day === slot.day && s.number === slot.number);
    if (!record(plan) || !record(plan.edits) || !Object.entries(plan.edits).every(([grade, edits]) =>
      Object.hasOwn(spec.curriculum, grade) && record(edits) && Object.entries(edits).every(([subject, n]) =>
        spec.curriculum[grade].some(row => row.subject === subject) && count(n)))) invalid();
    if (!arrayOf(plan.roles, role => record(role) && key(role.id) && key(role.name)
      && typeof role.teacher === 'string' && count(role.total_sessions) && arrayOf(role.fixed_slots, validSlot))) invalid();
    if (!arrayOf(plan.blocks, block => record(block) && key(block.id) && typeof block.teacher === 'string'
      && (block.slot === null || validSlot(block.slot)))) invalid();
    if (!arrayOf(plan.assignments, row => record(row) && key(row.teacher)
      && Object.hasOwn(configuration.groups, row.group) && configuration.subjects.includes(row.subject)
      && ['manual', 'automatic'].includes(row.source))) invalid();
    if (!unique(plan.roles.map(role => role.id)) || !unique(plan.blocks.map(block => block.id))
      || !unique(plan.assignments.map(row => JSON.stringify([row.group, row.subject])))) invalid();
  }
  return createState(configuration, data);
}

export function readConfiguration(storage, storageKey) {
  try { return JSON.parse(storage.getItem(storageKey)) || {}; }
  catch { return {}; }
}

export function saveConfiguration(storage, storageKey, state) {
  try { storage.setItem(storageKey, exportConfiguration(state)); return true; }
  catch { return false; }
}


export function resetConfiguration(storage, storageKey, configuration) {
  if (storage) {
    clearReviews(storage, Object.keys(configuration.periods));
    storage.removeItem(storageKey);
  }
  return createState(configuration);
}
