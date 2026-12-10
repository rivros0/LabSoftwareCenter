import hashlib
import pytest
from unittest.mock import patch
from lsc.core.installer_import import analyze


def test_known_profile(tmp_path):
    path = tmp_path / "7z2409-x64.exe"
    path.write_bytes(b"test installer")
    with patch("lsc.core.installer_import.run_command") as command:
        command.return_value.code = 1
        package = analyze(path)
    assert package.name == "7-Zip"
    assert package.desired_version == "24.09"
    assert package.install_args == "/S"
    assert hashlib.sha256(b"test installer").hexdigest() in package.notes


def test_unknown_exe(tmp_path):
    path = tmp_path / "unknown-1.2.exe"
    path.write_bytes(b"test")
    with patch("lsc.core.installer_import.run_command") as command:
        command.return_value.code = 1
        package = analyze(path)
    assert package.install_args == ""
    assert package.desired_version == "1.2"


def test_invalid_extension(tmp_path):
    path = tmp_path / "test.txt"
    path.touch()
    with pytest.raises(ValueError):
        analyze(path)
