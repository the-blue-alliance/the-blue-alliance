import { Temporal } from 'temporal-polyfill';
import { afterEach, describe, expect, test, vi } from 'vitest';

import { Event, EventType } from '~/api/tba/read';
import {
  EVENT_SSR_TTL_SECONDS,
  eventCacheControlHeaders,
  eventSsrTtlSeconds,
  getCurrentWeekEvents,
  getCurrentWeekSeasons,
  getDivisionShortform,
  getEventCompactDateString,
  getEventDateString,
  getEventNormalizedName,
  getEventWeekString,
  getPublicAgendaUrl,
  getRemappedRobots,
  groupEventsByParent,
  groupEventsBySections,
  hasEventEnded,
  isAfterEventEndDate,
  isEventActive,
  isEventWithinADay,
  isEventWithinDays,
  isValidEventKey,
  sortEvents,
  sortEventsComparator,
  stripParentPrefix,
  toCalendarEvent,
} from '~/lib/eventUtils';

describe('groupEventsByParent', () => {
  function makeEvent(
    key: string,
    start_date: string,
    division_keys: string[] = [],
  ): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return { key, start_date, end_date: start_date, division_keys };
  }

  test('standalone events pass through unchanged', () => {
    const a = makeEvent('2024cthar', '2024-04-10');
    const b = makeEvent('2024mabos', '2024-04-11');
    expect(groupEventsByParent([a, b]).map((e) => e.key)).toEqual([
      '2024cthar',
      '2024mabos',
    ]);
  });

  test('division events appear immediately after their parent, sorted by key', () => {
    const parent = makeEvent('2024cmp', '2024-04-17', [
      '2024cmptx',
      '2024cmpmi',
    ]);
    const div1 = makeEvent('2024cmptx', '2024-04-17');
    const div2 = makeEvent('2024cmpmi', '2024-04-17');
    expect(groupEventsByParent([parent, div1, div2]).map((e) => e.key)).toEqual(
      ['2024cmp', '2024cmpmi', '2024cmptx'],
    );
  });

  test('group is sorted before a later standalone event', () => {
    // Parent starts Apr 17, but its division starts Apr 15 — group should
    // sort before a standalone event starting Apr 16.
    const standalone = makeEvent('2024other', '2024-04-16');
    const parent = makeEvent('2024cmp', '2024-04-17', ['2024cmpnew']);
    const division = makeEvent('2024cmpnew', '2024-04-15');
    expect(
      groupEventsByParent([standalone, parent, division]).map((e) => e.key),
    ).toEqual(['2024cmp', '2024cmpnew', '2024other']);
  });

  test('standalone event sorts before a group that starts later', () => {
    const standalone = makeEvent('2024early', '2024-04-10');
    const parent = makeEvent('2024cmp', '2024-04-17', ['2024cmpnew']);
    const division = makeEvent('2024cmpnew', '2024-04-17');
    expect(
      groupEventsByParent([parent, division, standalone]).map((e) => e.key),
    ).toEqual(['2024early', '2024cmp', '2024cmpnew']);
  });

  test('parent that starts after all of its divisions still sorts first', () => {
    // Real DCMP shape: the parent event is the finals day only, so it starts
    // after every division.
    const parent = makeEvent('2026necmp', '2026-04-18', [
      '2026necmp1',
      '2026necmp2',
    ]);
    const div1 = makeEvent('2026necmp1', '2026-04-15');
    const div2 = makeEvent('2026necmp2', '2026-04-15');
    expect(groupEventsByParent([div1, div2, parent]).map((e) => e.key)).toEqual(
      ['2026necmp', '2026necmp1', '2026necmp2'],
    );
  });

  test('divisions listed before their parent are regrouped under it', () => {
    // Ordering produced by sortEventsComparator for the 2026 Week 7 section:
    // divisions bubble to the top and parents sink to the bottom.
    const events = [
      makeEvent('2026necmp1', '2026-04-15'),
      makeEvent('2026necmp2', '2026-04-15'),
      makeEvent('2026nytr', '2026-04-15'),
      makeEvent('2026oncmp1', '2026-04-16'),
      makeEvent('2026oncmp2', '2026-04-16'),
      makeEvent('2026incmp', '2026-04-17'),
      makeEvent('2026necmp', '2026-04-18', ['2026necmp1', '2026necmp2']),
      makeEvent('2026oncmp', '2026-04-19', ['2026oncmp1', '2026oncmp2']),
    ];
    expect(groupEventsByParent(events).map((e) => e.key)).toEqual([
      '2026nytr',
      '2026necmp',
      '2026necmp1',
      '2026necmp2',
      '2026oncmp',
      '2026oncmp1',
      '2026oncmp2',
      '2026incmp',
    ]);
  });

  test('division not present in the event list is silently omitted', () => {
    const parent = makeEvent('2024cmp', '2024-04-17', [
      '2024cmpnew',
      '2024cmpmissing',
    ]);
    const division = makeEvent('2024cmpnew', '2024-04-17');
    expect(groupEventsByParent([parent, division]).map((e) => e.key)).toEqual([
      '2024cmp',
      '2024cmpnew',
    ]);
  });
});

describe('getRemappedRobots', () => {
  function makeEvent(remap_teams: Record<string, string> | null): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return { key: '2026bc2', remap_teams };
  }

  test('returns the robot remapped to the team', () => {
    expect(
      getRemappedRobots(makeEvent({ frc9997: 'frc3467B' }), 'frc3467'),
    ).toEqual([{ sourceTeamKey: 'frc9997', robotKey: 'frc3467B' }]);
  });

  test('ignores robots remapped to other teams', () => {
    expect(
      getRemappedRobots(makeEvent({ frc9990: 'frc190B' }), 'frc3467'),
    ).toEqual([]);
  });

  test('ignores robots of a team whose number starts with the team number', () => {
    expect(
      getRemappedRobots(makeEvent({ frc9997: 'frc34671B' }), 'frc3467'),
    ).toEqual([]);
  });

  test('ignores pre-rookie remaps without a letter suffix', () => {
    expect(
      getRemappedRobots(makeEvent({ frc9997: 'frc3467' }), 'frc3467'),
    ).toEqual([]);
  });

  test('returns nothing when the event has no remaps', () => {
    expect(getRemappedRobots(makeEvent(null), 'frc3467')).toEqual([]);
  });

  test('orders robots by letter', () => {
    expect(
      getRemappedRobots(
        makeEvent({ frc9996: 'frc3467C', frc9997: 'frc3467B' }),
        'frc3467',
      ),
    ).toEqual([
      { sourceTeamKey: 'frc9997', robotKey: 'frc3467B' },
      { sourceTeamKey: 'frc9996', robotKey: 'frc3467C' },
    ]);
  });
});

