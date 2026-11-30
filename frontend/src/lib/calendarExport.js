function escapeText(value) {
  return String(value ?? '')
    .replace(/\\/g, '\\\\')
    .replace(/\r\n|\r|\n/g, '\\n')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,');
}

function formatDateTime(date) {
  return date.toISOString()
    .replace(/[-:]/g, '')
    .replace(/\.\d{3}Z$/, '');
}

function foldLine(line) {
  const encoder = new TextEncoder();
  const parts = [];
  let current = '';

  for (const char of line) {
    if (encoder.encode(current + char).length > 75) {
      parts.push(current);
      current = ' ';
    }
    current += char;
  }

  parts.push(current);
  return parts.join('\r\n');
}

export function buildCalendarFile(itinerary) {
  const stamp = formatDateTime(new Date()) + 'Z';

  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//WanderWise//Trip Calendar//EN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
    `X-WR-CALNAME:${escapeText(itinerary.destination)}`,
  ];

  for (const day of itinerary.days ?? []) {
    for (const [index, activity] of (day.activities ?? []).entries()) {
      const start = new Date(
        `${day.date}T${activity.start_time}Z`
      );

      if (Number.isNaN(start.getTime())) continue;

      let end = new Date(
        `${day.date}T${activity.end_time}Z`
      );

      if (Number.isNaN(end.getTime()) ||
          end.getTime() === start.getTime()) {
        end = new Date(
          start.getTime() +
          (Number(activity.duration_minutes) || 60) * 60000
        );
      } else if (end < start) {
        end.setUTCDate(end.getUTCDate() + 1);
      }

      lines.push(
        'BEGIN:VEVENT',
        `UID:${itinerary.trip_id}-${day.date}-${activity.id ?? index}@wanderwise`,
        `DTSTAMP:${stamp}`,
        `DTSTART:${formatDateTime(start)}`,
        `DTEND:${formatDateTime(end)}`,
        `SUMMARY:${escapeText(activity.name)}`,
        `LOCATION:${escapeText(activity.location)}`,
        `DESCRIPTION:${escapeText(activity.description)}`,
        'END:VEVENT'
      );
    }
  }

  lines.push('END:VCALENDAR');

  return lines.map(foldLine).join('\r\n') + '\r\n';
}

export function downloadCalendar(itinerary) {
  const content = buildCalendarFile(itinerary);

  const blob = new Blob([content], {
    type: 'text/calendar;charset=utf-8',
  });

  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');

  const destination = String(itinerary.destination || 'trip')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');

  link.href = url;
  link.download = `wanderwise-${destination || 'trip'}.ics`;

  document.body.appendChild(link);
  link.click();
  link.remove();

  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
