import datetime
from unittest.mock import ANY, Mock, patch

from firebase_admin import app_check, auth
from flask import Flask, g, session

import backend.common.auth as backend_auth
from backend.common.auth import (
    _decoded_claims,
    _user_context_processor,
    create_session_cookie,
    current_user,
    delete_user,
    is_signed_in_session,
    revoke_session_cookie,
    verify_app_check_token,
    verify_id_token,
)
from backend.common.models.user import User


def test_validate_id_token() -> None:
    with patch.object(auth, "verify_id_token") as mock_verify_id_token:
        mock_verify_id_token.return_value = {}
        decoded_token = verify_id_token("abc123")
        assert decoded_token == {}


def test_expired_id_token() -> None:
    with patch.object(auth, "verify_id_token") as mock_verify_id_token:
        mock_verify_id_token.side_effect = auth.ExpiredIdTokenError(
            "expired token", None
        )
        decoded_token = verify_id_token("abc123")
        assert decoded_token is None


def test_verify_app_check_token() -> None:
    with patch.object(app_check, "verify_token") as mock_verify_token:
        mock_verify_token.return_value = {"app_id": "1:123:ios:abc"}
        assert verify_app_check_token("abc123") == {"app_id": "1:123:ios:abc"}

    mock_verify_token.assert_called_once_with("abc123", app=ANY)


def test_invalid_app_check_token() -> None:
    with patch.object(app_check, "verify_token", side_effect=ValueError("expired")):
        assert verify_app_check_token("abc123") is None


def test_create_session_cookie(secret_app: Flask) -> None:
    id_token = "abc"
    expires_in = datetime.timedelta(seconds=1)

    with secret_app.test_request_context("/"):
        assert session.get("session") is None
        assert not session.permanent

        with patch.object(auth, "create_session_cookie") as mock_create_session_cookie:
            create_session_cookie(id_token, expires_in)
        mock_create_session_cookie.assert_called_with(
            "abc", expires_in=expires_in, app=ANY
        )

        assert session["session"] is not None
        assert session.permanent


def test_revoke_session_cookie_no_claims(secret_app: Flask) -> None:
    with secret_app.test_request_context("/"):
        session["session"] = "abc"

        with (
            patch.object(backend_auth, "_decoded_claims", return_value=None),
            patch.object(auth, "revoke_refresh_tokens") as mock_revoke_refresh_tokens,
        ):
            revoke_session_cookie()
        mock_revoke_refresh_tokens.assert_not_called()

        assert session.get("session") is None


def test_revoke_session_cookie(secret_app: Flask) -> None:
    sub = "sub"

    with secret_app.test_request_context("/"):
        session["session"] = "abc"

        with (
            patch.object(backend_auth, "_decoded_claims", return_value={"sub": sub}),
            patch.object(auth, "revoke_refresh_tokens") as mock_revoke_refresh_tokens,
        ):
            revoke_session_cookie()
        mock_revoke_refresh_tokens.assert_called_with(sub, app=ANY)

        assert session.get("session") is None


def test_decoded_claims_no_session(secret_app: Flask) -> None:
    with secret_app.test_request_context("/"):
        assert session.get("session") is None
        assert _decoded_claims() is None


def test_decoded_claims_throw_error(secret_app: Flask) -> None:
    with secret_app.test_request_context("/"):
        session["session"] = "abc"

        error_mock = Mock()
        error_mock.side_effect = auth.InvalidSessionCookieError(
            message="Some error here"
        )

        with patch.object(
            auth, "verify_session_cookie", error_mock
        ) as mock_verify_session_cookie:
            assert _decoded_claims() is None
        mock_verify_session_cookie.assert_called_once()
        # Invalid cookies are dropped so the user reads as signed out
        assert "session" not in session
        assert g.get(backend_auth.SESSION_AUTH_CHANGED) is True


def test_decoded_claims_transient_error_keeps_session(secret_app: Flask) -> None:
    with secret_app.test_request_context("/"):
        session["session"] = "abc"

        with patch.object(
            auth,
            "verify_session_cookie",
            side_effect=auth.CertificateFetchError("", None),
        ):
            assert _decoded_claims() is None
        assert session["session"] == "abc"
        assert g.get(backend_auth.SESSION_AUTH_CHANGED) is None


def test_is_signed_in_session(secret_app: Flask) -> None:
    with secret_app.test_request_context("/"):
        assert is_signed_in_session() is False
        session["session"] = "abc"
        assert is_signed_in_session() is True


def test_decoded_claims(secret_app: Flask) -> None:
    with secret_app.test_request_context("/"):
        session["session"] = "abc"

        mock_decoded_claims = {"email": "zach@thebluealliance.com"}

        with patch.object(
            auth, "verify_session_cookie", return_value=mock_decoded_claims
        ) as mock_verify_session_cookie:
            decoded_claims = _decoded_claims()
        mock_verify_session_cookie.assert_called_once()
        assert mock_decoded_claims == decoded_claims


def test_current_user_no_claims() -> None:
    with patch.object(backend_auth, "_decoded_claims", return_value=None):
        user = current_user()
    assert user is None


def test_current_user() -> None:
    with patch.object(backend_auth, "_decoded_claims", return_value={"abc": "abc"}):
        user = current_user()
    assert user is not None


def test_delete_user() -> None:
    with patch.object(auth, "delete_user") as mock_delete_user:
        delete_user("test_uid")

    mock_delete_user.assert_called_once_with("test_uid", app=ANY)


def test_user_context_processor_no_claims() -> None:
    with patch.object(backend_auth, "_decoded_claims", return_value=None):
        user_context = _user_context_processor()
    assert user_context == {"user": None}


def test_user_context_processor() -> None:
    with patch.object(backend_auth, "_decoded_claims", return_value={"abc": "abc"}):
        user_context = _user_context_processor()
    assert isinstance(user_context["user"], User)