describe('stripParentPrefix', () => {
  test('strips matching prefix and space separator', () => {
    expect(
      stripParentPrefix(
        'FIRST Championship Newton Division',
        'FIRST Championship',
      ),
    ).toBe('Newton Division');
  });

  test('strips matching prefix and dash separator', () => {
    expect(
      stripParentPrefix(
        'FIRST Championship - Newton Division',
        'FIRST Championship',
      ),
    ).toBe('Newton Division');
  });

  test('strips matching prefix and en-dash separator', () => {
    expect(
      stripParentPrefix(
        'FIRST Championship – Newton Division',
        'FIRST Championship',
      ),
    ).toBe('Newton Division');
  });

  test('strips matching prefix and em-dash separator', () => {
    expect(
      stripParentPrefix(
        'FIRST Championship — Newton Division',
        'FIRST Championship',
      ),
    ).toBe('Newton Division');
  });

  test('returns name unchanged when prefix does not match', () => {
    expect(stripParentPrefix('Newton Division', 'FIRST Championship')).toBe(
      'Newton Division',
    );
  });

  test('returns name unchanged when parentName is undefined', () => {
    expect(stripParentPrefix('Newton Division', undefined)).toBe(
      'Newton Division',
    );
  });

  test('returns name unchanged when parentName is empty string', () => {
    expect(stripParentPrefix('Newton Division', '')).toBe('Newton Division');
  });
});

describe('isValidEventKey', () => {
  test.each(['2010ct', '2014onto2', '202121fim', '2022dc305'])(
    'valid event key',
    (key) => {
      expect(isValidEventKey(key)).toBe(true);
    },
  );

  test.each(['210c1', 'frc2010ct', '2010 ct'])('invalid event key', (key) => {
    expect(isValidEventKey(key)).toBe(false);
  });
});

describe('getEventDateString', () => {
  test('Same start and end date', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-01-01',
      end_date: '2024-01-01',
    };
    expect(getEventDateString(event, 'short')).toEqual('Jan 1, 2024');
  });

  test('Different start and end dates', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-01-01',
      end_date: '2024-01-03',
    };
    expect(getEventDateString(event, 'short')).toEqual('Jan 1 to Jan 3, 2024');
  });

  test('Different month start and end dates', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-03-30',
      end_date: '2024-04-01',
    };
    expect(getEventDateString(event, 'short')).toEqual('Mar 30 to Apr 1, 2024');
  });
});

describe('getEventCompactDateString', () => {
  test.each([
    ['one-day event', '2024-03-05', '2024-03-05', 'Mar 5'],
    ['same-month event', '2024-03-05', '2024-03-08', 'Mar 5–8'],
    ['cross-month event', '2024-03-30', '2024-04-01', 'Mar 30 – Apr 1'],
  ])('formats a %s', (_name, start_date, end_date, expected) => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = { start_date, end_date };

    expect(getEventCompactDateString(event)).toEqual(expected);
  });
});

describe('toCalendarEvent', () => {
  test('sets title, allDay, description, url, and location', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      key: '2024cthar',
      name: 'Hartford Regional',
      year: 2024,
      start_date: '2024-03-28',
      end_date: '2024-03-30',
      location_name: 'Hartford Convention Center',
      city: 'Hartford',
      state_prov: 'CT',
      country: 'USA',
    };
    const cal = toCalendarEvent(event);
    expect(cal.title).toBe('Hartford Regional 2024');
    expect(cal.allDay).toBe(true);
    expect(cal.description).toBe(
      'https://www.thebluealliance.com/event/2024cthar',
    );
    expect(cal.url).toBe('https://www.thebluealliance.com/event/2024cthar');
    expect(cal.location).toBe('Hartford Convention Center, Hartford, CT, USA');
  });

  test('start is midnight UTC on start_date', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      key: '2024cthar',
      name: 'Hartford Regional',
      year: 2024,
      start_date: '2024-03-28',
      end_date: '2024-03-30',
      location_name: null,
      city: null,
      state_prov: null,
      country: null,
    };
    const cal = toCalendarEvent(event);
    expect(cal.start).toBe('2024-03-28T00:00:00Z');
  });

  test('end is midnight UTC the day after end_date', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      key: '2024cthar',
      name: 'Hartford Regional',
      year: 2024,
      start_date: '2024-03-28',
      end_date: '2024-03-30',
      location_name: null,
      city: null,
      state_prov: null,
      country: null,
    };
    const cal = toCalendarEvent(event);
    expect(cal.end).toBe('2024-03-31T00:00:00Z');
  });

  test('null location parts are omitted', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      key: '2024test',
      name: 'Test Regional',
      year: 2024,
      start_date: '2024-04-01',
      end_date: '2024-04-03',
      location_name: null,
      city: 'Boston',
      state_prov: null,
      country: 'USA',
    };
    const cal = toCalendarEvent(event);
    expect(cal.location).toBe('Boston, USA');
  });
});

