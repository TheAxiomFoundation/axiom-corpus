import json
import shutil

import pytest

from scripts.repro import us_ui_followup_statutes as followup


def _retained_texas(sources):
    root = sources / followup.SOURCES["us-tx"]
    (root / "texas-tcas-json/trees").mkdir(parents=True)
    (root / "texas-tcas-json/StatuteCodeTree.json").write_text("{}")
    (root / "texas-tcas-json/trees/LA.json").write_text("[]")
    (root / "texas-tcas-html/LA/htm").mkdir(parents=True)
    (root / "texas-tcas-html/LA/htm/LA.201.htm").write_text("<p>201</p>")
    return root


def test_the_directory_hash_covers_names_and_bytes(tmp_path):
    root = _retained_texas(tmp_path / "a")
    first = followup.tree_sha256(root)
    copy = tmp_path / "copy"
    shutil.copytree(root, copy)
    assert followup.tree_sha256(copy) == first

    page = copy / "texas-tcas-html/LA/htm/LA.201.htm"
    page.rename(page.with_name("LA.202.htm"))
    assert followup.tree_sha256(copy) != first
    page.with_name("LA.202.htm").rename(page)
    page.write_text("<p>changed</p>")
    assert followup.tree_sha256(copy) != first


@pytest.mark.parametrize("held", [True, False])
def test_a_source_that_is_missing_or_changed_stops_the_build(tmp_path, held):
    if held:
        _retained_texas(tmp_path / "sources")

    with pytest.raises(ValueError, match="us-tx: .* not the retained source"):
        followup.build(tmp_path / "corpus", tmp_path / "sources", only="us-tx")
    assert not (tmp_path / "corpus").exists()


def test_the_texas_files_stand_where_the_adapter_reads_them(tmp_path):
    layout = followup._texas_layout(_retained_texas(tmp_path / "sources"), tmp_path / "texas")

    names = {path.relative_to(layout).as_posix() for path in layout.rglob("*") if path.is_file()}
    assert names == {
        "assets/StatuteCodeTree.json",
        "trees/LA.json",
        "html/LA/htm/LA.201.htm",
        "metadata/StatutesCurrentMsg.txt",
    }


def test_each_source_has_a_recorded_hash_and_503_is_not_built_again():
    assert set(json.loads(followup.HASHES.read_text())) == set(followup.SOURCES)
    assert "503" not in followup.USC_SECTIONS
