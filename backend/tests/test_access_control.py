"""
Access control tests. This is the single most important test file in
the repo: a bug here means a user could retrieve chunks from a matter
they're not authorized to see, which for a law firm is a confidentiality
breach, not just a software bug.
"""
import pytest

from app.embeddings.vector_store import VectorStore
from app.core.models import User, UserRole, ConfidentialityLevel


@pytest.fixture
def store(tmp_path, monkeypatch):
    # isolate each test run to a fresh on-disk chroma dir
    from app.core.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma_test"))
    get_settings.cache_clear()
    return VectorStore()


def _user(authorized_matters, max_conf=ConfidentialityLevel.CONFIDENTIAL):
    return User(
        user_id="test_user",
        name="Test User",
        role=UserRole.ASSOCIATE,
        authorized_matter_ids=authorized_matters,
        max_confidentiality=max_conf,
    )


def test_user_without_matter_access_raises_on_explicit_matter_id(store):
    user = _user(authorized_matters=["matter_001"])
    with pytest.raises(PermissionError):
        store._build_access_filter(user, matter_id="matter_999")


def test_user_with_no_authorized_matters_gets_unsatisfiable_filter(store):
    user = _user(authorized_matters=[])
    where = store._build_access_filter(user, matter_id=None)

    # the filter should reference a matter_id that cannot exist in real data,
    # regardless of whether it's combined with other conditions via $and
    conditions = where["$and"] if "$and" in where else [where]
    matter_condition = next(c for c in conditions if "matter_id" in c)
    assert matter_condition["matter_id"]["$eq"] == "__no_access__"


def test_confidentiality_filter_excludes_higher_levels(store):
    user = _user(authorized_matters=["matter_001"], max_conf=ConfidentialityLevel.INTERNAL)
    where = store._build_access_filter(user, matter_id=None)

    conditions = where["$and"] if "$and" in where else [where]
    confidentiality_condition = next(c for c in conditions if "confidentiality" in c)
    allowed = confidentiality_condition["confidentiality"]["$in"]

    assert "public" in allowed
    assert "internal" in allowed
    assert "confidential" not in allowed
    assert "privileged" not in allowed


def test_explicit_matter_id_within_authorization_is_allowed(store):
    user = _user(authorized_matters=["matter_001", "matter_002"])
    where = store._build_access_filter(user, matter_id="matter_001")

    conditions = where["$and"] if "$and" in where else [where]
    matter_condition = next(c for c in conditions if "matter_id" in c)
    assert matter_condition["matter_id"]["$eq"] == "matter_001"