describe('groupEventsBySections', () => {
  function makeEvent(overrides: Partial<Event>): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return {
      year: 2026,
      event_type: EventType.REGIONAL,
      week: null,
      city: 'Somewhere',
      ...overrides,
    };
  }

  test('sections are chronological when district weeks are delayed past Championship', () => {
    // 2026 Israel district events were postponed to weeks 17–19, after
    // FIRST Championship. Sections must follow the calendar, not week number.
    const events = [
      makeEvent({ key: '2026week1', week: 0, start_date: '2026-02-25' }),
      makeEvent({ key: '2026week7', week: 6, start_date: '2026-04-08' }),
      makeEvent({
        key: '2026arc',
        event_type: EventType.CMP_DIVISION,
        start_date: '2026-04-22',
      }),
      makeEvent({
        key: '2026cmptx',
        event_type: EventType.CMP_FINALS,
        start_date: '2026-04-25',
      }),
      makeEvent({
        key: '2026isde1',
        event_type: EventType.DISTRICT,
        week: 16,
        start_date: '2026-05-18',
      }),
      makeEvent({
        key: '2026iscmp',
        event_type: EventType.DISTRICT_CMP,
        week: 18,
        start_date: '2026-06-01',
      }),
      makeEvent({
        key: '2026offseason',
        event_type: EventType.OFFSEASON,
        start_date: '2026-06-15',
      }),
    ];

    const groups = groupEventsBySections(events);
    expect(groups.map((group) => group.groupName)).toEqual([
      'Week 1',
      'Week 7',
      'FIRST Championship',
      'Week 17',
      'Week 19',
      'June',
    ]);
    const championship = groups.find(
      (group) => group.groupName === 'FIRST Championship',
    );
    expect(championship?.events.map((event) => event.key)).toEqual([
      '2026arc',
      '2026cmptx',
    ]);
  });

  test('typical year keeps weeks, then Championship, then FOC', () => {
    const events = [
      makeEvent({ key: '2024week1', week: 0, start_date: '2024-02-28' }),
      makeEvent({ key: '2024week6', week: 5, start_date: '2024-04-03' }),
      makeEvent({
        key: '2024cmptx',
        year: 2024,
        event_type: EventType.CMP_FINALS,
        start_date: '2024-04-17',
      }),
      makeEvent({
        key: '2024foc',
        year: 2024,
        event_type: EventType.FOC,
        start_date: '2024-09-28',
      }),
    ];

    const groups = groupEventsBySections(events);
    expect(groups.map((group) => group.groupName)).toEqual([
      'Week 1',
      'Week 6',
      'FIRST Championship',
      'FIRST Festival of Champions',
    ]);
    expect(groups.every((group) => group.isOfficial)).toBe(true);
  });

  test('2017-2020 dual championships are separate sections in date order', () => {
    const events = [
      makeEvent({
        key: '2019carv',
        year: 2019,
        event_type: EventType.CMP_DIVISION,
        city: 'Houston',
        start_date: '2019-04-17',
      }),
      makeEvent({
        key: '2019arc',
        year: 2019,
        event_type: EventType.CMP_DIVISION,
        city: 'Detroit',
        start_date: '2019-04-24',
      }),
    ];

    const groups = groupEventsBySections(events);
    expect(groups.map((group) => group.groupName)).toEqual([
      'FIRST Championship - Houston',
      'FIRST Championship - Detroit',
    ]);
  });

  test('unofficial events group by month after official sections', () => {
    const events = [
      makeEvent({
        key: '2026pre',
        event_type: EventType.PRESEASON,
        start_date: '2026-01-10',
      }),
      makeEvent({ key: '2026week2', week: 1, start_date: '2026-03-04' }),
      makeEvent({
        key: '2026off1',
        event_type: EventType.OFFSEASON,
        start_date: '2026-07-11',
      }),
      makeEvent({
        key: '2026off2',
        event_type: EventType.OFFSEASON,
        start_date: '2026-07-18',
      }),
    ];

    const groups = groupEventsBySections(events);
    expect(groups.map((group) => [group.groupName, group.isOfficial])).toEqual([
      ['Week 2', true],
      ['January', false],
      ['July', false],
    ]);
    const july = groups.find((group) => group.groupName === 'July');
    expect(july?.events).toHaveLength(2);
  });
});

describe('getEventWeekString', () => {
  test('Null year', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2024,
      week: null,
    };
    expect(getEventWeekString(event)).toEqual(null);
  });

  test('Nominal case', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2024,
      week: 0,
    };
    expect(getEventWeekString(event)).toEqual('Week 1');
  });

  test('2016 special case', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event1: Event = {
      year: 2016,
      week: 0,
    };
    expect(getEventWeekString(event1)).toEqual('Week 0.5');

    // @ts-expect-error: Don't need to fill out all the fields
    const event2: Event = {
      year: 2016,
      week: 1,
    };
    expect(getEventWeekString(event2)).toEqual('Week 1');
  });

  test('2021 special case: Participation', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2021,
      week: 0,
    };
    expect(getEventWeekString(event)).toEqual('Participation');
  });

  test('2021 special case: Innovation', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2021,
      week: 6,
    };
    expect(getEventWeekString(event)).toEqual('FIRST Innovation Challenge');
  });

  test('2021 special case: IR@H', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2021,
      week: 7,
    };
    expect(getEventWeekString(event)).toEqual(
      'INFINITE RECHARGE At Home Challenge',
    );
  });

  test('2021 special case: GDC', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2021,
      week: 8,
    };
    expect(getEventWeekString(event)).toEqual('Game Design Challenge');
  });

  test('2021 special case: Awards', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: 2021,
      week: 9,
    };
    expect(getEventWeekString(event)).toEqual('Awards');
  });
});

describe('isEventWithinDays', () => {
  test('includes current date within event range', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
    };
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-11T12:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(true);
    vi.useRealTimers();
  });

  test('allows checking days before start date', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
    };
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-09T12:00:00Z'));
    expect(isEventWithinDays(event, 1, 0)).toBe(true);
    vi.useRealTimers();
  });

  test('includes days after end date', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
    };
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-13T12:00:00Z'));
    expect(isEventWithinDays(event, 0, 1)).toBe(true);
    vi.useRealTimers();
  });

  test('includes the full last day of the event with zero days after', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
    };
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-12T18:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(true);
    vi.useRealTimers();
  });

  test('returns false when outside configured window', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
    };
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-15T12:00:00Z'));
    expect(isEventWithinDays(event, 1, 1)).toBe(false);
    vi.useRealTimers();
  });
});

