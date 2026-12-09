"""Test del launcher senza rete o credenziali reali."""
import json
from pathlib import Path
from unittest.mock import patch
import zipfile
import pytest
import lsc_launcher as launcher


def test_numeric_versions():
    assert launcher.version_sort_key("v0.10.0") > launcher.version_sort_key("v0.9.9")
    with pytest.raises(ValueError):
        launcher.version_sort_key("../outside")


@pytest.mark.parametrize("name", ["../outside", "/absolute", "C:/file", "CON", "file:stream"])
def test_unsafe_archive_paths(tmp_path, name):
    with pytest.raises(RuntimeError):
        launcher.safe_member_path(tmp_path, name)


def test_checksum():
    digest = "a" * 64
    assert launcher.expected_sha256(digest + "  app.zip", "app.zip") == digest


def test_restore(tmp_path):
    with patch.object(launcher, "platform_asset", return_value={"binary": "LabSoftwareCenter.exe"}):
        binary = tmp_path / "versions" / "v0.3.0" / "LabSoftwareCenter.exe"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"test")
        marker = tmp_path / "current.json"
        marker.write_text(json.dumps({"version": "v0.4.0", "previous": "v0.3.0"}))
        assert launcher.restore_previous(tmp_path) == "v0.3.0"
        assert json.loads(marker.read_text())["previous"] == "v0.4.0"


def test_zip_extraction(tmp_path):
    archive = tmp_path / "app.zip"
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("LabSoftwareCenter.exe", b"test")
    launcher.unpack_archive(archive, tmp_path / "staged")
    assert (tmp_path / "staged" / "LabSoftwareCenter.exe").read_bytes() == b"test"
