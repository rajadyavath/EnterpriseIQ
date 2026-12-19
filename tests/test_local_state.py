from pathlib import Path

import pytest

from scripts.init_local_state import initialize_state
from src.config import PROJECT_ROOT


def test_existing_directory_is_never_overwritten(tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    existing.joinpath("do-not-touch").write_text("preserve")
    with pytest.raises(FileExistsError):
        initialize_state(existing)
    assert existing.joinpath("do-not-touch").read_text() == "preserve"
    assert not existing.joinpath("enterprise.db").exists()


def test_state_inside_source_is_rejected():
    path = Path(PROJECT_ROOT) / "data" / "tracked-tree-is-not-a-state-dir"
    with pytest.raises(ValueError, match="outside the source checkout"):
        initialize_state(path)
    assert not path.exists()