describe('getCurrentWeekEvents', () => {
  test('excludes previous Sunday but includes same-week events', () => {
    // Set to Thursday April 11 at noon local time
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2024, 3, 11, 12, 0, 0));

    // Sunday April 7 — before Monday week start
    const sundayBeforeEvent = {
      start_date: '2024-04-07',
      end_date: '2024-04-07',
    } as Event;
    // Thursday April 11 — clearly within the week
    const thursdayEvent = {
      start_date: '2024-04-11',
      end_date: '2024-04-11',
    } as Event;
    // Next Wednesday April 17 — clearly after the Mon-Sun week
    const nextWeekEvent = {
      start_date: '2024-04-17',
      end_date: '2024-04-17',
    } as Event;

    const result = getCurrentWeekEvents([
      sundayBeforeEvent,
      thursdayEvent,
      nextWeekEvent,
    ]);

    expect(result).toContain(thursdayEvent);
    expect(result).not.toContain(sundayBeforeEvent);
    expect(result).not.toContain(nextWeekEvent);
    vi.useRealTimers();
  });

  test('includes ongoing events that started before the current week', () => {
    // Set to Wednesday April 10 at noon local time
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2024, 3, 10, 12, 0, 0));

    // Started last week (April 3), ends this week (April 13) — still ongoing
    const ongoingEvent = {
      start_date: '2024-04-03',
      end_date: '2024-04-13',
    } as Event;
    // Started and ended last week — fully over
    const pastEvent = {
      start_date: '2024-04-03',
      end_date: '2024-04-06',
    } as Event;

    const result = getCurrentWeekEvents([ongoingEvent, pastEvent]);

    expect(result).toContain(ongoingEvent);
    expect(result).not.toContain(pastEvent);
    vi.useRealTimers();
  });

  // Timezone bug: new Date('2024-04-08') parses as UTC midnight, but
  // closestStartMonday is at the user's current local time on Monday (e.g., noon).
  // A Monday event would have timeOffsetDays = -1 and be excluded.
  test('includes event that starts on Monday of the current week', () => {
    vi.useFakeTimers();
    // Thursday April 11, noon UTC — closestStartMonday would be April 8 at noon UTC
    vi.setSystemTime(new Date('2024-04-11T12:00:00Z'));

    const mondayEvent = {
      start_date: '2024-04-08',
      end_date: '2024-04-08',
    } as Event;

    const result = getCurrentWeekEvents([mondayEvent]);
    expect(result).toContain(mondayEvent);
    vi.useRealTimers();
  });

  // Timezone bug: for a user in UTC-5, the system time on Thursday morning UTC
  // might still be Wednesday in local time — verify PlainDate (not raw timestamp)
  // is used so we get Thursday's week, not Wednesday's.
  test('uses user local date to determine current week (UTC-5 simulation)', () => {
    vi.useFakeTimers();
    // Simulate user whose local date is Thursday April 11 (e.g., UTC-5 at noon)
    vi.spyOn(Temporal.Now, 'plainDateISO').mockReturnValue(
      Temporal.PlainDate.from('2024-04-11'),
    );

    const mondayEvent = {
      start_date: '2024-04-08',
      end_date: '2024-04-08',
    } as Event;
    const sundayPreviousWeek = {
      start_date: '2024-04-07',
      end_date: '2024-04-07',
    } as Event;

    const result = getCurrentWeekEvents([mondayEvent, sundayPreviousWeek]);
    expect(result).toContain(mondayEvent);
    expect(result).not.toContain(sundayPreviousWeek);
    vi.restoreAllMocks();
    vi.useRealTimers();
  });
});

describe('isEventWithinDays timezone handling', () => {
  // Bug: getLocalMidnightOnDate uses the USER's timezone (UTC in test env),
  // but event dates should be interpreted in the EVENT's timezone.
  // An Eastern event (UTC-4) with start_date='2024-04-10' actually starts at
  // 2024-04-10T04:00:00Z. Before the fix, it incorrectly starts at 00:00 UTC.
  test('event in Eastern timezone (UTC-4): not in window before local midnight', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
      timezone: 'America/New_York', // UTC-4 in April
    };
    vi.useFakeTimers();
    // 02:00 UTC = 22:00 Eastern on April 9 — event has NOT started in its own timezone
    vi.setSystemTime(new Date('2024-04-10T02:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(false);
    vi.useRealTimers();
  });

  test('event in Eastern timezone (UTC-4): in window after local midnight', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
      timezone: 'America/New_York', // UTC-4 in April
    };
    vi.useFakeTimers();
    // 06:00 UTC = 02:00 Eastern on April 10 — event HAS started in its own timezone
    vi.setSystemTime(new Date('2024-04-10T06:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(true);
    vi.useRealTimers();
  });

  test('event in Eastern timezone (UTC-4): still in window near end of last day', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
      timezone: 'America/New_York', // UTC-4 in April
    };
    vi.useFakeTimers();
    // 2024-04-13T02:00:00Z = April 12 22:00 Eastern — still April 12 in event tz
    vi.setSystemTime(new Date('2024-04-13T02:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(true);
    vi.useRealTimers();
  });

  test('event in Eastern timezone (UTC-4): not in window after local midnight on day after end', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-12',
      timezone: 'America/New_York', // UTC-4 in April
    };
    vi.useFakeTimers();
    // 2024-04-13T05:00:00Z = April 13 01:00 Eastern — April 13, past the event end
    vi.setSystemTime(new Date('2024-04-13T05:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(false);
    vi.useRealTimers();
  });

  test('event in Western timezone (UTC+12): in window well before UTC midnight', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      start_date: '2024-04-10',
      end_date: '2024-04-10',
      timezone: 'Pacific/Auckland', // UTC+12 in April
    };
    vi.useFakeTimers();
    // April 9 13:00 UTC = April 10 01:00 Auckland — event HAS started locally
    vi.setSystemTime(new Date('2024-04-09T13:00:00Z'));
    expect(isEventWithinDays(event, 0, 0)).toBe(true);
    vi.useRealTimers();
  });
});

describe('getCurrentWeekSeasons', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('includes the calendar year after the season rolls over', () => {
    vi.spyOn(Temporal.Now, 'plainDateISO').mockReturnValue(
      Temporal.PlainDate.from('2026-12-07'),
    );

    expect(getCurrentWeekSeasons(2027)).toEqual([2026, 2027]);
  });

  test('returns only the current season when it matches the calendar year', () => {
    vi.spyOn(Temporal.Now, 'plainDateISO').mockReturnValue(
      Temporal.PlainDate.from('2027-03-10'),
    );

    expect(getCurrentWeekSeasons(2027)).toEqual([2027]);
  });
});

