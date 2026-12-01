import json
import os
import pathlib
import subprocess
import sys
import threading

from .config import HERE, MCP, kill_tree, run_hidden
from .state import mcp_lock, mcp_servers
from .console import add_console_line


class McpServer:
    """A minimal MCP client for one stdio server: JSON-RPC 2.0, one message per line."""

    def __init__(self, server_id, server):
        self.server_id = server_id
        self.lock = threading.Lock()
        self.next_id = 0
        self.process = subprocess.Popen(['cmd', '/c', server['command'], *server['args']], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, env={**os.environ, **server.get('env', {})},
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        self.request('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'llocal', 'version': '1'}})
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.tools = self.request('tools/list', {})['tools']

    def send(self, message):
        self.process.stdin.write((json.dumps(message) + '\n').encode())
        self.process.stdin.flush()

    def request(self, method, params):
        with self.lock:
            self.next_id += 1
            self.send({'jsonrpc': '2.0', 'id': self.next_id, 'method': method, 'params': params})
            while True:
                line = self.process.stdout.readline()
                if not line:
                    raise RuntimeError(f'MCP server "{self.server_id}" ended')
                message = json.loads(line)
                if message.get('id') == self.next_id:
                    if 'error' in message:
                        raise RuntimeError(message['error'].get('message', str(message['error'])))
                    return message['result']

    def call(self, name, arguments):
        result = self.request('tools/call', {'name': name, 'arguments': arguments})
        return '\n'.join(part.get('text', '') for part in result.get('content', []) if part.get('type') == 'text')

    def stop(self):
        kill_tree(self.process.pid)


def load_mcp():
    return {server_id: with_llocal(server) for server_id, server in json.loads(MCP.read_text(encoding='utf-8'))['servers'].items()}


def with_llocal(server):
    """A server whose command is `{llocal}` runs llocal.py itself: Python as the program, the script as its first argument."""
    if server['command'] != '{llocal}':
        return server
    return {**server, 'command': llocal_program(), 'args': [str(HERE / 'llocal.py'), *server['args']]}


def llocal_program():
    # Note: llocal runs under pythonw.exe, which has no console streams of its own; a stdio server needs python.exe.
    program = pathlib.Path(sys.executable)
    python = program.parent / 'python.exe'
    return str(python if program.name.lower().startswith('pythonw') and python.exists() else program)


def function_definitions(tools):
    """Tool server tools as the function definitions a chat completion takes."""
    return [{'type': 'function', 'function': {'name': name, 'description': tool.get('description', ''), 'parameters': tool.get('inputSchema', {'type': 'object'})}}
            for name, (_, tool) in tools.items()]


def chat_tools():
    with mcp_lock:
        for server_id, server in load_mcp().items():
            if server.get('chat') and server_id not in mcp_servers:
                add_console_line(f"[llocal] starting the tool server {server['name']}")
                mcp_servers[server_id] = McpServer(server_id, server)
        return {tool['name']: (server, tool) for server in mcp_servers.values() for tool in server.tools}


def stop_mcp_servers():
    with mcp_lock:
        for server in mcp_servers.values():
            server.stop()
        mcp_servers.clear()


def start_containers():
    """The Docker containers tool servers need (`container` in mcp.yaml) run while llocal runs."""
    for container in tool_server_containers():
        add_console_line(f'[llocal] starting the container {container}')
        docker(['start', container])


def stop_containers():
    for container in tool_server_containers():
        docker(['stop', '--time', '5', container])


def tool_server_containers():
    return [server['container'] for server in load_mcp().values() if 'container' in server]


def docker(arguments):
    result = run_hidden(['docker', *arguments])
    if result.returncode:
        add_console_line(f"[llocal] docker {' '.join(arguments)}: {result.stderr.strip()}")


def mcp_for_opencode(enabled_for, session_id):
    return {server_id: {'type': 'local', 'command': ['cmd', '/c', server['command'], *server['args']], 'environment': {**server.get('env', {}), 'LLOCAL_SESSION': session_id},
                        'enabled': True} for server_id, server in load_mcp().items() if server.get(enabled_for)}


def mcp_for_claude(enabled_for, session_id):
    return {'mcpServers': {server_id: {'command': 'cmd', 'args': ['/c', server['command'], *server['args']], 'env': {**server.get('env', {}), 'LLOCAL_SESSION': session_id}}
                           for server_id, server in load_mcp().items() if server.get(enabled_for)}}
