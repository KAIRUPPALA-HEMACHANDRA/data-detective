import pytest


@pytest.fixture(autouse=True)
def isolate_approved_repair_registry(monkeypatch, tmp_path):
    """Isolate tests from the repository's approved repair mappings."""
    monkeypatch.setenv(
        "DD_APPROVED_REPAIRS_DIR",
        str(tmp_path / "empty-approved-registry"),
    )
