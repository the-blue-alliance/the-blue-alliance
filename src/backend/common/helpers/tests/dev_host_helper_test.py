from unittest.mock import patch

import pytest
from flask import Flask

from backend.common.helpers.dev_host_helper import dev_request_hostname


def test_dev_request_hostname_outside_request_context() -> None:
    assert dev_request_hostname() == "localhost"


def test_dev_request_hostname_falls_back_on_malformed_host_url() -> None:
    app = Flask(__name__)
    with app.test_request_context("/"):
        with patch(
            "backend.common.helpers.dev_host_helper.urlparse",
            side_effect=ValueError("invalid IPv6 URL"),
        ):
            assert dev_request_hostname() == "localhost"


@pytest.mark.parametrize(
    "base_url, expected",
    [
        ("http://localhost:8080", "localhost"),
        ("http://127.0.0.1:8080", "127.0.0.1"),
        ("http://192.0.2.10:8080", "192.0.2.10"),
        ("http://192.0.2.10", "192.0.2.10"),
        ("http://tba-vm.local:8080", "tba-vm.local"),
        ("http://[::1]:8080", "[::1]"),
        ("http://[2001:db8::1]:8080", "[2001:db8::1]"),
    ],
)
def test_dev_request_hostname_in_request_context(base_url: str, expected: str) -> None:
    app = Flask(__name__)
    with app.test_request_context("/", base_url=base_url):
        assert dev_request_hostname() == expected
