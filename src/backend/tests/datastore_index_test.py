import pytest
from google.appengine.api.datastore_errors import NeedIndexError
from google.appengine.ext import ndb, testbed

from backend.common.models.match import Match


class IndexTestModel(ndb.Model):
    """A kind that never appears in index.yaml."""

    number = ndb.IntegerProperty()
    name = ndb.StringProperty()


def _unindexed_query() -> ndb.Query:
    return IndexTestModel.query(IndexTestModel.number == 1, IndexTestModel.name > "a")


def test_unindexed_query_raises() -> None:
    with pytest.raises(NeedIndexError):
        _unindexed_query().fetch()


def test_unindexed_query_raises_with_gcs_stub(gcs_stub) -> None:
    with pytest.raises(NeedIndexError):
        _unindexed_query().fetch()


def test_query_with_composite_index_runs() -> None:
    query = Match.query(Match.event == ndb.Key("Event", "2026casj")).order(
        Match.comp_level
    )
    assert query.fetch() == []


def test_index_yaml_updater_is_off(
    ndb_stub: testbed.datastore_file_stub.DatastoreFileStub,
) -> None:
    # The updater is what rewrites index.yaml after a query.
    assert ndb_stub._index_config_updater is None