describe('getCurrentWeekEvents 8am-6pm window', () => {
  // PlainDate comparison missed this: an Auckland event with start_date='2024-04-15'
  // (Monday in Auckland) starts at April 15 8am NZST = April 14 8pm UTC = April 14 4pm
  // Eastern, which IS within the user's Monday April 8 – Sunday April 14 Eastern week.
  test('includes Auckland event whose active window falls on user Sunday', () => {
    vi.useFakeTimers();
    // Thursday April 11, noon Eastern. Week = April 8–14 Eastern.
    vi.setSystemTime(new Date('2024-04-11T16:00:00Z')); // noon Eastern
    vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue('America/New_York');

    const aucklandEvent = {
      start_date: '2024-04-15', // Monday in Auckland = Sunday evening UTC
      end_date: '2024-04-15',
      timezone: 'Pacific/Auckland',
    } as Event;

    const result = getCurrentWeekEvents([aucklandEvent]);
    expect(result).toContain(aucklandEvent);
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  // An event whose 6pm end is before Monday 00:00 in the user's tz should be excluded.
  test('excludes Sunday event whose 6pm end is before user Monday midnight', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-11T16:00:00Z'));
    vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue('America/New_York');

    // Sunday April 7 in Eastern: 6pm = April 7 22:00 UTC. Week starts April 8 04:00 UTC.
    const sundayEvent = {
      start_date: '2024-04-07',
      end_date: '2024-04-07',
      timezone: 'America/New_York',
    } as Event;

    expect(getCurrentWeekEvents([sundayEvent])).not.toContain(sundayEvent);
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  // Regression: a Pacific event ending Sunday 6pm PDT = Monday 1am UTC only overlaps
  // the UTC week by 1 hour, which is under the 6-hour minimum. A UTC server must not
  // include it, or the SSR would flash those events after the week has ended.
  test('excludes Sunday Pacific event that bleeds only 1 hour into UTC Monday', () => {
    vi.useFakeTimers();
    // Wednesday April 17 2026, noon UTC — server timezone is UTC
    vi.setSystemTime(new Date('2026-04-15T12:00:00Z'));
    vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue('UTC');

    // CA state champs: ended Sunday April 12 at 6pm PDT = April 13 01:00 UTC.
    // Week starts Monday April 13 00:00 UTC — only 1 hour of overlap.
    const caStateChamps = {
      start_date: '2026-04-09',
      end_date: '2026-04-12',
      timezone: 'America/Los_Angeles',
    } as Event;

    expect(getCurrentWeekEvents([caStateChamps])).not.toContain(caStateChamps);
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  // Events without a timezone should use the Eastern fallback.
  test('uses Eastern fallback timezone when event has no timezone', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-11T16:00:00Z'));
    vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue('America/New_York');

    // An event with no timezone, starting on Tuesday April 9 — should be included.
    const noTzEvent = {
      start_date: '2024-04-09',
      end_date: '2024-04-09',
      // timezone intentionally omitted (undefined → fallback to Eastern)
    } as Event;

    expect(getCurrentWeekEvents([noTzEvent])).toContain(noTzEvent);
    vi.restoreAllMocks();
    vi.useRealTimers();
  });
});

describe('hasEventEnded', () => {
  function makeEvent(end_date: string, timezone?: string): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return { end_date, timezone };
  }

  test('returns true when end_date is in the past', () => {
    vi.useFakeTimers();
    // April 15 in both event tz and user tz — end_date April 12 is past
    vi.setSystemTime(new Date('2024-04-15T14:00:00Z'));
    expect(hasEventEnded(makeEvent('2024-04-12', 'America/New_York'))).toBe(
      true,
    );
    vi.useRealTimers();
  });

  test('returns true when end_date is today in event timezone', () => {
    vi.useFakeTimers();
    // April 12 12:00 Eastern = April 12 16:00 UTC — today in event tz is April 12
    vi.setSystemTime(new Date('2024-04-12T16:00:00Z'));
    expect(hasEventEnded(makeEvent('2024-04-12', 'America/New_York'))).toBe(
      true,
    );
    vi.useRealTimers();
  });

  test('returns false when end_date has not yet arrived in either timezone', () => {
    vi.useFakeTimers();
    // April 10 in both timezones — end_date April 12 is in the future
    vi.setSystemTime(new Date('2024-04-10T14:00:00Z'));
    expect(hasEventEnded(makeEvent('2024-04-12', 'America/New_York'))).toBe(
      false,
    );
    vi.useRealTimers();
  });

  test('returns true when end_date is today in user timezone but not yet in event timezone', () => {
    vi.useFakeTimers();
    vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue('Pacific/Auckland'); // UTC+12
    // April 12 08:00 UTC = April 12 20:00 Auckland (today=Apr12) but April 11 23:00 Hawaii (today=Apr11)
    vi.setSystemTime(new Date('2024-04-12T08:00:00Z'));
    expect(hasEventEnded(makeEvent('2024-04-12', 'Pacific/Honolulu'))).toBe(
      true,
    );
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  test('returns true when end_date is today in event timezone but not yet in user timezone', () => {
    vi.useFakeTimers();
    vi.spyOn(Temporal.Now, 'timeZoneId').mockReturnValue('Pacific/Honolulu'); // UTC-10
    // April 12 08:00 UTC = April 12 20:00 Auckland (event today=Apr12) but April 11 22:00 Hawaii (user today=Apr11)
    vi.setSystemTime(new Date('2024-04-12T08:00:00Z'));
    expect(hasEventEnded(makeEvent('2024-04-12', 'Pacific/Auckland'))).toBe(
      true,
    );
    vi.restoreAllMocks();
    vi.useRealTimers();
  });
});

describe('isAfterEventEndDate', () => {
  function makeEvent(end_date: string, timezone: string): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return { end_date, timezone };
  }

  afterEach(() => {
    vi.useRealTimers();
  });

  test('returns false on the last day of the event', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-13T03:00:00Z'));
    expect(
      isAfterEventEndDate(makeEvent('2024-04-12', 'America/New_York')),
    ).toBe(false);
  });

  test('returns true the day after the event ends in the event timezone', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-13T05:00:00Z'));
    expect(
      isAfterEventEndDate(makeEvent('2024-04-12', 'America/New_York')),
    ).toBe(true);
  });

  test('returns false for an event without dates', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    expect(isAfterEventEndDate({})).toBe(false);
  });
});

describe('isEventActive', () => {
  function makeEvent(
    start_date: string,
    end_date: string,
    timezone: string | null = 'America/New_York',
  ): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return { start_date, end_date, timezone };
  }

  // Active = any moment between midnight start_date and midnight after end_date
  // in the event's timezone, so the button stays on even for early/late sessions.

  test('returns true during midday on an event day', () => {
    vi.useFakeTimers();
    // April 11 10:00 Eastern = April 11 14:00 UTC
    vi.setSystemTime(new Date('2024-04-11T14:00:00Z'));
    expect(isEventActive(makeEvent('2024-04-10', '2024-04-12'))).toBe(true);
    vi.useRealTimers();
  });

  test('returns true in the early hours of the first event day', () => {
    vi.useFakeTimers();
    // April 10 01:00 Eastern = April 10 05:00 UTC
    vi.setSystemTime(new Date('2024-04-10T05:00:00Z'));
    expect(isEventActive(makeEvent('2024-04-10', '2024-04-12'))).toBe(true);
    vi.useRealTimers();
  });

  test('returns true late on the last event day', () => {
    vi.useFakeTimers();
    // April 12 23:00 Eastern = April 13 03:00 UTC
    vi.setSystemTime(new Date('2024-04-13T03:00:00Z'));
    expect(isEventActive(makeEvent('2024-04-10', '2024-04-12'))).toBe(true);
    vi.useRealTimers();
  });

  test('returns false the day before start_date', () => {
    vi.useFakeTimers();
    // April 9 23:55 Eastern = April 10 03:55 UTC — still April 9 in Eastern
    vi.setSystemTime(new Date('2024-04-10T03:55:00Z'));
    expect(isEventActive(makeEvent('2024-04-10', '2024-04-12'))).toBe(false);
    vi.useRealTimers();
  });

  test('returns false after midnight on day after end_date', () => {
    vi.useFakeTimers();
    // April 13 01:00 Eastern = April 13 05:00 UTC — April 13 in Eastern
    vi.setSystemTime(new Date('2024-04-13T05:00:00Z'));
    expect(isEventActive(makeEvent('2024-04-10', '2024-04-12'))).toBe(false);
    vi.useRealTimers();
  });

  test('respects event timezone — Auckland event active just after local midnight', () => {
    vi.useFakeTimers();
    // April 10 01:00 NZST (Auckland UTC+12) = April 9 13:00 UTC
    vi.setSystemTime(new Date('2024-04-09T13:00:00Z'));
    expect(
      isEventActive(makeEvent('2024-04-10', '2024-04-10', 'Pacific/Auckland')),
    ).toBe(true);
    vi.useRealTimers();
  });

  test('uses Eastern fallback when event timezone is null', () => {
    vi.useFakeTimers();
    // April 11 10:00 Eastern = April 11 14:00 UTC
    vi.setSystemTime(new Date('2024-04-11T14:00:00Z'));
    expect(isEventActive(makeEvent('2024-04-10', '2024-04-12', null))).toBe(
      true,
    );
    vi.useRealTimers();
  });
});

