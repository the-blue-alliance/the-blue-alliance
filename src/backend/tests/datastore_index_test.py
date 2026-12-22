from pathlib import Path

import pytest
from google.appengine.api.datastore_errors import NeedIndexError
from google.appengine.ext import ndb

from backend.common.models.match import Match

INDEX_YAML = Path(__file__).resolve().parents[2] / "index.yaml"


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


def test_unindexed_query_leaves_index_yaml_unchanged() -> None:
    before = INDEX_YAML.read_bytes()
    with pytest.raises(NeedIndexError):
        _unindexed_query().fetch()
    assert INDEX_YAML.read_bytes() == before
