import json

import app.mcp
import app.server
from app.mcp import start_containers, stop_containers
from app.state import console


def with_container(project):
    config = json.loads((project / 'mcp.yaml').read_text(encoding='utf-8'))
    config['servers']['search']['container'] = 'test-searxng'
    (project / 'mcp.yaml').write_text(json.dumps(config), encoding='utf-8')


def test_llocal_starts_and_stops_only_the_containers_its_tool_servers_name(project, monkeypatch):
    with_container(project)
    commands = []
    monkeypatch.setattr(app.mcp, 'run_hidden', lambda command: commands.append(command) or type('Done', (), {'returncode': 0})())
    start_containers()
    stop_containers()
    assert commands == [['docker', 'start', 'test-searxng'], ['docker', 'stop', '--time', '5', 'test-searxng']]


def test_a_container_that_does_not_start_says_why_in_the_console(project, monkeypatch):
    with_container(project)
    monkeypatch.setattr(app.mcp, 'run_hidden', lambda command: type('Failed', (), {'returncode': 1, 'stderr': 'Docker Desktop is not running\n'})())
    start_containers()
    assert console['lines'][-1] == '[llocal] docker start test-searxng: Docker Desktop is not running'


def test_closing_llocal_stops_the_containers_but_the_stop_button_keeps_them(monkeypatch):
    calls = []
    for name in ('stop_mcp_servers', 'stop_swap', 'start_swap', 'stop_containers', 'run_hidden'):
        monkeypatch.setattr(app.server, name, lambda *arguments, name=name: calls.append(name))
    app.server.stop_everything()
    assert 'stop_containers' not in calls
    app.server.stop_everything(restart_swap=False)
    assert calls[-1] == 'stop_containers'
