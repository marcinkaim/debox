# tests/unit/test_cli.py

import pytest
from typer.testing import CliRunner

from debox.cli import app

runner = CliRunner()


def test_help_lists_core_commands_and_excludes_removed():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0

    output = result.stdout
    for expected in ("install", "remove", "reinstall", "repair", "list", "run", "upgrade", "safe-prune", "image", "system"):
        assert expected in output

    for removed in ("apply", "configure", "network"):
        assert f"│ {removed} " not in output
        assert f"\n  {removed} " not in output


@pytest.mark.parametrize("removed_cmd", [["apply", "foo"], ["configure", "foo"], ["network", "allow", "foo"]])
def test_removed_commands_are_rejected(removed_cmd):
    result = runner.invoke(app, removed_cmd)
    assert result.exit_code != 0


def test_install_requires_name_or_config():
    result = runner.invoke(app, ["install"])
    assert result.exit_code == 1
