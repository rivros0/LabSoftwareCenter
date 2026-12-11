from lsc.core.process import CommandResult
from lsc.core.diagnostics_manager import remote_exit_confirmed


def test_remote_completion_evidence():
    assert remote_exit_confirmed(CommandResult(-1, "", "cmd.exe exited on 172.16.4.23 with error code 0.", timed_out=True))
    assert not remote_exit_confirmed(CommandResult(-1, "", "Starting PSEXESVC service", timed_out=True))
    assert not remote_exit_confirmed(CommandResult(-1, "", "cmd.exe exited on PC with error code 1.", timed_out=True))
    assert not remote_exit_confirmed(CommandResult(0, "", "cmd.exe exited on PC with error code 0."))
