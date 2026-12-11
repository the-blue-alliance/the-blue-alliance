import csv
import re
from datetime import datetime
from io import BytesIO, StringIO

import pytest
from google.appengine.ext import testbed
from werkzeug.test import Client

from backend.common.helpers.deferred import run_from_task
from backend.common.models.account import Account
from backend.common.models.team import Team
from backend.common.models.team_admin_access import TeamAdminAccess


def test_add_team_media_mod_deferred(
    login_gae_admin,
    web_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
) -> None:
    resp = web_client.post(
        "/admin/media/modcodes/add",
        data={
            "year": 2023,
            "auth_codes_csv": "254,abc123\n255,def456",
        },
    )
    assert resp.status_code == 302

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="admin")
    assert len(tasks) == 1
    run_from_task(tasks[0])

    access1 = TeamAdminAccess.get_by_id("frc254_2023")
    assert access1 is not None
    assert access1.team_number == 254
    assert access1.year == 2023
    assert access1.access_code == "abc123"
    assert access1.expiration == datetime(2023, 7, 1)

    access2 = TeamAdminAccess.get_by_id("frc255_2023")
    assert access2 is not None
    assert access2.team_number == 255
    assert access2.year == 2023
    assert access2.access_code == "def456"
    assert access2.expiration == datetime(2023, 7, 1)


def test_generate_and_upload_team_media_mod_codes_in_batches(
    login_gae_admin,
    web_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
) -> None:
    generated = web_client.post(
        "/admin/media/modcodes/generate", data={"year": 2027, "max_team_number": 1001}
    )
    assert generated.status_code == 200
    assert generated.mimetype == "text/csv"
    assert generated.headers["Content-Disposition"] == (
        'attachment; filename="team-mod-codes-2027.csv"'
    )
    assert generated.headers["Cache-Control"] == "no-store"
    rows = list(csv.reader(StringIO(generated.get_data(as_text=True))))
    assert rows[0] == ["team_number", "code"]
    assert [int(team) for team, _ in rows[1:]] == list(range(1, 1002))
    assert all(re.fullmatch(r"[a-zA-Z0-9]{15}", code) for _, code in rows[1:])
    assert TeamAdminAccess.query().count() == 0
    assert not taskqueue_stub.get_filtered_tasks(queue_names="admin")

    resp = web_client.post(
        "/admin/media/modcodes/add",
        data={
            "year": 2027,
            "auth_codes_file": (BytesIO(b"\xef\xbb\xbf" + generated.data), "codes.csv"),
        },
    )
    assert resp.status_code == 302
    assert resp.location.endswith("/admin/media/modcodes/list/2027")
    assert TeamAdminAccess.query().count() == 0

    tasks = taskqueue_stub.get_filtered_tasks(queue_names="admin")
    assert len(tasks) == 3
    batch_sizes = []
    previous_total = 0
    for task in tasks:
        run_from_task(task)
        total = TeamAdminAccess.query().count()
        batch_sizes.append(total - previous_total)
        previous_total = total
    assert sorted(batch_sizes) == [1, 500, 500]

    modcodes = TeamAdminAccess.query().fetch()
    assert {str(access.team_number): access.access_code for access in modcodes} == dict(
        rows[1:]
    )
    assert all(access.expiration == datetime(2027, 7, 1) for access in modcodes)
    assert len(taskqueue_stub.get_filtered_tasks(queue_names="admin")) == 3


@pytest.mark.parametrize("last_row", ["bad,row,extra", "1,duplicate"])
def test_upload_rejects_bad_rows_before_queueing(
    login_gae_admin,
    web_client: Client,
    taskqueue_stub: testbed.taskqueue_stub.TaskQueueServiceStub,
    last_row: str,
) -> None:
    rows = ["team_number,code", *(f"{team},code" for team in range(1, 501)), last_row]
    resp = web_client.post(
        "/admin/media/modcodes/add",
        data={
            "year": 2027,
            "auth_codes_file": (BytesIO("\n".join(rows).encode()), "codes.csv"),
        },
    )
    assert resp.status_code == 400
    assert not taskqueue_stub.get_filtered_tasks(queue_names="admin")


