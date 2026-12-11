import csv
import itertools
import secrets
import string
from collections.abc import Iterator
from datetime import datetime
from io import StringIO, TextIOWrapper
from typing import List, Optional, TextIO

from flask import abort, redirect, request, Response, url_for
from pyre_extensions import none_throws
from werkzeug.wrappers import Response as WerkzeugResponse

from backend.common.helpers.deferred import defer_safe
from backend.common.manipulators.team_admin_access_manipulator import (
    put_team_admin_codes,
)
from backend.common.models.account import Account
from backend.common.models.keys import TeamNumber, Year
from backend.common.models.team_admin_access import TeamAdminAccess
from backend.common.queries.team_query import get_highest_team_number
from backend.web.profiled_render import render_template

CSV_HEADER = ("team_number", "code")
CSV_BATCH_SIZE = 500
CODE_ALPHABET = string.ascii_letters + string.digits
MAX_TEAM_NUMBER = (1 << 63) - 1


def team_media_mod_list(year: Optional[Year] = None, page_num: int = 0):
    MAX_PAGE = 10
    PAGE_SIZE = 1000

    if year is None:
        year = datetime.now().year

    if page_num < MAX_PAGE:
        start = PAGE_SIZE * page_num
        end = start + PAGE_SIZE
        auth_codes = (
            TeamAdminAccess.query(
                TeamAdminAccess.year == year,
                TeamAdminAccess.team_number >= start,
                TeamAdminAccess.team_number < end,
            )
            .order(TeamAdminAccess.team_number)
            .fetch()
        )
    else:
        start = PAGE_SIZE * MAX_PAGE
        auth_codes = (
            TeamAdminAccess.query(TeamAdminAccess.team_number >= start)
            .order(TeamAdminAccess.team_number)
            .fetch()
        )

    page_labels = []
    for page in range(MAX_PAGE):
        if page == 0:
            page_labels.append("1-999")
        else:
            page_labels.append("{}'s".format(1000 * page))
    page_labels.append("{}+".format(1000 * MAX_PAGE))

    template_values = {
        "year": year,
        "auth_codes": auth_codes,
        "page_labels": page_labels,
    }

    return render_template("admin/team_media_mod_list.html", template_values)


def team_media_mod_add():
    return render_template(
        "admin/team_media_mod_add.html",
        {"year": request.args.get("year", datetime.now().year, type=int)},
    )


def team_media_mod_generate() -> str:
    return render_template(
        "admin/team_media_mod_generate.html",
        {
            "year": request.args.get("year", datetime.now().year, type=int),
            "highest_team_number": get_highest_team_number(),
        },
    )


def _form_year() -> Year:
    year = request.form.get("year", type=int)
    if year is None or not datetime.min.year <= year <= datetime.max.year:
        abort(400, description="Enter a valid year.")
    return year


def _generate_mod_code_csv(max_team_number: TeamNumber) -> Iterator[str]:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(CSV_HEADER)
    for team_numbers in itertools.batched(
        range(1, max_team_number + 1), CSV_BATCH_SIZE
    ):
        for team_number in team_numbers:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(15))
            writer.writerow((team_number, code))
        yield output.getvalue()
        output.seek(0)
        output.truncate()


def team_media_mod_generate_post() -> Response:
    year = _form_year()
    max_team_number = request.form.get("max_team_number", type=int)
    if max_team_number is None or not 1 <= max_team_number <= MAX_TEAM_NUMBER:
        abort(400, description="Enter a valid positive maximum team number.")
    return Response(
        _generate_mod_code_csv(max_team_number),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="team-mod-codes-{year}.csv"',
            "Cache-Control": "no-store",
        },
    )


# Deferred tasks queued before bulk imports may still reference these functions.
def team_media_add_single(year: Year, csv_row: List[str]) -> None:
    team_media_add_group(year, [csv_row])


