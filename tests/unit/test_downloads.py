"""Model downloads: a broken one goes on where it stopped, a full disk is noticed before writing, a failure is told."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
import threading

import pytest

import app.assistant_work
from app.state import active_jobs

CONTENT = bytes(range(256)) * 4096


class StandInServer(BaseHTTPRequestHandler):
    ranges = []
    break_after = None

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        start = int(self.headers['Range'].split('=')[1].rstrip('-')) if self.headers.get('Range') else 0
        StandInServer.ranges.append(self.headers.get('Range'))
        if start >= len(CONTENT):
            self.send_response(416)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(206 if start else 200)
        self.send_header('Content-Length', str(len(CONTENT) - start))
        self.end_headers()
        body = CONTENT[start:]
        if StandInServer.break_after:
            body = body[:StandInServer.break_after]
            StandInServer.break_after = None
        self.wfile.write(body)


@pytest.fixture
def server():
    StandInServer.ranges = []
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), StandInServer)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}/model.gguf'
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def job():
    active_jobs['download-1'] = {'jobId': 'download-1', 'text': 'model.gguf', 'model': 'm', 'kind': 'download'}
    yield 'download-1'
    active_jobs.pop('download-1', None)


def test_a_download_that_broke_off_goes_on_from_its_part_file(server, job, tmp_path):
    target = tmp_path / 'model.gguf'
    StandInServer.break_after = len(CONTENT) // 3
    with pytest.raises(Exception):
        app.assistant_work.fetch(server, target, job)
    assert (tmp_path / 'model.gguf.part').stat().st_size == len(CONTENT) // 3 and not target.exists()
    app.assistant_work.fetch(server, target, job)
    assert target.read_bytes() == CONTENT and StandInServer.ranges == [None, f'bytes={len(CONTENT) // 3}-']


def test_a_download_the_disk_has_no_room_for_is_refused_before_writing(server, job, tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work.shutil, 'disk_usage', lambda path: SimpleNamespace(free=len(CONTENT)))
    with pytest.raises(ValueError, match=r'^not enough disk space for model\.gguf: it needs 0\.0 GB and 0\.0 GB are free on '):
        app.assistant_work.fetch(server, tmp_path / 'model.gguf', job)
    assert not (tmp_path / 'model.gguf.part').exists()


def test_a_failed_download_is_told_in_a_notification(job, monkeypatch, tmp_path):
    told = []
    monkeypatch.setattr(app.assistant_work, 'MODELS_DIR', tmp_path)
    monkeypatch.setattr(app.assistant_work, 'RETRY_SECONDS', 0)
    monkeypatch.setattr(app.assistant_work, 'download_files', lambda download: [('http://127.0.0.1:1/model.gguf', tmp_path / 'model.gguf')])
    monkeypatch.setattr(app.assistant_work.notify, 'show_toast', lambda title, text: told.append((title, text)))
    app.assistant_work.download_model(job, {'file': 'model.gguf'})
    assert told and told[0][0] == 'Download failed' and told[0][1].startswith('model.gguf: ')


def test_a_download_that_breaks_off_tries_again_by_itself_from_where_it_stopped(server, job, tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work, 'MODELS_DIR', tmp_path)
    monkeypatch.setattr(app.assistant_work, 'RETRY_SECONDS', 0)
    monkeypatch.setattr(app.assistant_work, 'download_files', lambda download: [(server, tmp_path / 'model.gguf')])
    StandInServer.break_after = len(CONTENT) // 2
    app.assistant_work.download_model(job, {'file': 'model.gguf'})
    assert (tmp_path / 'model.gguf').read_bytes() == CONTENT and StandInServer.ranges == [None, f'bytes={len(CONTENT) // 2}-']


def test_a_part_file_the_server_finds_complete_starts_over_instead_of_failing_at_every_start(server, job, tmp_path):
    (tmp_path / 'model.gguf.part').write_bytes(CONTENT)
    app.assistant_work.fetch(server, tmp_path / 'model.gguf', job)
    assert (tmp_path / 'model.gguf').read_bytes() == CONTENT and StandInServer.ranges == [f'bytes={len(CONTENT)}-', None]