def test_generate_form_shows_highest_team_number(
    login_gae_admin, web_client: Client
) -> None:
    Team(id="frc254", team_number=254).put()
    Team(id="frc11000", team_number=11000).put()
    resp = web_client.get("/admin/media/modcodes/generate?year=2027")
    assert resp.status_code == 200
    assert b"Current highest team number is 11000." in resp.data
    assert b'name="max_team_number" type="number" min="1" value="11000"' in resp.data
    assert b'value="2027"' in resp.data


def test_generate_form_with_no_teams(login_gae_admin, web_client: Client) -> None:
    resp = web_client.get("/admin/media/modcodes/generate")
    assert resp.status_code == 200
    assert b"No teams are registered in the database." in resp.data


@pytest.mark.parametrize(
    "year,max_team_number", [(0, 1), (10000, 1), (2027, 0), (2027, "a")]
)
def test_generate_rejects_invalid_input(
    login_gae_admin, web_client: Client, year: int, max_team_number: int | str
) -> None:
    resp = web_client.post(
        "/admin/media/modcodes/generate",
        data={"year": year, "max_team_number": max_team_number},
    )
    assert resp.status_code == 400


def test_edit_team_media_mod_doest_exist(login_gae_admin, web_client: Client) -> None:
    resp = web_client.get("/admin/media/modcodes/edit/254/2023")
    assert resp.status_code == 404


def test_edit_team_media_mod(login_gae_admin, web_client: Client) -> None:
    account = Account(email="foo@bar.com")
    modcode = TeamAdminAccess(
        id="frc254_2023",
        team_number=254,
        year=2023,
        access_code="abc123",
        expiration=datetime(2023, 7, 1),
    )

    account_key = account.put()
    modcode.put()

    resp = web_client.get("/admin/media/modcodes/edit/254/2023")
    assert resp.status_code == 200

    new_access = "def456"
    new_expiration = "2023-08-01"
    new_email = "foo@bar.com"

    resp = web_client.post(
        "/admin/media/modcodes/edit/254/2023",
        data={
            "access_code": new_access,
            "expiration": new_expiration,
            "account_email": new_email,
        },
    )
    assert resp.status_code == 302

    access = TeamAdminAccess.get_by_id("frc254_2023")
    assert access is not None
    assert access.team_number == 254
    assert access.year == 2023
    assert access.access_code == "def456"
    assert access.expiration == datetime(2023, 8, 1)
    assert access.account == account_key


def test_team_media_mod_list_default_year(login_gae_admin, web_client: Client) -> None:
    TeamAdminAccess(
        id=f"frc254_{datetime.now().year}",
        team_number=254,
        year=datetime.now().year,
        access_code="abc123",
        expiration=datetime(2023, 7, 1),
    ).put()
    resp = web_client.get("/admin/media/modcodes/list")
    assert resp.status_code == 200
    assert b"abc123" in resp.data
    assert b'href="/admin/media/modcodes/generate?' in resp.data
    assert b'href="/admin/media/modcodes/add?' in resp.data


def test_team_media_mod_list_last_page(login_gae_admin, web_client: Client) -> None:
    TeamAdminAccess(
        id="frc10254_2023",
        team_number=10254,
        year=2023,
        access_code="xyz789",
        expiration=datetime(2023, 7, 1),
    ).put()
    resp = web_client.get("/admin/media/modcodes/list/2023/10")
    assert resp.status_code == 200
    assert b"xyz789" in resp.data


def test_team_media_mod_add(login_gae_admin, web_client: Client) -> None:
    resp = web_client.get("/admin/media/modcodes/add")
    assert resp.status_code == 200
    assert b'enctype="multipart/form-data"' in resp.data
    assert b'name="auth_codes_file"' in resp.data


def test_edit_team_media_mod_with_account(login_gae_admin, web_client: Client) -> None:
    account_key = Account(email="linked@example.com").put()
    TeamAdminAccess(
        id="frc254_2023",
        team_number=254,
        year=2023,
        access_code="abc123",
        expiration=datetime(2023, 7, 1),
        account=account_key,
    ).put()

    resp = web_client.get("/admin/media/modcodes/edit/254/2023")
    assert resp.status_code == 200
    assert b"linked@example.com" in resp.data


def test_edit_team_media_mod_post_doesnt_exist(
    login_gae_admin, web_client: Client
) -> None:
    resp = web_client.post(
        "/admin/media/modcodes/edit/254/2023",
        data={"access_code": "x", "expiration": "2023-08-01"},
    )
    assert resp.status_code == 404
