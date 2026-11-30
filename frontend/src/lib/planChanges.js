/**
 * The chat panel's reply after a plan is changed (A7): what was added, removed and changed,
 * and the plan's new estimate (its activities only, not lodging or other costs).
 */
import { formatCurrency } from './format';

export const NOTHING_CHANGED =
  "I couldn't find anything to change for that. Try being more specific, like 'swap the museum on day 2 for a park'.";

/** Every activity in the plan, tagged with its day number. */
function activitiesOf(plan) {
  return (plan?.days ?? []).flatMap((day) =>
    (day.activities ?? []).map((activity) => ({ ...activity, day: day.day_number })),
  );
}

function sameStop(a, b) {
  return a.day === b.day && a.name === b.name;
}

/** Same stop, but a different time, place or cost. */
function differs(a, b) {
  return (
    a.start_time !== b.start_time ||
    a.end_time !== b.end_time ||
    a.location !== b.location ||
    a.estimated_cost !== b.estimated_cost
  );
}

/** Counts of added, removed and changed activities between two plans. */
export function compareActivities(oldPlan, newPlan) {
  const left = activitiesOf(oldPlan); // old activities not matched yet
  const unmatched = [];
  let changed = 0;
  let added = 0;

  // First: same day, name and start time.
  for (const activity of activitiesOf(newPlan)) {
    const index = left.findIndex((old) => sameStop(old, activity) && old.start_time === activity.start_time);
    if (index === -1) {
      unmatched.push(activity);
    } else {
      if (differs(left[index], activity)) changed += 1;
      left.splice(index, 1);
    }
  }

  // Then: same day and name at a new time is a change, not a remove plus an add.
  for (const activity of unmatched) {
    const index = left.findIndex((old) => sameStop(old, activity));
    if (index === -1) {
      added += 1;
    } else {
      changed += 1;
      left.splice(index, 1);
    }
  }

  return { added, removed: left.length, changed };
}

/** "a", "a and b", "a, b and c". */
function joinParts(parts) {
  if (parts.length < 2) return parts.join('');
  return `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
}

/** "I added 2 stops, removed 1 and changed 3." The first count says "stop(s)". */
function activitySentence({ added, removed, changed }) {
  const parts = [
    ['added', added],
    ['removed', removed],
    ['changed', changed],
  ]
    .filter(([, count]) => count > 0)
    .map(([verb, count], i) => (i === 0 ? `${verb} ${count} ${count === 1 ? 'stop' : 'stops'}` : `${verb} ${count}`));
  return `I ${joinParts(parts)}.`;
}

const toCents = (amount) => Math.round((amount ?? 0) * 100);

/** The reply text shown in the chat after a plan change. */
export function describePlanChange(oldPlan, newPlan) {
  const counts = compareActivities(oldPlan, newPlan);
  const activitiesChanged = counts.added + counts.removed + counts.changed > 0;
  const oldTotal = oldPlan?.total_estimated_cost ?? 0;
  const newTotal = newPlan?.total_estimated_cost ?? 0;
  const totalChanged = toCents(oldTotal) !== toCents(newTotal);

  if (!activitiesChanged && !totalChanged) return NOTHING_CHANGED;

  const what = activitiesChanged ? activitySentence(counts) : 'I updated the costs.';
  const total = totalChanged
    ? `New plan estimate: ${formatCurrency(newTotal)} (was ${formatCurrency(oldTotal)}).`
    : `Plan estimate is still ${formatCurrency(newTotal)}.`;
  return `Done. ${what} ${total}`;
}
