import type { ComponentType, SVGProps } from 'react';

import MedicalIcon from '~icons/fa7-solid/rod-asclepius';
import MonkeyIcon from '~icons/game-icons/monkey';
import AppleIcon from '~icons/mdi/apple';
import AtomIcon from '~icons/mdi/atom';
import BarnIcon from '~icons/mdi/barn';
import BatteryIcon from '~icons/mdi/battery';
import BridgeIcon from '~icons/mdi/bridge';
import BugIcon from '~icons/mdi/bug';
import FishIcon from '~icons/mdi/fish';
import BeakerIcon from '~icons/mdi/flask';
import MemoryIcon from '~icons/mdi/memory';
import PiIcon from '~icons/mdi/pi';
import NuclearIcon from '~icons/mdi/radioactive';
import RocketIcon from '~icons/mdi/rocket';
import TelescopeIcon from '~icons/mdi/telescope';
import TrophyIcon from '~icons/mdi/trophy';

import { type Event, EventType } from '~/api/tba/read';

type IconComponent = ComponentType<SVGProps<SVGSVGElement>>;

// Each icon nods to the division's namesake. Divisions rotate by year, so a
// division with no entry here simply gets no icon.
const DIVISION_ICONS: Record<string, IconComponent> = {
  Archimedes: PiIcon,
  Carson: FishIcon,
  Carver: BarnIcon,
  Curie: NuclearIcon,
  Daly: BeakerIcon,
  Darwin: MonkeyIcon,
  Einstein: AtomIcon,
  Galileo: TelescopeIcon,
  Hopper: BugIcon,
  Johnson: RocketIcon,
  Milstein: MedicalIcon,
  Newton: AppleIcon,
  Roebling: BridgeIcon,
  Tesla: BatteryIcon,
  Turing: MemoryIcon,
};

/**
 * The icon for a FIRST Championship division or its finals, or undefined for
 * any other event.
 */
export function getDivisionIcon(
  event: Pick<Event, 'event_type' | 'name'>,
): IconComponent | undefined {
  if (
    event.event_type !== EventType.CMP_DIVISION &&
    event.event_type !== EventType.CMP_FINALS
  ) {
    return undefined;
  }
  const divisionName = Object.keys(DIVISION_ICONS).find((name) =>
    event.name.includes(name),
  );
  if (divisionName) {
    return DIVISION_ICONS[divisionName];
  }
  // Finals not named Einstein (the pre-Einstein national championships, 2020,
  // 2021 and the 2027 parent event) still get a trophy. An unmatched division
  // gets nothing, so a new division name shows up as a gap.
  return event.event_type === EventType.CMP_FINALS ? TrophyIcon : undefined;
}
