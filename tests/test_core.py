import csv
import json
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock, patch
import pytest
from lsc.core.models import Computer, Software
from lsc.core.version_manager import compare_versions, Comparison
from lsc.core.inventory_manager import parse_inventory, matches, inventory_available
from lsc.core.deployment_manager import plan_operation, exit_status, DeploymentManager
from lsc.core.demo import DemoBackend
from lsc.core.authentication import Credentials
from lsc.core.task_manager import TaskManager
from lsc.core.process import run_command, CommandResult
from lsc.core.computers import expand_addresses, validate_target, import_computers
from lsc.core.powershell_manager import ps_literal, encoded_command
from lsc.core.diagnostics_manager import DiagnosticsManager, STEPS
from lsc.core.bounded import bounded_call
from lsc.core.smb_manager import SMBManager, sha256
from lsc.storage.configuration import Configuration
from lsc.storage.database import Database, now, export_csv
from lsc.storage.logger import Redactor, redactor


@pytest.mark.parametrize('installed,desired,expected', [
    ('1.9', '1.10', Comparison.OLDER), ('2', '1.99', Comparison.NEWER),
    ('1.0.0', '1', Comparison.EQUAL), ('v2.0', '2.0.0+build', Comparison.EQUAL),
    ('1.0-rc.2', '1.0-rc.10', Comparison.OLDER), ('1.0-rc', '1.0', Comparison.OLDER),
    ('1.0', '1.0-beta', Comparison.NEWER), ('1.0-alpha', '1.0-beta', Comparison.OLDER),
    ('1.0-1', '1.0-alpha', Comparison.OLDER), ('1.0-rc', '1.0-rc.1', Comparison.OLDER),
    ('release two', '2.0', Comparison.UNKNOWN), ('', '1.0', Comparison.UNKNOWN),
    ('1.10.2.3', '1.10.2.2', Comparison.NEWER), ('1.02', '1.2', Comparison.EQUAL),
])
def test_versions(installed, desired, expected):
    assert compare_versions(installed, desired) == expected


def test_version_alias():
    assert compare_versions('Summer', '2', {'Summer': '2.0'}) == Comparison.EQUAL


@pytest.fixture
def database(tmp_path):
    db = Database(tmp_path / 'test.db')
    yield db
    db.close()


@pytest.fixture
def package():
    return Software('Editor', 'Vendor', desired_version='2.0', match_name='Editor*', match_publisher='Vendor*')


def entry(version='1.0'):
    return {'DisplayName': 'Editor x64', 'DisplayVersion': version, 'Publisher': 'Vendor Ltd'}


def available():
    return Computer('Test', 'test.invalid', inventory_state='disponibile', inventory_at=now())


def test_parse_protocol_and_unicode():
    parsed = parse_inventory('banner\nLSC_JSON_BEGIN\n[{"DisplayName":"Éditeur","DisplayVersion":"1"}]\nLSC_JSON_END\nnoise')
    assert parsed[0]['DisplayName'] == 'Éditeur'
    assert parsed[0]['QuietUninstallString'] == ''


@pytest.mark.parametrize('data', ['null', '42', '[{}]', '[{"DisplayName":[]}]', '[{"DisplayName":"App","Publisher":{}}]'])
def test_invalid_inventory(data):
    with pytest.raises(ValueError):
        parse_inventory(data)


def test_empty_and_single_inventory():
    assert parse_inventory('[]') == []
    assert len(parse_inventory('{"DisplayName":"App"}')) == 1


def test_matching(package):
    assert matches(package, [entry(), {'DisplayName': 'Editor', 'Publisher': 'Other'}]) == [entry()]
    package.product_code = '{ID}'
    assert matches(package, [dict(entry(), ProductCode='{id}')])


@pytest.mark.parametrize('version,action,expected', [('1.0', 'update', 'update'), ('2.0', 'update', 'skip'), ('3.0', 'update', 'skip'), ('2.0', 'reinstall', 'reinstall'), ('1.0', 'uninstall', 'uninstall')])
def test_plan_version(package, version, action, expected):
    plan = plan_operation(available(), package, [entry(version)], action)
    assert not plan.blocked
    assert plan.action == expected