describe('getPublicAgendaUrl', () => {
  function makeEvent(
    event_type: EventType,
    event_code: string,
    year: number,
    parent_event_key: string | null = null,
  ): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return { event_type, event_code, year, parent_event_key };
  }

  test('regional event returns per-event agenda URL', () => {
    const event = makeEvent(EventType.REGIONAL, 'cthar', 2024);
    expect(getPublicAgendaUrl(event)).toBe(
      'https://info.firstinspires.org/hubfs/web/event/frc/2024/2024_CTHAR_Agenda.pdf',
    );
  });

  test('district event returns per-event agenda URL', () => {
    const event = makeEvent(EventType.DISTRICT, 'nyny', 2025);
    expect(getPublicAgendaUrl(event)).toBe(
      'https://info.firstinspires.org/hubfs/web/event/frc/2025/2025_NYNY_Agenda.pdf',
    );
  });

  test('district championship event returns per-event agenda URL', () => {
    const event = makeEvent(EventType.DISTRICT_CMP, 'necmp', 2024);
    expect(getPublicAgendaUrl(event)).toBe(
      'https://info.firstinspires.org/hubfs/web/event/frc/2024/2024_NECMP_Agenda.pdf',
    );
  });

  test('district championship division uses parent event code in URL', () => {
    const event = makeEvent(
      EventType.DISTRICT_CMP_DIVISION,
      'necmp1',
      2024,
      '2024necmp',
    );
    expect(getPublicAgendaUrl(event)).toBe(
      'https://info.firstinspires.org/hubfs/web/event/frc/2024/2024_NECMP_Agenda.pdf',
    );
  });

  test('district championship division falls back to own event_code when parent_event_key is null', () => {
    const event = makeEvent(EventType.DISTRICT_CMP_DIVISION, 'necmp1', 2024);
    expect(getPublicAgendaUrl(event)).toBe(
      'https://info.firstinspires.org/hubfs/web/event/frc/2024/2024_NECMP1_Agenda.pdf',
    );
  });

  test('CMP division returns shared CMP schedule URL', () => {
    const event = makeEvent(EventType.CMP_DIVISION, 'new', 2024);
    expect(getPublicAgendaUrl(event)).toBe(
      'https://www.firstinspires.org/hubfs/web/event/2024/cmp/frc/public-schedule.pdf',
    );
  });

  test('CMP finals returns shared CMP schedule URL', () => {
    const event = makeEvent(EventType.CMP_FINALS, 'cmp', 2024);
    expect(getPublicAgendaUrl(event)).toBe(
      'https://www.firstinspires.org/hubfs/web/event/2024/cmp/frc/public-schedule.pdf',
    );
  });

  test('offseason event returns null', () => {
    const event = makeEvent(EventType.OFFSEASON, 'offseason', 2024);
    expect(getPublicAgendaUrl(event)).toBeNull();
  });

  test('preseason event returns null', () => {
    const event = makeEvent(EventType.PRESEASON, 'preseason', 2024);
    expect(getPublicAgendaUrl(event)).toBeNull();
  });

  test('event_code is uppercased in the URL', () => {
    const event = makeEvent(EventType.REGIONAL, 'milwi', 2024);
    expect(getPublicAgendaUrl(event)).toContain('MILWI');
  });
});

