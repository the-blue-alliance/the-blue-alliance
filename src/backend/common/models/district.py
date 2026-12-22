import re
from typing import cast, Dict, List, Optional, Set

from google.appengine.ext import ndb
from pyre_extensions import safe_cast

from backend.common.consts.district_advancements import (
    FIRST_MANUAL_DISTRICT_ADVANCEMENT_COUNTS,
)
from backend.common.consts.renamed_districts import RenamedDistricts
from backend.common.models.cached_model import CachedModel
from backend.common.models.district_advancement import (
    AdvancementCounts,
    ApiDistrictRankingTeamData,
    DistrictAdvancement,
    DistrictAdvancementCutoffs,
)
from backend.common.models.district_ranking import DistrictRanking
from backend.common.models.keys import DistrictAbbreviation, DistrictKey, TeamKey, Year
from backend.common.models.webcast import WebcastChannel


class District(CachedModel):
    """
    One instance of a district in a year. Here, we store info about a district and in-season data
    (like district rankings)
    """

    year: Year = ndb.IntegerProperty(required=True)
    abbreviation = ndb.StringProperty(required=True)
    # This is what we'll show on the TBA site
    display_name = ndb.StringProperty()
    # These names are in the event's name as returned by FRC Elasticsearch
    elasticsearch_name = ndb.StringProperty()

    # District rankings as calculated by TBA
    rankings: List[DistrictRanking] = safe_cast(
        List[DistrictRanking], ndb.JsonProperty()
    )
    # Last complete FIRST rankings fetch, used only to order otherwise tied teams.
    first_rankings: Optional[Dict[TeamKey, ApiDistrictRankingTeamData]] = cast(
        Optional[Dict[TeamKey, ApiDistrictRankingTeamData]],
        ndb.JsonProperty(compressed=True),
    )
    # Dict of team key -> advancement data
    advancement: DistrictAdvancement = safe_cast(
        DistrictAdvancement, ndb.JsonProperty()
    )

    advancement_cutoffs: Optional[DistrictAdvancementCutoffs] = cast(
        Optional[DistrictAdvancementCutoffs], ndb.JsonProperty()
    )

    # other changes from FIRST to correct errors
    adjustments: Dict[TeamKey, int] = ndb.JsonProperty()

    webcast_channels: List[WebcastChannel] = safe_cast(
        List[WebcastChannel], ndb.JsonProperty(repeated=True)
    )

    # Whether the district uses FIRST's official webcast unit (aka, webcasts
    # are managed by FIRST and published in advance). Districts that do not
    # use the official unit may need TBA to discover webcasts from YouTube.
    # None means unset (FRC API updates won't overwrite an admin-configured value).
    uses_official_webcast_unit: Optional[bool] = ndb.BooleanProperty()

    created = ndb.DateTimeProperty(auto_now_add=True, indexed=False)
    updated = ndb.DateTimeProperty(auto_now=True, indexed=False)

    _mutable_attrs: Set[str] = {
        "adjustments",
        "advancement",
        "advancement_cutoffs",
        "display_name",
        "elasticsearch_name",
        "first_rankings",
        "rankings",
        "uses_official_webcast_unit",
    }

    # webcast_channels is TBA-admin-managed: only overwrite when incoming list is non-empty,
    # so FRC API updates (which produce an empty list) don't wipe admin-set channels.
    _list_attrs: Set[str] = {
        "webcast_channels",
    }

    def __init__(self, *args, **kw):
        # store set of affected references referenced keys for cache clearing
        # keys must be model properties
        self._affected_references = {
            "key": set(),
            "year": set(),
            "abbreviation": set(),
        }
        super(District, self).__init__(*args, **kw)

    @property
    def key_name(self) -> DistrictKey:
        return "{}{}".format(self.year, self.abbreviation)

    @property
    def render_name(self) -> str:
        return self.display_name if self.display_name else self.abbreviation.upper()

    @property
    def official_advancement_counts(self) -> AdvancementCounts:
        # Returns the advancement counts as specified in the FIRST manual for the district
        # If the district/year is not found, returns 0 for both dcmp and cmp

        canonical_code = RenamedDistricts.get_canonical_code(self.abbreviation)
        return FIRST_MANUAL_DISTRICT_ADVANCEMENT_COUNTS.get(self.year, {}).get(
            canonical_code, AdvancementCounts(dcmp=0, cmp=0)
        )

    @classmethod
    def validate_key_name(self, district_key: str) -> bool:
        key_name_regex = re.compile(r"^[1-9]\d{3}[a-z]+[0-9]?$")
        match = re.match(key_name_regex, district_key)
        return True if match else False

    @classmethod
    def render_key_name(
        cls, year: Year, district_abbrev: DistrictAbbreviation
    ) -> DistrictKey:
        # Like 2016ne or 2016fim
        return f"{year}{district_abbrev.lower()}"
