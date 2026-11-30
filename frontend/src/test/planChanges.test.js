import { describe, expect, it } from 'vitest';
import { compareActivities, describePlanChange, NOTHING_CHANGED } from '../lib/planChanges';

let nextId = 1;

function stop(name, start_time = '09:00', extra = {}) {
  nextId += 1;
  return {
    id: nextId,
    name,
    start_time,
    end_time: '10:00',
    location: 'Downtown',
    estimated_cost: 20,
    ...extra,
  };
}

/** A saved plan: each argument is one day's activities. */
function plan(total, ...days) {
  return {
    total_estimated_cost: total,
    days: days.map((activities, i) => ({ id: i + 1, day_number: i + 1, date: `2026-11-0${i + 5}`, activities })),
    cost_items: [],
  };
}

describe('compareActivities', () => {
  it('counts added stops', () => {
    const before = plan(100, [stop('Museum')]);
    const after = plan(100, [stop('Museum'), stop('Food tour', '12:00'), stop('Park', '15:00')]);
    expect(compareActivities(before, after)).toEqual({ added: 2, removed: 0, changed: 0 });
  });

  it('counts removed stops', () => {
    const before = plan(100, [stop('Museum'), stop('Park', '15:00')]);
    const after = plan(100, [stop('Museum')]);
    expect(compareActivities(before, after)).toEqual({ added: 0, removed: 1, changed: 0 });
  });

  it('counts a new time, place or cost as changed', () => {
    const before = plan(100, [stop('Museum'), stop('Lunch', '12:00'), stop('Park', '15:00'), stop('Show', '19:00')]);
    const after = plan(100, [
      stop('Museum', '10:00'),
      stop('Lunch', '12:00', { location: 'Old Town' }),
      stop('Park', '15:00', { estimated_cost: 0 }),
      stop('Show', '19:00', { end_time: '22:00' }),
    ]);
    expect(compareActivities(before, after)).toEqual({ added: 0, removed: 0, changed: 4 });
  });

  it('treats a stop moved to another day as removed and added', () => {
    const before = plan(100, [stop('Museum')], []);
    const after = plan(100, [], [stop('Museum')]);
    expect(compareActivities(before, after)).toEqual({ added: 1, removed: 1, changed: 0 });
  });

  it('ignores new ids and a different order', () => {
    const before = plan(100, [stop('Museum'), stop('Park', '15:00')]);
    const after = plan(100, [stop('Park', '15:00'), stop('Museum')]);
    expect(compareActivities(before, after)).toEqual({ added: 0, removed: 0, changed: 0 });
  });
});

describe('describePlanChange', () => {
  it('describes added stops', () => {
    const before = plan(100, [stop('Museum')]);
    const after = plan(130, [stop('Museum'), stop('Cooking class', '17:00')]);
    expect(describePlanChange(before, after)).toBe('Done. I added 1 stop. New plan estimate: $130 (was $100).');
  });

  it('describes removed stops', () => {
    const before = plan(140, [stop('Museum'), stop('Park', '15:00'), stop('Show', '19:00')]);
    const after = plan(100, [stop('Museum')]);
    expect(describePlanChange(before, after)).toBe('Done. I removed 2 stops. New plan estimate: $100 (was $140).');
  });

  it('describes changed stops', () => {
    const before = plan(100, [stop('Museum')]);
    const after = plan(100, [stop('Museum', '11:00')]);
    expect(describePlanChange(before, after)).toBe('Done. I changed 1 stop. Plan estimate is still $100.');
  });

  it('describes a mix of changes', () => {
    const before = plan(1410, [
      stop('Museum'),
      stop('Lunch', '12:00'),
      stop('Park', '15:00'),
      stop('Show', '19:00'),
      stop('Night market', '21:00'),
    ]);
    const after = plan(1240, [
      stop('Museum', '10:00'),
      stop('Lunch', '12:00', { location: 'Old Town' }),
      stop('Park', '15:00', { estimated_cost: 0 }),
      stop('Night market', '21:00'),
      stop('Cooking class', '17:00'),
      stop('Tea house', '18:30'),
    ]);
    expect(describePlanChange(before, after)).toBe(
      'Done. I added 2 stops, removed 1 and changed 3. New plan estimate: $1,240 (was $1,410).',
    );
  });

  it('joins two kinds of change with "and"', () => {
    const before = plan(100, [stop('Museum'), stop('Park', '15:00')]);
    const after = plan(100, [stop('Museum', '10:00')]);
    expect(describePlanChange(before, after)).toBe('Done. I removed 1 stop and changed 1. Plan estimate is still $100.');
  });

  it('says nothing changed when the plan is the same', () => {
    const before = plan(100, [stop('Museum')]);
    const after = plan(100, [stop('Museum')]);
    expect(describePlanChange(before, after)).toBe(NOTHING_CHANGED);
    expect(NOTHING_CHANGED).toBe(
      "I couldn't find anything to change for that. Try being more specific, like 'swap the museum on day 2 for a park'.",
    );
  });

  it('mentions the costs when only the total changed', () => {
    const before = plan(100, [stop('Museum')]);
    const after = plan(85.5, [stop('Museum')]);
    expect(describePlanChange(before, after)).toBe(
      'Done. I updated the costs. New plan estimate: $85.50 (was $100).',
    );
  });
});
