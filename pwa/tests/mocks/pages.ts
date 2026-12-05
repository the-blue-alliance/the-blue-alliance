import {
  getDistrictRankings,
  getEventAlliances,
  getEventAwards,
  getEventDistrictPoints,
  getEventMatches,
  getRegionalAdvancement,
  getRegionalChampsPoolPoints,
  getRegionalRankings,
  getTeam,
  getTeamAwards,
  getTeamAwardsByYear,
  getTeamDistricts,
  getTeamEventStatus,
  getTeamEvents,
  getTeamEventsByYear,
  getTeamEventsStatusesByYear,
  getTeamHistory,
  getTeamMatchesByYear,
  getTeamMediaByYear,
  getTeamSocialMedia,
  getTeamYearsParticipated,
} from '~/api/tba/read';

import type { MockTba } from '../fixtures';

const pages: Record<string, (mockTba: MockTba) => Promise<void>> = {
  '/team/1002/2017': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc1002', year: 2017 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc1002', year: 2017 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc1002', year: 2017 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc1002' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc1002', year: 2017 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc1002' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc1002' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc1002', year: 2027 },
    });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc1002' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc1002', year: 2017 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2017pch' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2017gagai' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2017gacol' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2017gacmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2017gagai' } });
    await mockTba(getEventAlliances, { path: { event_key: '2017gacol' } });
    await mockTba(getEventAlliances, { path: { event_key: '2017gacmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2017roe' } });
    await mockTba(getEventAlliances, { path: { event_key: '2017gagr' } });
  },
  '/team/11175/2026': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc11175', year: 2026 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc11175', year: 2026 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc11175', year: 2026 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc11175' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc11175', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc11175' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc11175' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc11175' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc11175', year: 2026 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2026ne' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026nhbed' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026vtbur' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2026necmp1' },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhbed' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026vtbur' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026bc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026ctsou' } });
  },
  '/team/1768/2026': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc1768', year: 2026 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc1768', year: 2026 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc1768', year: 2026 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc1768' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc1768', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc1768' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc1768' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc1768' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc1768', year: 2026 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2026ne' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026mabil' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026rikin' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026mawor' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2026necmp1' },
    });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026necmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026week0' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026mabil' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026rikin' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026mawor' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026gal' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026bc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026bc2' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026iri' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026matb' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhrr' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhalt' } });
  },
  '/team/254/2024': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc254', year: 2024 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc254', year: 2024 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc254', year: 2024 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc254' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc254', year: 2024 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc254' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc254' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc254' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc254', year: 2024 },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2024cada' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cabe' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024new' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024sunshow' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mttd' } });
    await mockTba(getEventMatches, { path: { event_key: '2024mttd' } });
    await mockTba(getEventAwards, { path: { event_key: '2024mttd' } });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9993', event_key: '2024mttd' },
    });
  },
  '/team/254/2026': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc254', year: 2026 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc254', year: 2026 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc254', year: 2026 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc254' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc254', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc254' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc254' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc254' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc254', year: 2026 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2026ca' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026casnv' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026caclv' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2026cancmp' },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2026casnv' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026caclv' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026cancmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026cur' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026cc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026catt' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026mttd' } });
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc254', year: 2025 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc254', year: 2025 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc254', year: 2025 },
    });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc254', year: 2025 },
    });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc254', year: 2025 },
    });
    await mockTba(getRegionalRankings, { path: { year: 2025 } });
    await mockTba(getRegionalAdvancement, { path: { year: 2025 } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2025cada' },
    });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2025cabe' },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2025cada' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025cabe' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025mil' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025cc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025mttd' } });
    await mockTba(getEventMatches, { path: { event_key: '2025mttd' } });
    await mockTba(getEventAwards, { path: { event_key: '2025mttd' } });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9994', event_key: '2025mttd' },
    });
  },
  '/team/2713/2024': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc2713', year: 2024 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc2713', year: 2024 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc2713', year: 2024 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc2713' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc2713', year: 2024 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc2713' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc2713' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc2713' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc2713', year: 2024 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2024ne' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2024mabri' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2024mabos' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2024necmp2' },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2024week0' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mabri' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mabos' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024necmp2' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mil' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024bc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mesh' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024matb' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024nhalt' } });
  },
  '/team/3467/2026': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc3467', year: 2026 },
    });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc3467' } });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc3467', year: 2026 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc3467', year: 2026 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc3467' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc3467', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc3467' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc3467' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc3467', year: 2026 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2026ne' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026mabil' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026nhbed' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026mawor' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2026necmp2' },
    });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026necmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026mabil' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhbed' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026mawor' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp2' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026hop' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026bc2' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhgc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhmm' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhrr' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nhalt' } });
    await mockTba(getEventMatches, { path: { event_key: '2026bc2' } });
    await mockTba(getEventMatches, { path: { event_key: '2026nhmm' } });
    await mockTba(getEventMatches, { path: { event_key: '2026nhrr' } });
    await mockTba(getEventMatches, { path: { event_key: '2026nhalt' } });
    await mockTba(getEventAwards, { path: { event_key: '2026bc2' } });
    await mockTba(getEventAwards, { path: { event_key: '2026nhmm' } });
    await mockTba(getEventAwards, { path: { event_key: '2026nhrr' } });
    await mockTba(getEventAwards, { path: { event_key: '2026nhalt' } });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9997', event_key: '2026bc2' },
    });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9997', event_key: '2026nhmm' },
    });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9997', event_key: '2026nhrr' },
    });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9997', event_key: '2026nhalt' },
    });
  },
  '/team/4946/2026': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc4946', year: 2026 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc4946', year: 2026 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc4946', year: 2026 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc4946' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc4946', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc4946' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc4946' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc4946' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc4946', year: 2026 },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2026ont' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026onosh' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026onwat' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2026oncmp2' },
    });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026oncmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026onosh' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026onwat' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026oncmp2' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026oncmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026joh' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026onham1' } });
  },
  '/team/604/2015': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc604', year: 2015 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2015 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc604', year: 2015 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc604', year: 2015 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc604' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc604', year: 2027 },
    });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc604' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc604', year: 2015 },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2015cama' } });
    await mockTba(getEventAlliances, { path: { event_key: '2015casj' } });
    await mockTba(getEventAlliances, { path: { event_key: '2015gal' } });
    await mockTba(getEventAlliances, { path: { event_key: '2015cc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2015mttd' } });
  },
  '/team/604/2024': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc604' } });
    await mockTba(getTeam, { path: { team_key: 'frc604' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc604' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2024casj' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cada' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024camb' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mil' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024sunshow' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cc' } });
  },
  '/team/604/2025': async (mockTba) => {
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc604', year: 2025 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2025 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc604', year: 2025 },
    });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc604', year: 2025 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc604' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc604' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc604' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc604', year: 2025 },
    });
    await mockTba(getRegionalRankings, { path: { year: 2025 } });
    await mockTba(getRegionalAdvancement, { path: { year: 2025 } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2025camb' },
    });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2025capt' },
    });
    await mockTba(getEventAlliances, { path: { event_key: '2025camb' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025capt' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025arc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025sunshow' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025cc' } });
    await mockTba(getEventMatches, { path: { event_key: '2025sunshow' } });
    await mockTba(getEventAwards, { path: { event_key: '2025sunshow' } });
    await mockTba(getTeamEventStatus, {
      path: { team_key: 'frc9999', event_key: '2025sunshow' },
    });
  },
  '/team/604/history': async (mockTba) => {
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc604' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc604', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc604' } });
    await mockTba(getTeamHistory, { path: { team_key: 'frc604' } });
  },
  '/team/604/stats': async (mockTba) => {
    await mockTba(getTeamAwards, { path: { team_key: 'frc604' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc604', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc604' } });
    await mockTba(getTeamEvents, { path: { team_key: 'frc604' } });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2001 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2002 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2003 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2005 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2006 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2007 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2008 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2009 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2010 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2011 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2012 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2013 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2014 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2015 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2016 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2017 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2018 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2019 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2020 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2021 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2022 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2023 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2025 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2026 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc604', year: 2027 },
    });
  },
  '/team/6324/history': async (mockTba) => {
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc6324' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc6324' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc6324', year: 2026 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc6324' } });
    await mockTba(getTeamHistory, { path: { team_key: 'frc6324' } });
  },
};

export async function mockPage(mockTba: MockTba, route: string) {
  const mock = pages[route];
  if (!mock) {
    throw new Error(`No mocks for ${route} in tests/mocks/pages.ts`);
  }
  await mock(mockTba);
}
