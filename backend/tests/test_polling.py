import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from plexscope.config import Settings
from plexscope.main import create_app
from plexscope.polling import PollingController, PollingPreference, next_poll_at, seconds_until_poll
from plexscope.monitor import ResourceMonitor


@pytest.mark.parametrize('now,interval,expected', [(120,60,180),(121.5,60,180),(179.9,60,180),(185,60,240),(125,10,130),(310,300,600)])
def test_wall_clock_alignment_has_no_completion_time_drift(now,interval,expected):
    assert next_poll_at(interval,now)==expected
    assert seconds_until_poll(interval,now)==pytest.approx(expected-now)


def test_new_default_overrides_legacy_sampling_values(tmp_path):
    settings=Settings(_env_file=None,poll_seconds=15,resource_sample_seconds=2,polling_config_file=tmp_path/'polling.json')
    controller=PollingController(settings)
    assert controller.status().interval_seconds==60
    assert settings.poll_seconds==settings.resource_sample_seconds==60


def test_same_origin_preference_persists_and_updates_both_collectors(tmp_path):
    settings=Settings(_env_file=None,polling_config_file=tmp_path/'polling.json')
    with TestClient(create_app(settings),base_url='http://localhost') as client:
        assert client.get('/api/settings/polling').json()['interval_seconds']==60
        response=client.put('/api/settings/polling',json={'interval_seconds':15},headers={'origin':'http://localhost'})
        assert response.status_code==200
        assert response.json()['interval_seconds']==15
        assert settings.poll_seconds==settings.resource_sample_seconds==15
    assert json.loads(settings.polling_config_file.read_text())=={'interval_seconds':15}
    with TestClient(create_app(Settings(_env_file=None,polling_config_file=settings.polling_config_file)),base_url='http://localhost') as client:
        assert client.get('/api/settings/polling').json()['interval_seconds']==15


@pytest.mark.parametrize('value',[0,1,17,600,True,'60'])
def test_reject_invalid_preferences(value):
    with pytest.raises(ValueError):
        PollingPreference(interval_seconds=value)


def test_cross_origin_change_rejected_and_no_file_written(tmp_path):
    path=tmp_path/'preferences.json'
    with TestClient(create_app(Settings(_env_file=None,polling_config_file=path)),base_url='http://localhost') as client:
        for headers in ({},{'origin':'http://evil.example'}):
            assert client.put('/api/settings/polling',json={'interval_seconds':5},headers=headers).status_code==403
    assert not path.exists()


def test_save_failure_leaves_schedule_unchanged(tmp_path,monkeypatch):
    path=tmp_path/'preferences.json'
    settings=Settings(_env_file=None,polling_config_file=path)
    controller=PollingController(settings)
    monkeypatch.setattr('plexscope.polling.os.replace',Mock(side_effect=OSError('disk error')))
    with pytest.raises(OSError):
        controller.save(PollingPreference(interval_seconds=5))
    assert settings.poll_interval_seconds==60
    assert not path.exists()
    assert list(tmp_path.iterdir())==[]


def test_schedule_change_reschedules_without_an_immediate_sample():
    monitor=ResourceMonitor(Settings(_env_file=None),None)
    wake=Mock()
    # A config-change signal wakes the first wait; only the next boundary ends the wait.
    wake.wait.side_effect=[True,False]
    monitor._wait_for_tick(wake,resources=True)
    assert wake.wait.call_count==2
