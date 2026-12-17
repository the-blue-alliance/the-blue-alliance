import { describe, expect, test } from 'vitest';

import { EventType } from '~/api/tba/read';
import { getDivisionIcon } from '~/lib/divisionIcons';

const DIVISION_NAMES = [
  'Archimedes',
  'Carson',
  'Carver',
  'Curie',
  'Daly',
  'Darwin',
  'Galileo',
  'Hopper',
  'Johnson',
  'Milstein',
  'Newton',
  'Roebling',
  'Tesla',
  'Turing',
];

describe('getDivisionIcon', () => {
  test.each(DIVISION_NAMES)('gives the %s division an icon', (name) => {
    expect(
      getDivisionIcon({
        event_type: EventType.CMP_DIVISION,
        name: `FIRST Championship - ${name} Division`,
      }),
    ).toBeDefined();
  });

  test('gives every division and Einstein a different icon', () => {
    const icons = [...DIVISION_NAMES, 'Einstein'].map((name) =>
      getDivisionIcon({
        event_type:
          name === 'Einstein' ? EventType.CMP_FINALS : EventType.CMP_DIVISION,
        name,
      }),
    );
    expect(new Set(icons).size).toBe(15);
  });

  test('gives a finals event with no known name the same trophy every time', () => {
    const nationals = getDivisionIcon({
      event_type: EventType.CMP_FINALS,
      name: 'National Championship',
    });
    const parent = getDivisionIcon({
      event_type: EventType.CMP_FINALS,
      name: 'FIRST Championship - FIRST Robotics Competition',
    });
    expect(nationals).toBe(parent);
  });

  test('gives a finals event with no known name a different icon than Einstein', () => {
    const einstein = getDivisionIcon({
      event_type: EventType.CMP_FINALS,
      name: 'Einstein Field',
    });
    const nationals = getDivisionIcon({
      event_type: EventType.CMP_FINALS,
      name: 'National Championship',
    });
    expect(nationals).not.toBe(einstein);
  });

  test('gives a division with an unrecognized name no icon', () => {
    expect(
      getDivisionIcon({
        event_type: EventType.CMP_DIVISION,
        name: 'FIRST Championship - Unknown Division',
      }),
    ).toBeUndefined();
  });

  test.each([
    ['a regional', EventType.REGIONAL],
    ['a district event', EventType.DISTRICT],
    ['a district championship', EventType.DISTRICT_CMP],
    ['a district championship division', EventType.DISTRICT_CMP_DIVISION],
  ])('gives %s no icon even when its name is a division name', (_, type) => {
    expect(
      getDivisionIcon({ event_type: type, name: 'Newton Division' }),
    ).toBeUndefined();
  });
});
