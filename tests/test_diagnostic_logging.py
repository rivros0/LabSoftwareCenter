"""Verifica dei messaggi diagnostici senza accesso alla rete."""
import logging
from types import SimpleNamespace
from lsc.core.diagnostics_manager import DiagnosticsManager
from lsc.storage.configuration import Configuration


def test_timeout_details_and_log(caplog, monkeypatch):
    manager = DiagnosticsManager(SimpleNamespace(demo=True), Configuration())
    computer = SimpleNamespace(address="192.0.2.1")

    def simulated_step(step, computer, timeout):
        if step == "smb":
            raise TimeoutError("Output parziale")
        return "OK"

    monkeypatch.setattr(manager, "_step", simulated_step)
    with caplog.at_level(logging.INFO, logger="lsc.diagnostics"):
        results = manager.run(computer)
    smb = next(result for result in results if result.step == "Autenticazione SMB")
    assert smb.state == "timeout"
    assert "10 s" in smb.output
    assert "IPC$" in smb.suggestion
    assert "Autenticazione SMB: avvio" in caplog.text
    assert "Autenticazione SMB: timeout" in caplog.text