describe('eventSsrTtlSeconds', () => {
  function makeEvent(overrides: Partial<Event>): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return {
      start_date: '2030-04-10',
      end_date: '2030-04-12',
      year: 2030,
      ...overrides,
    };
  }

  test('previous season returns the past-season TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-06-01T12:00:00Z'));
    expect(eventSsrTtlSeconds(makeEvent({ year: 2029 }))).toBe(
      EVENT_SSR_TTL_SECONDS.PAST_SEASON,
    );
    vi.useRealTimers();
  });

  test('current season, ended over a week ago returns the stable TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-25T12:00:00Z'));
    expect(eventSsrTtlSeconds(makeEvent({}))).toBe(
      EVENT_SSR_TTL_SECONDS.STABLE,
    );
    vi.useRealTimers();
  });

  test('current season, ended within a week returns the live TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-16T12:00:00Z'));
    expect(eventSsrTtlSeconds(makeEvent({}))).toBe(EVENT_SSR_TTL_SECONDS.LIVE);
    vi.useRealTimers();
  });

  test('current season, starting over three days out returns the stable TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-05T12:00:00Z'));
    expect(eventSsrTtlSeconds(makeEvent({}))).toBe(
      EVENT_SSR_TTL_SECONDS.STABLE,
    );
    vi.useRealTimers();
  });

  test('current season, starting within three days returns the live TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-08T12:00:00Z'));
    expect(eventSsrTtlSeconds(makeEvent({}))).toBe(EVENT_SSR_TTL_SECONDS.LIVE);
    vi.useRealTimers();
  });

  test('current season, in progress returns the live TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-11T12:00:00Z'));
    expect(eventSsrTtlSeconds(makeEvent({}))).toBe(EVENT_SSR_TTL_SECONDS.LIVE);
    vi.useRealTimers();
  });

  test('current season with missing dates returns the live TTL', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-11T12:00:00Z'));
    expect(
      eventSsrTtlSeconds(makeEvent({ start_date: '', end_date: '' })),
    ).toBe(EVENT_SSR_TTL_SECONDS.LIVE);
    vi.useRealTimers();
  });
});

describe('eventCacheControlHeaders', () => {
  function makeEvent(overrides: Partial<Event>): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return {
      start_date: '2030-04-10',
      end_date: '2030-04-12',
      year: 2030,
      ...overrides,
    };
  }

  test('returns no headers outside production', () => {
    expect(eventCacheControlHeaders(makeEvent({}))).toEqual({});
  });

  test('maps the event TTL onto cache-control headers in production', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2030-04-25T12:00:00Z'));
    vi.stubEnv('NODE_ENV', 'production');

    const ttl = EVENT_SSR_TTL_SECONDS.STABLE;
    expect(eventCacheControlHeaders(makeEvent({}))).toEqual({
      'Cache-Control': `public, max-age=${ttl}, stale-while-revalidate=${ttl * 2}`,
      'CDN-Cache-Control': `max-age=${ttl}`,
    });

    vi.unstubAllEnvs();
    vi.useRealTimers();
  });

  test('falls back to the live TTL when the event is missing', () => {
    vi.stubEnv('NODE_ENV', 'production');
    const ttl = EVENT_SSR_TTL_SECONDS.LIVE;
    expect(eventCacheControlHeaders(undefined)).toEqual({
      'Cache-Control': `public, max-age=${ttl}, stale-while-revalidate=${ttl * 2}`,
      'CDN-Cache-Control': `max-age=${ttl}`,
    });
    vi.unstubAllEnvs();
  });
});

describe('getEventNormalizedName', () => {
  const base = {
    year: 2026,
    city: 'Houston',
    name: 'Full Name',
    short_name: null,
  };

  test('district championship division uses the short name plus the type', () => {
    expect(
      getEventNormalizedName({
        ...base,
        event_type: EventType.DISTRICT_CMP_DIVISION,
        short_name: 'NEDC - Newsom',
        name: 'New England FIRST District Championship - Newsom Division presented by GE Aerospace',
      }),
    ).toBe('NEDC - Newsom District Championship Division');
  });

  test('does not repeat a type suffix already in the short name', () => {
    expect(
      getEventNormalizedName({
        ...base,
        event_type: EventType.REGIONAL,
        short_name: 'Silicon Valley Regional',
      }),
    ).toBe('Silicon Valley Regional');
  });

  test('championship finals are named by city from 2017', () => {
    expect(
      getEventNormalizedName({ ...base, event_type: EventType.CMP_FINALS }),
    ).toBe('Houston Championship');
    expect(
      getEventNormalizedName({
        ...base,
        year: 2016,
        event_type: EventType.CMP_FINALS,
      }),
    ).toBe('Championship');
  });

  test('offseason events use the bare short name', () => {
    expect(
      getEventNormalizedName({
        ...base,
        event_type: EventType.OFFSEASON,
        short_name: 'Chezy Champs',
      }),
    ).toBe('Chezy Champs');
  });

  test('falls back to the full name without a short name, or for FoC', () => {
    expect(
      getEventNormalizedName({ ...base, event_type: EventType.DISTRICT }),
    ).toBe('Full Name');
    expect(
      getEventNormalizedName({
        ...base,
        event_type: EventType.FOC,
        short_name: 'FoC short',
      }),
    ).toBe('Full Name');
  });
});

describe('sortEventsComparator', () => {
  function makeEvent(overrides: Partial<Event>): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return {
      start_date: '2024-03-01',
      end_date: '2024-03-03',
      event_type: EventType.REGIONAL,
      name: 'Event',
      ...overrides,
    };
  }

  test('the earlier start date sorts first', () => {
    const later = makeEvent({
      start_date: '2024-03-08',
      end_date: '2024-03-10',
    });
    const earlier = makeEvent({});

    expect(sortEventsComparator(later, earlier)).toBeGreaterThan(0);
  });

  test('with the same start, the earlier end date sorts first', () => {
    const shorter = makeEvent({ end_date: '2024-03-02' });
    const longer = makeEvent({ end_date: '2024-03-03' });

    expect(sortEventsComparator(shorter, longer)).toBeLessThan(0);
  });

  test('a district championship sorts after its divisions on the same dates', () => {
    const dcmp = makeEvent({ event_type: EventType.DISTRICT_CMP, name: 'A' });
    const division = makeEvent({
      event_type: EventType.DISTRICT_CMP_DIVISION,
      name: 'B',
    });

    expect(sortEventsComparator(dcmp, division)).toBe(1);
  });

  test('a division sorts before its district championship on the same dates', () => {
    const dcmp = makeEvent({ event_type: EventType.DISTRICT_CMP, name: 'A' });
    const division = makeEvent({
      event_type: EventType.DISTRICT_CMP_DIVISION,
      name: 'B',
    });

    expect(sortEventsComparator(division, dcmp)).toBe(-1);
  });

  test('events on the same dates of the same type sort by name', () => {
    const events = [makeEvent({ name: 'B' }), makeEvent({ name: 'A' })];

    expect(events.sort(sortEventsComparator).map((e) => e.name)).toEqual([
      'A',
      'B',
    ]);
  });

  test('a later name sorts after an earlier one', () => {
    expect(
      sortEventsComparator(makeEvent({ name: 'B' }), makeEvent({ name: 'A' })),
    ).toBe(1);
  });

  test('identical events compare equal', () => {
    expect(sortEventsComparator(makeEvent({}), makeEvent({}))).toBe(0);
  });
});

