import pytest

from app import servers


@pytest.mark.parametrize(
    "state, expected",
    [
        ({"Status": "running", "Health": {"Status": "starting"}}, "starting"),
        ({"Status": "running", "Health": {"Status": "healthy"}}, "online"),
        ({"Status": "running", "Health": {"Status": "unhealthy"}}, "not responding"),
        ({"Status": "created", "ExitCode": 0}, "offline"),
        ({"Status": "exited", "ExitCode": 0}, "offline"),
        ({"Status": "exited", "ExitCode": 143}, "offline"),
        ({"Status": "exited", "ExitCode": 1}, "crashed"),
    ],
)
def test_status_from_state(state, expected):
    assert servers.status_from_state(state) == expected


def test_wont_start_without_eula(monkeypatch):
    monkeypatch.setattr(servers.settings, "eula", False)
    with pytest.raises(servers.ServerError, match="EULA"):
        servers.start(world=None)
