from unittest.mock import Mock

import pytest

import local_app


@pytest.mark.parametrize('port', ['0', '65536', 'nope'])
def test_reject_invalid_port(port):
    with pytest.raises(SystemExit) as exc:
        local_app.main(['--port', port])
    assert exc.value.code == 2


def test_test_mode_runs_checks_without_starting_server(monkeypatch):
    monkeypatch.setattr(local_app, 'ensure_runtime', lambda: None)
    monkeypatch.setattr(local_app, 'npm_executable', lambda: 'npm')
    run = Mock()
    monkeypatch.setattr(local_app, 'run_command', run)
    assert local_app.main(['--test']) == 0
    assert [call.args[0] for call in run.call_args_list] == [
        [local_app.sys.executable, '-m', 'pytest'], ['npm', 'test'], ['npm', 'run', 'build'],
    ]


def test_missing_build_gives_actionable_error(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(local_app, 'ensure_runtime', lambda: None)
    monkeypatch.setattr(local_app, 'FRONTEND', tmp_path)
    assert local_app.main(['--skip-build']) == 1
    assert 'without --skip-build' in capsys.readouterr().err


@pytest.mark.parametrize('port', ['0', '65536', 'not-a-port'])
def test_reject_invalid_environment_port(monkeypatch, port):
    monkeypatch.setenv('PLEXSCOPE_PORT', port)
    with pytest.raises(RuntimeError, match='port'):
        local_app.configured_port()


def test_environment_port_is_loaded(monkeypatch):
    monkeypatch.setenv('PLEXSCOPE_PORT', '8123')
    assert local_app.configured_port() == 8123


@pytest.mark.parametrize('arguments,expected', [([], 8123), (['--port', '9123'], 9123)])
def test_launcher_port_precedence(monkeypatch, tmp_path, arguments, expected):
    monkeypatch.setattr(local_app, 'ensure_runtime', lambda: None)
    monkeypatch.setattr(local_app, 'configured_port', lambda: 8123)
    monkeypatch.setattr(local_app, 'FRONTEND', tmp_path)
    (tmp_path / 'dist').mkdir()
    (tmp_path / 'dist' / 'index.html').write_text('test')
    server = Mock(return_value=0)
    monkeypatch.setattr(local_app, 'serve', server)
    assert local_app.main(['--skip-build', '--no-browser', *arguments]) == 0
    server.assert_called_once_with(expected, open_browser=False)


def test_configuration_failure_hides_secret(monkeypatch, capsys):
    monkeypatch.setattr(local_app, 'ensure_runtime', lambda: None)
    monkeypatch.setenv('PLEXSCOPE_PORT', 'secret-value')
    assert local_app.main(['--skip-build']) == 1
    error = capsys.readouterr().err
    assert 'port' in error
    assert 'secret-value' not in error


def test_dotenv_port_and_environment_override(monkeypatch, tmp_path):
    from plexscope.config import Settings

    dotenv = tmp_path / '.env'
    dotenv.write_text('PLEXSCOPE_PORT=8123\n')
    monkeypatch.delenv('PLEXSCOPE_PORT', raising=False)
    assert Settings(_env_file=dotenv).port == 8123
    monkeypatch.setenv('PLEXSCOPE_PORT', '9123')
    assert Settings(_env_file=dotenv).port == 9123


def test_browser_opens_after_server_is_ready(monkeypatch):
    from threading import Event
    import uvicorn

    opened = Event()
    server = Mock(started=False)

    def run():
        server.started = True
        assert opened.wait(timeout=2)

    server.run.side_effect = run
    monkeypatch.setattr(uvicorn, 'Server', Mock(return_value=server))
    browser = Mock(side_effect=lambda _: opened.set() or True)
    monkeypatch.setattr(local_app.webbrowser, 'open', browser)
    assert local_app.serve(8123, open_browser=True) == 0
    browser.assert_called_once_with('http://127.0.0.1:8123')
