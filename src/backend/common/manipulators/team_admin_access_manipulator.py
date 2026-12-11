from collections.abc import Iterable
from datetime import datetime

from google.appengine.ext import ndb

from backend.common.models.keys import TeamNumber, Year
from backend.common.models.team_admin_access import TeamAdminAccess


def put_team_admin_codes(year: Year, codes: Iterable[tuple[TeamNumber, str]]) -> None:
    expiration = datetime(year=year, month=7, day=1)
    ndb.put_multi(
        [
            TeamAdminAccess(
                id=TeamAdminAccess.render_key_name(team_number, year),
                team_number=team_number,
                year=year,
                access_code=code,
                expiration=expiration,
            )
            for team_number, code in codes
        ]
    )
