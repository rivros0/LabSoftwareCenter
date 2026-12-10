from lsc.core.models import Computer, Software
from lsc.core.deployment_manager import plan_operation


def test_conditional_install():
    computer = Computer("PC", "192.0.2.1")
    software = Software("Notepad++", desired_version="8.9")
    assert plan_operation(computer, software, None, "install").blocked
    assert not plan_operation(computer, software, None, "install", refresh_on_execution=True).blocked
    assert plan_operation(computer, software, None, "uninstall", refresh_on_execution=True).blocked
    computer.deployment_hold = True
    assert plan_operation(computer, software, None, "install", refresh_on_execution=True).blocked


def test_conditional_install_requires_version_and_direct_strategy():
    computer = Computer("PC", "192.0.2.1")
    software = Software("Notepad++")
    assert plan_operation(computer, software, None, "install", refresh_on_execution=True).blocked
    software.desired_version = "8.9"
    software.strategy = "uninstall_first"
    assert plan_operation(computer, software, None, "install", refresh_on_execution=True).blocked
