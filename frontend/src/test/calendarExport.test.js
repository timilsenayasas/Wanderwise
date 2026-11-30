import { describe, expect, it } from 'vitest';
import { buildCalendarFile } from '../lib/calendarExport';

const PLAN = {
  trip_id: 7,
  destination: 'Chicago, IL',
  days: [
    {
      date: '2026-11-05',
      activities: [
        {
          id: 1,
          name: 'Art Institute of Chicago',
          start_time: '09:00',
          end_time: '11:00',
          duration_minutes: 120,
          location: '111 S Michigan Ave',
          description: 'World-class art museum.',
        },
        {
          id: 2,
          name: 'Lunch',
          start_time: '12:00',
          end_time: '13:00',
          duration_minutes: 60,
          location: 'Chicago, IL',
          description: 'Local food.',
        },
      ],
    },
    {
      date: '2026-11-06',
      activities: [
        {
          id: 3,
          name: 'Overnight flight',
          start_time: '22:00',
          end_time: '02:00',
          duration_minutes: 240,
          location: 'Airport',
          description: 'Return flight.',
        },
      ],
    },
  ],
};

describe('Calendar export', () => {
  it('creates a valid calendar structure', () => {
    const content = buildCalendarFile(PLAN);

    expect(content).toContain('BEGIN:VCALENDAR\r\n');
    expect(content).toContain('VERSION:2.0\r\n');
    expect(content).toContain('PRODID:');
    expect(content.endsWith('END:VCALENDAR\r\n')).toBe(true);
  });

  it('creates one event for every activity', () => {
    const content = buildCalendarFile(PLAN);

    expect(content.match(/BEGIN:VEVENT/g)).toHaveLength(3);
    expect(content.match(/END:VEVENT/g)).toHaveLength(3);
  });

  it('preserves activity dates and local times', () => {
    const content = buildCalendarFile(PLAN);

    expect(content).toContain('DTSTART:20261105T090000\r\n');
    expect(content).toContain('DTEND:20261105T110000\r\n');
    expect(content).toContain('DTSTART:20261105T120000\r\n');
    expect(content).toContain('DTEND:20261105T130000\r\n');
  });

  it('includes activity names, locations and descriptions', () => {
    const content = buildCalendarFile(PLAN);

    expect(content).toContain('SUMMARY:Art Institute of Chicago');
    expect(content).toContain('LOCATION:111 S Michigan Ave');
    expect(content).toContain('DESCRIPTION:World-class art museum.');
  });

  it('handles activities that end the following day', () => {
    const content = buildCalendarFile(PLAN);

    expect(content).toContain('DTSTART:20261106T220000');
    expect(content).toContain('DTEND:20261107T020000');
  });

  it('creates unique and stable event IDs', () => {
    const content = buildCalendarFile(PLAN);
    const ids = content.match(/^UID:.*$/gm);

    expect(ids).toHaveLength(3);
    expect(new Set(ids).size).toBe(3);
    expect(buildCalendarFile(PLAN).match(/^UID:.*$/gm)).toEqual(ids);
  });

  it('escapes special calendar characters', () => {
    const content = buildCalendarFile(PLAN);

    expect(content).toContain('LOCATION:Chicago\\, IL');
  });

  it('handles an itinerary without activities', () => {
    const content = buildCalendarFile({
      ...PLAN,
      days: [],
    });

    expect(content).not.toContain('BEGIN:VEVENT');
    expect(content).toContain('END:VCALENDAR');
  });

  it('folds long lines within 75 UTF-8 bytes', () => {
    const plan = structuredClone(PLAN);
    plan.days[0].activities[0].description = 'नेपाल '.repeat(40);

    const content = buildCalendarFile(plan);

    for (const line of content.split('\r\n')) {
      expect(new TextEncoder().encode(line).length)
        .toBeLessThanOrEqual(75);
    }

    expect(content.replace(/\r\n /g, ''))
      .toContain('DESCRIPTION:' + 'नेपाल '.repeat(40));
  });
});
