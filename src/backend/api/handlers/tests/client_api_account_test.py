from unittest.mock import Mock, patch

import pytest
from firebase_admin import app_check
from google.appengine.ext import ndb
from pyre_extensions import none_throws
from werkzeug.test import Client, TestResponse

from backend.common import auth
from backend.common.consts.model_type import ModelType
from backend.common.helpers.account_deletion import AccountDeletionHelper
from backend.common.models.account import Account
from backend.common.models.favorite import Favorite

EMAIL = "test@tba.com"
FIREBASE_UID = "firebase-uid"


@pytest.fixture
def account_key(ndb_stub) -> ndb.Key:
    return Account(id="account-id", email=EMAIL, registered=True).put()


@pytest.fixture
def favorite_key(account_key: ndb.Key) -> ndb.Key:
    return Favorite(
        parent=account_key,
        user_id=str(account_key.id()),
        model_type=ModelType.TEAM,
        model_key="frc1124",
    ).put()


@pytest.fixture
def mock_app_check(monkeypatch: pytest.MonkeyPatch) -> Mock:
    mock = Mock(return_value={"app_id": "1:123:ios:abc"})
    monkeypatch.setattr(app_check, "verify_token", mock)
    return mock


@pytest.fixture
def mock_delete_user(monkeypatch: pytest.MonkeyPatch) -> Mock:
    mock = Mock()
    monkeypatch.setattr(auth, "_delete_user", mock)
    return mock


def delete_account(
    api_client: Client,
    sign_in_provider: str = "google.com",
    app_check_token: str | None = "app-check",
) -> TestResponse:
    headers = {"Authorization": "Bearer id-token"}
    if app_check_token is not None:
        headers["X-Firebase-AppCheck"] = app_check_token
    claims = {
        "uid": FIREBASE_UID,
        "email": EMAIL,
        "firebase": {"sign_in_provider": sign_in_provider},
    }
    with patch.object(auth, "_verify_id_token", return_value=claims):
        return api_client.post(
            "/clientapi/tbaClient/v9/account/delete", headers=headers
        )


@pytest.mark.parametrize("sign_in_provider", ["google.com", "apple.com"])
def test_deletes_tba_data_and_sign_in(
    api_client: Client,
    account_key: ndb.Key,
    favorite_key: ndb.Key,
    mock_app_check: Mock,
    mock_delete_user: Mock,
    sign_in_provider: str,
) -> None:
    resp = delete_account(api_client, sign_in_provider=sign_in_provider)

    assert resp.status_code == 200
    assert none_throws(resp.json)["code"] == 200
    assert account_key.get() is None
    assert favorite_key.get() is None
    mock_delete_user.assert_called_once_with(FIREBASE_UID)


def test_requires_app_check_token(
    api_client: Client,
    account_key: ndb.Key,
    mock_app_check: Mock,
    mock_delete_user: Mock,
) -> None:
    resp = delete_account(api_client, app_check_token=None)

    assert none_throws(resp.json)["code"] == 403
    assert account_key.get() is not None
    mock_delete_user.assert_not_called()


def test_rejects_invalid_app_check_token(
    api_client: Client,
    account_key: ndb.Key,
    mock_app_check: Mock,
    mock_delete_user: Mock,
) -> None:
    mock_app_check.side_effect = ValueError("expired")

    resp = delete_account(api_client)

    assert none_throws(resp.json)["code"] == 403
    assert account_key.get() is not None
    mock_delete_user.assert_not_called()


def test_requires_sign_in(
    api_client: Client, mock_app_check: Mock, mock_delete_user: Mock
) -> None:
    resp = api_client.post(
        "/clientapi/tbaClient/v9/account/delete",
        headers={"X-Firebase-AppCheck": "app-check"},
    )

    assert none_throws(resp.json)["code"] == 401
    mock_delete_user.assert_not_called()


def test_rejects_other_sign_in_providers(
    api_client: Client,
    account_key: ndb.Key,
    mock_app_check: Mock,
    mock_delete_user: Mock,
) -> None:
    resp = delete_account(api_client, sign_in_provider="password")

    assert none_throws(resp.json)["code"] == 403
    assert account_key.get() is not None
    mock_delete_user.assert_not_called()


def test_keeps_sign_in_when_tba_deletion_fails(
    api_client: Client,
    account_key: ndb.Key,
    mock_app_check: Mock,
    mock_delete_user: Mock,
) -> None:
    with patch.object(
        AccountDeletionHelper, "delete_account", side_effect=RuntimeError
    ):
        assert delete_account(api_client).status_code == 500

    mock_delete_user.assert_not_called()


def test_can_retry_when_sign_in_deletion_fails(
    api_client: Client,
    account_key: ndb.Key,
    mock_app_check: Mock,
    mock_delete_user: Mock,
) -> None:
    mock_delete_user.side_effect = [Exception("unavailable"), None]

    assert delete_account(api_client).status_code == 500

    resp = delete_account(api_client)
    assert resp.status_code == 200
    assert none_throws(resp.json)["code"] == 200
    assert Account.query(Account.email == EMAIL).count() == 0
