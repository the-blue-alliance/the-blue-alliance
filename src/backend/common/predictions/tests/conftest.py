import pytest


@pytest.fixture(autouse=True)
def auto_add_ndb_and_gcs_stubs(
    ndb_stub, gcs_stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "testbed-test")