describe('sortEvents', () => {
  test('orders events chronologically', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const later: Event = {
      key: 'later',
      start_date: '2024-03-08',
      end_date: '2024-03-10',
      event_type: EventType.REGIONAL,
      name: 'Later',
    };
    // @ts-expect-error: Don't need to fill out all the fields
    const earlier: Event = {
      key: 'earlier',
      start_date: '2024-03-01',
      end_date: '2024-03-03',
      event_type: EventType.REGIONAL,
      name: 'Earlier',
    };

    expect(sortEvents([later, earlier]).map((e) => e.key)).toEqual([
      'earlier',
      'later',
    ]);
  });

  test('leaves the input array in its original order', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const later: Event = {
      key: 'later',
      start_date: '2024-04-01',
      end_date: '2024-04-03',
      event_type: EventType.REGIONAL,
      name: 'Later',
    };
    // @ts-expect-error: Don't need to fill out all the fields
    const earlier: Event = {
      key: 'earlier',
      start_date: '2024-03-01',
      end_date: '2024-03-03',
      event_type: EventType.REGIONAL,
      name: 'Earlier',
    };
    const events = [later, earlier];

    sortEvents(events);

    expect(events.map((e) => e.key)).toEqual(['later', 'earlier']);
  });
});

describe('getEventWeekString 2021 challenges', () => {
  test('unknown 2021 challenge weeks have no label', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = { year: 2021, week: 3 };

    expect(getEventWeekString(event)).toBeNull();
  });
});

describe('groupEventsBySections with several events in a week', () => {
  test('groups events from the same week together', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const first: Event = {
      key: '2026a',
      year: 2026,
      event_type: EventType.REGIONAL,
      week: 0,
      start_date: '2026-02-27',
      end_date: '2026-03-01',
    };
    // @ts-expect-error: Don't need to fill out all the fields
    const second: Event = {
      key: '2026b',
      year: 2026,
      event_type: EventType.REGIONAL,
      week: 0,
      start_date: '2026-02-28',
      end_date: '2026-03-01',
    };

    const groups = groupEventsBySections([first, second]);

    expect(
      groups.map((g) => [g.groupName, g.events.map((e) => e.key)]),
    ).toEqual([['Week 1', ['2026a', '2026b']]]);
  });
});

describe('getDivisionShortform', () => {
  test.each([
    ['Newton Division', 'New'],
    ['FIRST Championship - Archimedes Division', 'Arc'],
    ['Carver Division', 'Crv'],
  ])('%s is shortened to %s', (name, expected) => {
    expect(getDivisionShortform(name)).toBe(expected);
  });

  test('unknown divisions use their first three letters', () => {
    expect(getDivisionShortform('Unknown Division')).toBe('Unk');
  });
});

describe('events with only one date', () => {
  const onlyEnd = {
    start_date: null,
    end_date: '2024-03-03',
    timezone: 'UTC',
  } as unknown as Event;
  const onlyStart = {
    start_date: '2024-03-03',
    timezone: 'UTC',
  } as unknown as Event;
  const undated = {
    start_date: null,
    end_date: null,
    timezone: 'UTC',
  } as unknown as Event;

  afterEach(() => {
    vi.useRealTimers();
  });

  test.each([
    ['only an end date', onlyEnd],
    ['only a start date', onlyStart],
  ])('an event with %s is a one-day event on that date', (_, event) => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-03-03T12:00:00Z'));
    expect(isEventActive(event)).toBe(true);
    expect(hasEventEnded(event)).toBe(true);

    vi.setSystemTime(new Date('2024-03-04T12:00:00Z'));
    expect(isEventActive(event)).toBe(false);
    expect(isEventWithinDays(event, 0, 1)).toBe(true);

    vi.setSystemTime(new Date('2024-03-02T12:00:00Z'));
    expect(isEventActive(event)).toBe(false);
    expect(hasEventEnded(event)).toBe(false);
  });

  test('an event with no dates is never active or ended', () => {
    expect(isEventActive(undated)).toBe(false);
    expect(isEventWithinDays(undated, 365, 365)).toBe(false);
    expect(hasEventEnded(undated)).toBe(false);
    expect(getCurrentWeekEvents([undated])).toEqual([]);
  });
});

describe('isEventWithinADay', () => {
  function makeEvent(
    start: Temporal.PlainDate,
    end: Temporal.PlainDate,
  ): Event {
    // @ts-expect-error: Don't need to fill out all the fields
    return {
      start_date: start.toString(),
      end_date: end.toString(),
      timezone: 'UTC',
    };
  }

  test('is true for an event running today', () => {
    const today = Temporal.Now.plainDateISO('UTC');

    expect(
      isEventWithinADay(
        makeEvent(today.subtract({ days: 3 }), today.add({ days: 3 })),
      ),
    ).toBe(true);
  });

  test('is true on the day of a one-day event', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-20T15:00:00Z'));
    const event = makeEvent(
      Temporal.PlainDate.from('2024-04-20'),
      Temporal.PlainDate.from('2024-04-20'),
    );
    expect(isEventWithinADay(event)).toBe(true);
    vi.useRealTimers();
  });

  test('is true the day before the event starts', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2024-04-17T15:00:00Z'));
    const event = makeEvent(
      Temporal.PlainDate.from('2024-04-18'),
      Temporal.PlainDate.from('2024-04-20'),
    );
    expect(isEventWithinADay(event)).toBe(true);
    vi.useRealTimers();
  });

  test('is false for an event that ended years ago', () => {
    expect(
      isEventWithinADay(
        makeEvent(
          Temporal.PlainDate.from('2000-01-01'),
          Temporal.PlainDate.from('2000-01-03'),
        ),
      ),
    ).toBe(false);
  });
});

describe('hasEventEnded for a far future event', () => {
  test('is false when the end date is years away in every timezone', () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = { end_date: '2999-01-01', timezone: 'UTC' };

    expect(hasEventEnded(event)).toBe(false);
  });
});

describe('eventSsrTtlSeconds against the real clock', () => {
  test("last season's events get the past-season TTL", () => {
    // @ts-expect-error: Don't need to fill out all the fields
    const event: Event = {
      year: Temporal.Now.plainDateISO().year - 1,
      start_date: '2020-04-10',
      end_date: '2020-04-12',
    };

    expect(eventSsrTtlSeconds(event)).toBe(EVENT_SSR_TTL_SECONDS.PAST_SEASON);
  });
});
