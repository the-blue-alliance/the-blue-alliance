import {
  getDistrictAdvancement,
  getDistrictAwards,
  getDistrictEvents,
  getDistrictHistory,
  getDistrictRankings,
  getDistrictTeamsKeys,
  getDistrictsByYear,
  getEvent,
  getEventAlliances,
  getEventAwards,
  getEventCoprs,
  getEventDistrictPoints,
  getEventMatches,
  getEventMedia,
  getEventNexusInfo,
  getEventOprs,
  getEventPlayoffAdvancement,
  getEventPracticeMatches,
  getEventRankings,
  getEventSimple,
  getEventTeamMedia,
  getEventTeams,
  getEventTeamsStatuses,
  getEventsByYear,
  getInsightsV2Year,
  getInsightsV2YearCategory,
  getMatch,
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
  getTeamsSimple,
} from '~/api/tba/read';

import { type MockTba, TbaStatus } from '../fixtures';

const pages: Record<string, (mockTba: MockTba) => Promise<void>> = {
  '/event/2007cmp': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2007cmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2007cmp' } });
    await mockTba(getEvent, { path: { event_key: '2007cmp' } });
    await mockTba(getEventAwards, { path: { event_key: '2007cmp' } });
    await mockTba(getEventOprs, { path: { event_key: '2007cmp' } });
    await mockTba(getEventRankings, { path: { event_key: '2007cmp' } });
    await mockTba(getEventTeams, { path: { event_key: '2007cmp' } });
    await mockTba(getEventMedia, { path: { event_key: '2007cmp' } });
    await mockTba(getEventSimple, { path: { event_key: '2007arc' } });
    await mockTba(getEventSimple, { path: { event_key: '2007cur' } });
    await mockTba(getEventSimple, { path: { event_key: '2007gal' } });
    await mockTba(getEventSimple, { path: { event_key: '2007new' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2007cmp' } });
  },
  '/event/2015rismi': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2015rismi' } });
    await mockTba(getEventAlliances, { path: { event_key: '2015rismi' } });
    await mockTba(getEvent, { path: { event_key: '2015rismi' } });
    await mockTba(getEventPlayoffAdvancement, {
      path: { event_key: '2015rismi' },
    });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2015rismi' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2015rismi' } });
    await mockTba(getEventRankings, { path: { event_key: '2015rismi' } });
    await mockTba(getEventTeams, { path: { event_key: '2015rismi' } });
    await mockTba(getEventMedia, { path: { event_key: '2015rismi' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2015rismi' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2015rismi' } });
  },
  '/event/2016casd': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2016casd' } });
    await mockTba(getEventAlliances, { path: { event_key: '2016casd' } });
    await mockTba(getEvent, { path: { event_key: '2016casd' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2016casd' } });
    await mockTba(getEventAwards, { path: { event_key: '2016casd' } });
    await mockTba(getEventRankings, { path: { event_key: '2016casd' } });
    await mockTba(getEventTeams, { path: { event_key: '2016casd' } });
    await mockTba(getEventMedia, { path: { event_key: '2016casd' } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2016casd' },
    });
    await mockTba(
      getRegionalAdvancement,
      { path: { year: 2016 } },
      new TbaStatus(404),
    );
    await mockTba(getEventNexusInfo, { path: { event_key: '2016casd' } });
  },
  '/event/2017casj': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2017casj' } });
    await mockTba(getEventAlliances, { path: { event_key: '2017casj' } });
    await mockTba(getEvent, { path: { event_key: '2017casj' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2017casj' } });
    await mockTba(getEventAwards, { path: { event_key: '2017casj' } });
    await mockTba(getEventRankings, { path: { event_key: '2017casj' } });
    await mockTba(getEventTeams, { path: { event_key: '2017casj' } });
    await mockTba(getEventMedia, { path: { event_key: '2017casj' } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2017casj' },
    });
    await mockTba(
      getRegionalAdvancement,
      { path: { year: 2017 } },
      new TbaStatus(404),
    );
    await mockTba(getEventNexusInfo, { path: { event_key: '2017casj' } });
    await mockTba(getEventTeamMedia, { path: { event_key: '2017casj' } });
    await mockTba(getEventTeamsStatuses, { path: { event_key: '2017casj' } });
  },
  '/event/2018nhmm': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2018nhmm' } });
    await mockTba(getEventAlliances, { path: { event_key: '2018nhmm' } });
    await mockTba(getEvent, { path: { event_key: '2018nhmm' } });
    await mockTba(getEventAwards, { path: { event_key: '2018nhmm' } });
    await mockTba(getEventRankings, { path: { event_key: '2018nhmm' } });
    await mockTba(getEventTeams, { path: { event_key: '2018nhmm' } });
    await mockTba(getEventMedia, { path: { event_key: '2018nhmm' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2018nhmm' } });
  },
  '/event/2019cmptx': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2019cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2019cmptx' } });
    await mockTba(getEvent, { path: { event_key: '2019cmptx' } });
    await mockTba(getEventPlayoffAdvancement, {
      path: { event_key: '2019cmptx' },
    });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2019cmptx' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2019cmptx' } });
    await mockTba(getEventRankings, { path: { event_key: '2019cmptx' } });
    await mockTba(getEventTeams, { path: { event_key: '2019cmptx' } });
    await mockTba(getEventMedia, { path: { event_key: '2019cmptx' } });
    await mockTba(getEventSimple, { path: { event_key: '2019carv' } });
    await mockTba(getEventSimple, { path: { event_key: '2019gal' } });
    await mockTba(getEventSimple, { path: { event_key: '2019hop' } });
    await mockTba(getEventSimple, { path: { event_key: '2019new' } });
    await mockTba(getEventSimple, { path: { event_key: '2019roe' } });
    await mockTba(getEventSimple, { path: { event_key: '2019tur' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2019cmptx' } });
  },
  '/event/2020casj': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2020casj' } });
    await mockTba(getEventAlliances, { path: { event_key: '2020casj' } });
    await mockTba(getEvent, { path: { event_key: '2020casj' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2020casj' } });
    await mockTba(getEventAwards, { path: { event_key: '2020casj' } });
    await mockTba(getEventRankings, { path: { event_key: '2020casj' } });
    await mockTba(getEventTeams, { path: { event_key: '2020casj' } });
    await mockTba(getEventTeamMedia, { path: { event_key: '2020casj' } });
    await mockTba(getEventMedia, { path: { event_key: '2020casj' } });
    await mockTba(getEventTeamsStatuses, { path: { event_key: '2020casj' } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2020casj' },
    });
    await mockTba(
      getRegionalAdvancement,
      { path: { year: 2020 } },
      new TbaStatus(404),
    );
    await mockTba(getEventNexusInfo, { path: { event_key: '2020casj' } });
  },
  '/event/2023cmptx': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2023cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2023cmptx' } });
    await mockTba(getEvent, { path: { event_key: '2023cmptx' } });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2023cmptx' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2023cmptx' } });
    await mockTba(getEventRankings, { path: { event_key: '2023cmptx' } });
    await mockTba(getEventTeams, { path: { event_key: '2023cmptx' } });
    await mockTba(getEventMedia, { path: { event_key: '2023cmptx' } });
    await mockTba(getEventSimple, { path: { event_key: '2023arc' } });
    await mockTba(getEventSimple, { path: { event_key: '2023cur' } });
    await mockTba(getEventSimple, { path: { event_key: '2023dal' } });
    await mockTba(getEventSimple, { path: { event_key: '2023gal' } });
    await mockTba(getEventSimple, { path: { event_key: '2023hop' } });
    await mockTba(getEventSimple, { path: { event_key: '2023joh' } });
    await mockTba(getEventSimple, { path: { event_key: '2023mil' } });
    await mockTba(getEventSimple, { path: { event_key: '2023new' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2023cmptx' } });
  },
  '/event/2023micmp': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2023micmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2023micmp' } });
    await mockTba(getEvent, { path: { event_key: '2023micmp' } });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2023micmp' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2023micmp' } });
    await mockTba(getEventRankings, { path: { event_key: '2023micmp' } });
    await mockTba(getEventTeams, { path: { event_key: '2023micmp' } });
    await mockTba(getEventMedia, { path: { event_key: '2023micmp' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2023micmp' } });
    await mockTba(getEventSimple, { path: { event_key: '2023micmp1' } });
    await mockTba(getEventSimple, { path: { event_key: '2023micmp2' } });
    await mockTba(getEventSimple, { path: { event_key: '2023micmp3' } });
    await mockTba(getEventSimple, { path: { event_key: '2023micmp4' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2023micmp' } });
  },
  '/event/2024casj': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2024casj' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024casj' } });
    await mockTba(getEvent, { path: { event_key: '2024casj' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2024casj' } });
    await mockTba(getEventAwards, { path: { event_key: '2024casj' } });
    await mockTba(getEventRankings, { path: { event_key: '2024casj' } });
    await mockTba(getEventTeams, { path: { event_key: '2024casj' } });
    await mockTba(getEventMedia, { path: { event_key: '2024casj' } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2024casj' },
    });
    await mockTba(
      getRegionalAdvancement,
      { path: { year: 2024 } },
      new TbaStatus(404),
    );
    await mockTba(getEventNexusInfo, { path: { event_key: '2024casj' } });
  },
  '/event/2024cc': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2024cc' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024cc' } });
    await mockTba(getEvent, { path: { event_key: '2024cc' } });
    await mockTba(getEventAwards, { path: { event_key: '2024cc' } });
    await mockTba(getEventRankings, { path: { event_key: '2024cc' } });
    await mockTba(getEventTeams, { path: { event_key: '2024cc' } });
    await mockTba(getEventMedia, { path: { event_key: '2024cc' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2024cc' } });
  },
  '/event/2024mawor': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2024mawor' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mawor' } });
    await mockTba(getEvent, { path: { event_key: '2024mawor' } });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2024mawor' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2024mawor' } });
    await mockTba(getEventRankings, { path: { event_key: '2024mawor' } });
    await mockTba(getEventTeams, { path: { event_key: '2024mawor' } });
    await mockTba(getEventMedia, { path: { event_key: '2024mawor' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2024mawor' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2024mawor' } });
  },
  '/event/2024mil': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2024mil' } });
    await mockTba(getEventAlliances, { path: { event_key: '2024mil' } });
    await mockTba(getEvent, { path: { event_key: '2024mil' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2024mil' } });
    await mockTba(getEventAwards, { path: { event_key: '2024mil' } });
    await mockTba(getEventRankings, { path: { event_key: '2024mil' } });
    await mockTba(getEventTeams, { path: { event_key: '2024mil' } });
    await mockTba(getEventMedia, { path: { event_key: '2024mil' } });
    await mockTba(getEvent, { path: { event_key: '2024cmptx' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2024mil' } });
    await mockTba(getEventSimple, { path: { event_key: '2024arc' } });
    await mockTba(getEventSimple, { path: { event_key: '2024cur' } });
    await mockTba(getEventSimple, { path: { event_key: '2024dal' } });
    await mockTba(getEventSimple, { path: { event_key: '2024gal' } });
    await mockTba(getEventSimple, { path: { event_key: '2024hop' } });
    await mockTba(getEventSimple, { path: { event_key: '2024joh' } });
    await mockTba(getEventSimple, { path: { event_key: '2024new' } });
    await mockTba(getInsightsV2YearCategory, {
      path: { year: 2024, category: 'game_stats' },
    });
    await mockTba(getEventCoprs, { path: { event_key: '2024mil' } });
    await mockTba(getEventTeamMedia, { path: { event_key: '2024mil' } });
    await mockTba(getEventTeamsStatuses, { path: { event_key: '2024mil' } });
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
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc604' } });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc604', year: 2024 },
    });
    await mockTba(getTeam, { path: { team_key: 'frc604' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc604' } });
    await mockTba(getTeam, { path: { team_key: 'frc9636' } });
    await mockTba(getTeamDistricts, { path: { team_key: 'frc9636' } });
    await mockTba(getTeamSocialMedia, { path: { team_key: 'frc9636' } });
    await mockTba(getTeamYearsParticipated, { path: { team_key: 'frc9636' } });
    await mockTba(getTeamMediaByYear, {
      path: { team_key: 'frc9636', year: 2024 },
    });
    await mockTba(getTeamMatchesByYear, {
      path: { team_key: 'frc9636', year: 2024 },
    });
    await mockTba(getTeamAwardsByYear, {
      path: { team_key: 'frc9636', year: 2024 },
    });
    await mockTba(getTeamEventsByYear, {
      path: { team_key: 'frc9636', year: 2024 },
    });
    await mockTba(getTeamEventsStatusesByYear, {
      path: { team_key: 'frc9636', year: 2024 },
    });
  },
  '/event/2025camb': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2025camb' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025camb' } });
    await mockTba(getEvent, { path: { event_key: '2025camb' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2025camb' } });
    await mockTba(getEventAwards, { path: { event_key: '2025camb' } });
    await mockTba(getEventRankings, { path: { event_key: '2025camb' } });
    await mockTba(getEventTeams, { path: { event_key: '2025camb' } });
    await mockTba(getEventMedia, { path: { event_key: '2025camb' } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2025camb' },
    });
    await mockTba(getRegionalAdvancement, { path: { year: 2025 } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2025camb' } });
  },
  '/event/2026miliv': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2026miliv' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026miliv' } });
    await mockTba(getEvent, { path: { event_key: '2026miliv' } });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2026miliv' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2026miliv' } });
    await mockTba(getEventRankings, { path: { event_key: '2026miliv' } });
    await mockTba(getEventTeams, { path: { event_key: '2026miliv' } });
    await mockTba(getEventMedia, { path: { event_key: '2026miliv' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026miliv' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2026miliv' } });
    await mockTba(getEventTeamMedia, { path: { event_key: '2026miliv' } });
    await mockTba(getEventTeamsStatuses, { path: { event_key: '2026miliv' } });
  },
  '/event/2026necmp': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2026necmp' } });
    await mockTba(getEvent, { path: { event_key: '2026necmp' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp' } });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2026necmp' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2026necmp' } });
    await mockTba(getEventRankings, { path: { event_key: '2026necmp' } });
    await mockTba(getEventTeams, { path: { event_key: '2026necmp' } });
    await mockTba(getEventMedia, { path: { event_key: '2026necmp' } });
    await mockTba(getEventDistrictPoints, { path: { event_key: '2026necmp' } });
    await mockTba(getEventSimple, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventSimple, { path: { event_key: '2026necmp2' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2026necmp' } });
  },
  '/event/2026necmp1': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026necmp1' } });
    await mockTba(getEvent, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventPracticeMatches, {
      path: { event_key: '2026necmp1' },
    });
    await mockTba(getEventAwards, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventRankings, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventTeams, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventMedia, { path: { event_key: '2026necmp1' } });
    await mockTba(getEvent, { path: { event_key: '2026necmp' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventDistrictPoints, {
      path: { event_key: '2026necmp1' },
    });
    await mockTba(getEventTeamMedia, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventTeamsStatuses, { path: { event_key: '2026necmp1' } });
    await mockTba(getEventSimple, { path: { event_key: '2026necmp2' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2026necmp2' } });
    await mockTba(getEventTeamsStatuses, { path: { event_key: '2026necmp2' } });
  },
  '/event/2026new': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2026new' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026new' } });
    await mockTba(getEvent, { path: { event_key: '2026new' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2026new' } });
    await mockTba(getEventAwards, { path: { event_key: '2026new' } });
    await mockTba(getEventRankings, { path: { event_key: '2026new' } });
    await mockTba(getEventTeams, { path: { event_key: '2026new' } });
    await mockTba(getEventMedia, { path: { event_key: '2026new' } });
    await mockTba(getEvent, { path: { event_key: '2026cmptx' } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2026new' } });
    await mockTba(getInsightsV2YearCategory, {
      path: { year: 2026, category: 'game_stats' },
    });
    await mockTba(getEventCoprs, { path: { event_key: '2026new' } });
    await mockTba(getEventSimple, { path: { event_key: '2026arc' } });
    await mockTba(getEventSimple, { path: { event_key: '2026cur' } });
    await mockTba(getEventSimple, { path: { event_key: '2026dal' } });
    await mockTba(getEventSimple, { path: { event_key: '2026gal' } });
    await mockTba(getEventSimple, { path: { event_key: '2026hop' } });
    await mockTba(getEventSimple, { path: { event_key: '2026joh' } });
    await mockTba(getEventSimple, { path: { event_key: '2026mil' } });
  },
  '/event/2026nysu': async (mockTba) => {
    await mockTba(getEventMatches, { path: { event_key: '2026nysu' } });
    await mockTba(getEventAlliances, { path: { event_key: '2026nysu' } });
    await mockTba(getEvent, { path: { event_key: '2026nysu' } });
    await mockTba(getEventPracticeMatches, { path: { event_key: '2026nysu' } });
    await mockTba(getEventAwards, { path: { event_key: '2026nysu' } });
    await mockTba(getEventRankings, { path: { event_key: '2026nysu' } });
    await mockTba(getEventTeams, { path: { event_key: '2026nysu' } });
    await mockTba(getEventMedia, { path: { event_key: '2026nysu' } });
    await mockTba(getRegionalChampsPoolPoints, {
      path: { event_key: '2026nysu' },
    });
    await mockTba(getRegionalAdvancement, { path: { year: 2026 } });
    await mockTba(getEventNexusInfo, { path: { event_key: '2026nysu' } });
  },
  '/events': async (mockTba) => {
    await mockTba(getEventsByYear, { path: { year: 2027 } });
    await mockTba(getDistrictsByYear, { path: { year: 2027 } });
  },
  '/events/2024': async (mockTba) => {
    await mockTba(getEventsByYear, { path: { year: 2024 } });
    await mockTba(getDistrictsByYear, { path: { year: 2024 } });
    await mockTba(getEventsByYear, { path: { year: 2027 } });
    await mockTba(getDistrictsByYear, { path: { year: 2027 } });
  },
  '/events/2025': async (mockTba) => {
    await mockTba(getDistrictsByYear, { path: { year: 2025 } });
    await mockTba(getEventsByYear, { path: { year: 2025 } });
    await mockTba(getEventMatches, { path: { event_key: '2025cmptx' } });
    await mockTba(getEventAlliances, { path: { event_key: '2025cmptx' } });
    await mockTba(getEventTeams, { path: { event_key: '2025cmptx' } });
    await mockTba(getEvent, { path: { event_key: '2025cmptx' } });
    await mockTba(getRegionalRankings, { path: { year: 2025 } });
    await mockTba(getRegionalAdvancement, { path: { year: 2025 } });
  },
  '/events/pnw': async (mockTba) => {
    await mockTba(getDistrictHistory, {
      path: { district_abbreviation: 'pnw' },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2027pnw' } });
    await mockTba(getDistrictTeamsKeys, { path: { district_key: '2027pnw' } });
    await mockTba(getDistrictEvents, { path: { district_key: '2027pnw' } });
    await mockTba(getDistrictAwards, { path: { district_key: '2027pnw' } });
    await mockTba(getDistrictAdvancement, {
      path: { district_key: '2027pnw' },
    });
  },
  '/events/pnw/2024': async (mockTba) => {
    await mockTba(getDistrictHistory, {
      path: { district_abbreviation: 'pnw' },
    });
    await mockTba(getDistrictRankings, { path: { district_key: '2024pnw' } });
    await mockTba(getDistrictTeamsKeys, { path: { district_key: '2024pnw' } });
    await mockTba(getDistrictEvents, { path: { district_key: '2024pnw' } });
    await mockTba(getDistrictAwards, { path: { district_key: '2024pnw' } });
    await mockTba(getDistrictAdvancement, {
      path: { district_key: '2024pnw' },
    });
  },
  '/events/regional': async (mockTba) => {
    await mockTba(getRegionalRankings, { path: { year: 2027 } });
    await mockTba(getRegionalAdvancement, { path: { year: 2027 } });
    await mockTba(getEventsByYear, { path: { year: 2027 } });
    await mockTba(getRegionalRankings, { path: { year: 2026 } });
    await mockTba(getRegionalAdvancement, { path: { year: 2026 } });
    await mockTba(getEventsByYear, { path: { year: 2026 } });
  },
  '/events/regional/2024': async () => {},
  '/events/regional/2025': async (mockTba) => {
    await mockTba(getRegionalRankings, { path: { year: 2025 } });
    await mockTba(getRegionalAdvancement, { path: { year: 2025 } });
    await mockTba(getEventsByYear, { path: { year: 2025 } });
  },
  '/insights/2026': async (mockTba) => {
    await mockTba(getInsightsV2Year, { path: { year: 2026 } });
    await mockTba(getEventsByYear, { path: { year: 2026 } });
  },
  '/match/2024mil_f1m2': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } });
    await mockTba(getMatch, { path: { match_key: '2024mil_f1m2' } });
  },
  '/match/2026cmptx_f1m1': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2026cmptx' } });
    await mockTba(getMatch, { path: { match_key: '2026cmptx_f1m1' } });
  },
  '/match/2026nysu_pm5': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2026nysu' } });
    await mockTba(getMatch, { path: { match_key: '2026nysu_pm5' } });
  },
  '/suggest/event/media?event_key=2026necmp': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2026necmp' } });
    await mockTba(getEventMedia, { path: { event_key: '2026necmp' } });
  },
  '/suggest/event/video?event_key=2024mil': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } });
  },
  '/suggest/match/video?match_key=2024mil_f1m2': async (mockTba) => {
    await mockTba(getEvent, { path: { event_key: '2024mil' } });
    await mockTba(getMatch, { path: { match_key: '2024mil_f1m2' } });
  },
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
  '/teams': async (mockTba) => {
    await mockTba(getTeamsSimple, { path: { page_num: 0 } });
    await mockTba(getTeamsSimple, { path: { page_num: 1 } });
  },
  '/teams/2': async (mockTba) => {
    await mockTba(getTeamsSimple, { path: { page_num: 2 } });
    await mockTba(getTeamsSimple, { path: { page_num: 3 } });
  },
  '/webcasts': async (mockTba) => {
    await mockTba(getEventsByYear, { path: { year: 2027 } });
  },
};

export async function mockPage(mockTba: MockTba, route: string) {
  const mock = pages[route];
  if (!mock) {
    throw new Error(`No mocks for ${route} in tests/mocks/pages.ts`);
  }
  await mock(mockTba);
}