def test_plan_absent_unknown_ambiguous_stale(package):
    computer = available()
    assert plan_operation(computer, package, []).action == 'install'
    assert plan_operation(computer, package, [], 'uninstall').action == 'skip'
    assert plan_operation(computer, package, None).blocked
    assert plan_operation(computer, package, [entry('weird')]).blocked
    assert plan_operation(computer, package, [entry(), entry('2')]).blocked
    computer.inventory_at = '2000-01-01T00:00:00+00:00'
    assert plan_operation(computer, package, [entry()]).blocked
    computer = available()
    computer.deployment_hold = True
    assert plan_operation(computer, package, [entry()]).blocked


@pytest.mark.parametrize('code,valid,reboot', [(0, True, False), (3010, True, True), (1641, True, True), (1603, False, False)])
def test_exit_codes(code, valid, reboot):
    assert exit_status(code, [0, 3010, 1641]) == (valid, reboot)


def test_configuration(tmp_path):
    path = tmp_path / 'config.json'
    config = Configuration(parallel=4, username='EXAMPLE\\admin')
    config.save(path)
    assert asdict(Configuration.load(path)) == asdict(config)
    assert 'password' not in path.read_text()
    with pytest.raises(ValueError):
        Configuration(parallel=0).save(path)
    path.write_text('{"password":"forbidden"}')
    with pytest.raises(ValueError):
        Configuration.load(path)


def test_database_and_csv(database, tmp_path):
    computer = available()
    database.save(computer)
    database.save_inventory(computer, [entry()])
    assert database.inventory(computer.id) == [entry()]
    assert database.computers()[0].inventory_at
    path = tmp_path / 'computers.csv'
    export_csv(path, ['name','address','hostname','group'], [['VM', 'vm.invalid', '', 'Test']])
    assert import_computers(path)[0].group == 'Test'
    export_csv(path, ['name'], [['=HYPERLINK("bad")']])
    assert list(csv.reader(path.open(encoding='utf-8-sig')))[1][0].startswith("'=")
    database.delete('computers', computer.id)
    assert database.inventory(computer.id) is None


def test_redaction_including_json_escaped_secret(database):
    secret = 's3cr"et\\value'
    redactor.add(secret)
    database.record({'id': 'log', 'output': secret, 'nested': [secret]})
    result = database.operations()[0]
    assert result['output'] == '[RISERVATO]'
    assert result['nested'] == ['[RISERVATO]']
    assert Redactor().clean('password="sensitive value" token=abc') == 'password=[RISERVATO] token=[RISERVATO]'


def test_credentials_never_serialize_and_require_consent():
    credentials = Credentials('domain', 'admin', 'password-unique', 'EXAMPLE')
    assert 'password-unique' not in repr(credentials)
    assert credentials.account('vm.invalid') == 'EXAMPLE\\admin'
    with pytest.raises(PermissionError):
        credentials.psexec_arguments('vm.invalid')
    credentials.allow_process_password = True
    assert credentials.psexec_arguments('vm.invalid') == ['-u', 'EXAMPLE\\admin', '-p', 'password-unique']
    assert Credentials().psexec_arguments('vm.invalid') == []


def test_command_timeout_mock():
    # Simula il nuovo processo interrompibile, non la precedente API run().
    with patch('subprocess.Popen') as factory:
        process = factory.return_value.__enter__.return_value
        process.communicate.side_effect = [subprocess.TimeoutExpired(['test'], 1, output=b'partial'), (b'partial', b'')]
        with patch('lsc.core.process.time.monotonic', side_effect=[0, 0, 2, 2, 2]):
            result = run_command(['test'], 1)
        process.kill.assert_called_once()
    assert result.timed_out
    assert result.stdout == 'partial'


