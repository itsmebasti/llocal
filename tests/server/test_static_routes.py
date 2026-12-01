import http.client

import re

import pytest

from app.config import HERE


def test_the_page_is_served_at_the_root(llocal):
    response = llocal.get('/')
    assert response.status == 200 and response.headers['content-type'].startswith('text/html')
    import app.server
    page = re.sub(rb'\?v=\d+', b'', response.body).replace(f'{app.server.SWAP}/v1'.encode(), b'LLAMA_SWAP_ADDRESS')
    assert page == (HERE / 'web' / 'index.html').read_bytes()


@pytest.mark.parametrize('path, content_type', [('/web/app.js', 'application/javascript'), ('/web/app.css', 'text/css'),
                                                ('/vendor/xterm.js', 'application/javascript'), ('/vendor/xterm.css', 'text/css')])
def test_scripts_and_styles_are_served_with_their_type(llocal, path, content_type):
    response = llocal.get(path)
    assert response.status == 200 and response.headers['content-type'] == content_type and response.body == (HERE / path[1:]).read_bytes()


def test_the_icon_is_served(llocal):
    response = llocal.get('/icon.png')
    assert response.status == 200 and response.headers['content-type'] == 'image/png'


def test_api_answers_are_never_cached(llocal):
    assert llocal.get('/api/jobs').headers['cache-control'] == 'no-store'


def test_an_unknown_address_answers_404(llocal):
    assert llocal.get('/api/nothing').status == 404
    assert llocal.post('/api/nothing').status == 404


def test_a_request_with_missing_fields_answers_an_error(llocal):
    response = llocal.post('/api/history', {'mode': 'chat'})
    assert response.status == 500 and 'error' in response.json()


@pytest.mark.parametrize('path', ['/web/../models.yaml', '/vendor/../llocal.py', '/web/..%2f..%2fREADME.md'])
def test_a_path_that_climbs_out_of_web_never_serves_a_project_file(llocal, path):
    try:
        response = llocal.get(path)
    except http.client.RemoteDisconnected:
        return
    assert response.status == 404


def test_a_missing_web_file_answers_404(llocal):
    assert llocal.get('/web/missing.js').status == 404


def test_the_pages_own_files_are_never_cached_so_f5_shows_a_change(llocal):
    assert llocal.get('/web/app.js').headers['cache-control'] == 'no-store'
    assert llocal.get('/web/app.css').headers['cache-control'] == 'no-store'
    assert llocal.get('/vendor/xterm.js').headers['cache-control'] == 'max-age=31536000, immutable'


def test_the_pages_own_files_are_linked_with_their_change_time_so_a_changed_file_is_fetched(llocal):
    body = llocal.get('/').body.decode('utf-8')
    for name in ('app.css', 'app.js'):
        assert f'/web/{name}?v={(HERE / "web" / name).stat().st_mtime_ns}"' in body
    assert llocal.get('/web/app.js?v=123').status == 200


@pytest.mark.parametrize('method, path, headers', [
    ('GET', '/api/models', {'Host': 'some-website.example'}),
    ('POST', '/api/history', {'Origin': 'https://some-website.example'}),
    ('POST', '/api/history', {'Sec-Fetch-Site': 'cross-site'}),
    ('POST', '/api/history', {'Origin': 'null'})])
def test_llocal_refuses_requests_web_sites_make(llocal, method, path, headers):
    assert llocal.request(method, path, {'mode': 'chat', 'text': 'from a web site'} if method == 'POST' else None, headers=headers).status == 403


def test_llocals_own_page_programs_and_the_phone_by_ip_still_get_through(llocal):
    own = f'http://127.0.0.1:{llocal.port}'
    assert llocal.request('POST', '/api/history', {'mode': 'chat', 'text': 'own page'}, headers={'Origin': own, 'Sec-Fetch-Site': 'same-origin'}).status == 200
    assert llocal.request('POST', '/api/history', {'mode': 'chat', 'text': 'a program'}).status == 200
    assert llocal.request('GET', '/api/models', headers={'Host': f'192.168.0.23:{llocal.port}'}).status == 200
    assert llocal.request('GET', '/', headers={'Sec-Fetch-Site': 'cross-site', 'Host': f'localhost:{llocal.port}'}).status == 200


def test_the_page_shows_llama_swaps_address_for_other_programs(llocal):
    import app.server
    assert f'<code>{app.server.SWAP}/v1</code>' in llocal.get('/').body.decode('utf-8')


def test_a_link_from_a_chat_opens_in_the_default_browser_but_only_web_links(llocal, monkeypatch):
    import app.server
    opened = []
    monkeypatch.setattr(app.server, 'open_for_user', opened.append)
    assert llocal.post('/api/open-url', {'url': 'https://example.com/docs?x=1&y=2'}).json() == {'ok': True}
    assert llocal.post('/api/open-url', {'url': 'javascript:alert(1)'}).status == 400
    assert opened == [['explorer', 'https://example.com/docs?x=1&y=2']]