def team_media_add_group(year: Year, csv_rows: List[List[str]]) -> None:
    put_team_admin_codes(year, {int(row[0]): row[1] for row in csv_rows}.items())


def _read_mod_code_csv(csv_file: TextIO) -> Iterator[tuple[TeamNumber, str]]:
    reader = csv.reader(csv_file, strict=True)
    rows = (row for row in reader if row and any(value.strip() for value in row))
    for index, row in enumerate(rows):
        if index == 0 and tuple(value.strip().lower() for value in row) in (
            CSV_HEADER,
            ("team_number", "auth_code"),
        ):
            continue
        if len(row) != 2:
            raise ValueError(f"CSV line {reader.line_num} must have two columns.")
        team, code = row
        try:
            team_number = int(team)
        except ValueError:
            team_number = 0
        if not 1 <= team_number <= MAX_TEAM_NUMBER:
            raise ValueError(f"CSV line {reader.line_num} has an invalid team number.")
        if not code.strip() or len(code.encode("utf-8")) > 1500:
            raise ValueError(f"CSV line {reader.line_num} has an invalid code.")
        yield team_number, code


def team_media_mod_add_post() -> WerkzeugResponse:
    year = _form_year()
    upload = request.files.get("auth_codes_file")
    pasted_csv = request.form.get("auth_codes_csv", "").strip("\ufeff")
    if upload and pasted_csv.strip():
        abort(400, description="Choose a CSV file or paste CSV rows.")
    csv_file = (
        TextIOWrapper(upload.stream, encoding="utf-8-sig", newline="")
        if upload
        else StringIO(pasted_csv, newline="")
    )

    with csv_file:
        # Validate the whole file before queueing any writes. Re-read it in batches
        # so only the team numbers and one batch of codes are held in memory.
        seen_teams: set[TeamNumber] = set()
        try:
            for team_number, _ in _read_mod_code_csv(csv_file):
                if team_number in seen_teams:
                    raise ValueError(f"Team {team_number} appears more than once.")
                seen_teams.add(team_number)
        except UnicodeError:
            abort(400, description="The CSV file must use UTF-8 encoding.")
        except csv.Error:
            abort(400, description="The CSV file could not be parsed.")
        except ValueError as error:
            abort(400, description=str(error))
        if not seen_teams:
            abort(400, description="Provide at least one team and code to import.")

        csv_file.seek(0)
        for batch in itertools.batched(_read_mod_code_csv(csv_file), CSV_BATCH_SIZE):
            defer_safe(put_team_admin_codes, year, batch, _queue="admin")

    return redirect(url_for("admin.team_media_mod_list", year=year))


def team_media_mod_edit(year: Year, team_number: TeamNumber):
    access = TeamAdminAccess.query(
        TeamAdminAccess.year == year, TeamAdminAccess.team_number == team_number
    ).fetch(1)

    if not access:
        abort(404)

    access = access[0]
    account_email = None
    if access.account:
        account = access.account.get()
        account_email = account.email

    template_values = {
        "access": access,
        "account_email": account_email,
    }

    return render_template("admin/team_media_mod_edit.html", template_values)


def team_media_mod_edit_post(year: Year, team_number: TeamNumber):
    access = TeamAdminAccess.query(
        TeamAdminAccess.year == year, TeamAdminAccess.team_number == team_number
    ).fetch()

    if not access:
        abort(404)

    access = access[0]
    access_code = request.form.get("access_code")
    expiration = request.form.get("expiration")
    account_email = request.form.get("account_email")

    account = None
    if account_email:
        accounts = Account.query(Account.email == account_email).fetch(1)
        if accounts:
            account = accounts[0]

    access.access_code = access_code
    access.expiration = datetime.strptime(none_throws(expiration), "%Y-%m-%d")
    access.account = account.key if account else None
    access.put()

    return redirect(
        url_for("admin.team_media_mod_edit", team_number=team_number, year=year)
    )