def test_powershell_mock():
    from lsc.core.powershell_manager import PowerShellManager
    mock = Mock()
    mock.run.return_value = CommandResult(0, '[]')
    manager = PowerShellManager(mock)
    assert manager.run('vm.invalid', "'hello'", 3).code == 0
    args = mock.run.call_args.args
    assert args[1][0] == 'powershell.exe'
    assert args[1][-2] == '-EncodedCommand'
    assert ps_literal("a'b; rm") == "'a''b; rm'"


def test_smb_transfer_integrity_mock(tmp_path):
    from contextlib import contextmanager
    share = tmp_path / 'share'
    share.mkdir()
    installer = tmp_path / 'setup.exe'
    installer.write_bytes(b'installer')
    @contextmanager
    def session(target):
        yield share
    manager = SMBManager(Credentials())
    manager.session = session
    relative, directory = manager._transfer('vm.invalid', installer, 'operation')
    assert relative == 'Temp\\LSC-operation\\setup.exe'
    assert sha256(directory / installer.name) == sha256(installer)


@pytest.mark.parametrize('target', ['-option', 'vm;calc', '\\\\server\\share', '1.2.3.999', 'a..b', 'a/b'])
def test_targets_reject_injection(target):
    with pytest.raises(ValueError):
        validate_target(target)


def test_ranges_require_authorization():
    with pytest.raises(ValueError):
        expand_addresses('192.0.2.0/30')
    assert expand_addresses('192.0.2.0/30', True) == ['192.0.2.1', '192.0.2.2']
    with pytest.raises(ValueError):
        expand_addresses('192.0.0.0/16', True)


def test_demo_diagnostics_all_steps(database):
    backend = DemoBackend()
    backend.seed(database)
    computers = database.computers()
    manager = DiagnosticsManager(backend, Configuration())
    assert len(manager.run(computers[0])) == 11
    assert all(result.state == 'timeout' for result in manager.run(computers[4]))
    results = manager.run(computers[5])
    assert results[0].state == 'successo'
    assert results[4].state == 'credenziali non valide'


def test_demo_deployment_success_error_timeout_and_simulation(database):
    backend = DemoBackend()
    backend.seed(database)
    tasks = TaskManager(3)
    manager = DeploymentManager(database, backend, Configuration(), tasks)
    computers = database.computers()
    software = database.software()[0]
    plan = manager.plan([computers[0]], [software], 'update')
    before = backend.inventory(computers[0])
    assert manager.simulate(plan)[0]['simulation']
    assert backend.inventory(computers[0]) == before
    result = manager._execute(computers[0], software, plan[0])
    assert result['result'] == 'completata'
    assert database.inventory(computers[0].id)[0]['DisplayVersion'] == '2.0'
    for computer, expected in [(computers[6], 'errore'), (computers[7], 'indeterminata')]:
        item = manager.plan([computer], [software], 'update')[0]
        assert manager._execute(computer, software, item)['result'] == expected
    held = database.computers()[7]
    assert held.deployment_hold
    assert manager.plan([held], [software], 'update')[0].blocked
    assert len(manager.failed) == 1
    tasks.shutdown()


def test_exit_code_alone_is_not_success(database, package):
    computer = available()
    database.save(computer)
    database.save_inventory(computer, [entry()])
    backend = Mock(demo=False)
    backend.inventory.return_value = [entry()]
    backend.execute.return_value = CommandResult(0, 'success claimed')
    tasks = TaskManager()
    manager = DeploymentManager(database, backend, Configuration(), tasks)
    item = manager.plan([computer], [package], 'update')[0]
    assert manager._execute(computer, package, item)['result'] == 'errore'
    tasks.shutdown()


def test_failed_preuninstall_stops_install(database, package):
    computer = available()
    database.save(computer)
    database.save_inventory(computer, [entry()])
    package.strategy = 'uninstall_first'
    backend = Mock(demo=False)
    backend.inventory.return_value = [entry()]
    backend.execute.return_value = CommandResult(1603, 'uninstall failed')
    tasks = TaskManager()
    manager = DeploymentManager(database, backend, Configuration(), tasks)
    item = manager.plan([computer], [package], 'update')[0]
    assert manager._execute(computer, package, item)['result'] == 'errore'
    assert backend.execute.call_count == 1
    assert backend.execute.call_args.args[2] == 'uninstall'
    tasks.shutdown()


def wait_for_event(gate):
    gate.wait(3)


def test_cancellation_only_queued():
    gate = threading.Event()
    tasks = TaskManager(1)
    running = tasks.submit('running', wait_for_event, gate)
    queued = tasks.submit('queued', wait_for_event, gate)
    assert tasks.cancel_pending() == ['queued']
    assert not running.cancelled()
    gate.set()
    running.result(timeout=3)
    assert queued.cancelled()
    tasks.shutdown()


def slow_call():
    time.sleep(3)


def test_bounded_blocking_api_timeout():
    with pytest.raises(TimeoutError):
        bounded_call(slow_call, (), 0.1)


def test_psexec_arguments_mock(tmp_path):
    from types import SimpleNamespace
    from lsc.core.psexec_manager import PsExecManager
    executable = tmp_path / 'PsExec.exe'
    executable.write_bytes(b'not executed')
    runner = Mock(return_value=CommandResult(0, 'mock'))
    manager = PsExecManager(str(executable), Credentials(), runner)
    with patch('lsc.core.psexec_manager.os', SimpleNamespace(name='nt')):
        result = manager.run('vm.invalid', ['hostname.exe'], 5)
    assert result.code == 0
    arguments, timeout = runner.call_args.args
    assert arguments[1] == '\\\\vm.invalid'
    assert '-p' not in arguments
    assert '-s' in arguments
    assert timeout == 5


def test_remote_inventory_metadata_mock(package):
    from lsc.core.remote import WindowsBackend
    backend = WindowsBackend(Configuration(), Credentials(), Path(__file__).parents[1])
    backend.powershell = Mock()
    payload = 'LSC_JSON_BEGIN\n[]\nLSC_JSON_END\nLSC_SYSTEM_BEGIN\n{"os":"Windows test","reboot":true}\nLSC_SYSTEM_END'
    backend.powershell.run.return_value = CommandResult(0, payload)
    computer = available()
    assert backend.inventory(computer) == []
    assert computer.os == 'Windows test'
    assert computer.reboot


def test_deployment_cancels_next_package_without_interrupting_active(database):
    from lsc.core.models import PlanItem
    computer = available()
    database.save(computer)
    first = Software('First', desired_version='1')
    second = Software('Second', desired_version='1')
    database.save(first)
    database.save(second)
    tasks = TaskManager(1)
    manager = DeploymentManager(database, DemoBackend(), Configuration(), tasks)
    entered = threading.Event()
    release = threading.Event()
    def blocking_execute(computer, software, item):
        entered.set()
        release.wait(3)
        return {'result': 'completata'}
    manager._execute = Mock(side_effect=blocking_execute)
    plan = [PlanItem(computer.id, first.id, 'install', ''), PlanItem(computer.id, second.id, 'install', '')]
    manager.submit(plan, {computer.id: computer}, {first.id: first, second.id: second})
    assert entered.wait(2)
    manager.cancel_pending()
    release.set()
    tasks.futures['deploy:' + computer.id].result(timeout=3)
    assert manager._execute.call_count == 1
    assert database.operations()[0]['result'] == 'annullata'
    tasks.shutdown()


def test_retry_restored_from_persistent_history(database):
    database.record(dict(id='old', computer_id='pc', software_id='app', action='update', result='errore'))
    tasks = TaskManager()
    manager = DeploymentManager(database, DemoBackend(), Configuration(), tasks)
    assert ('pc', 'app') in manager.failed
    database.record(dict(id='new', computer_id='pc', software_id='app', action='update', result='completata'))
    manager = DeploymentManager(database, DemoBackend(), Configuration(), tasks)
    assert not manager.failed
    tasks.shutdown()
