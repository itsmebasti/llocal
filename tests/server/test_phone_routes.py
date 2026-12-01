import http.client
import json
import ssl
import threading

import pytest

import app.phone
import app.server
from app.phone import PC_ONLY, access_code
from app.server import phone_server_on


@pytest.fixture(scope='module')
def certificates(tmp_path_factory):
    folder = tmp_path_factory.mktemp('certificates')
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app.phone, 'CERTIFICATES', folder)
        yield folder


@pytest.fixture(scope='module')
def phone_server(certificates):
    httpd = phone_server_on(('127.0.0.1', 0))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_port
    httpd.shutdown()
    httpd.server_close()


def trusting_llocal(certificates):
    """A phone that installed llocal's certificate: it checks the chain and the address like any browser."""
    context = ssl.create_default_context(cafile=certificates / 'llocal-ca.crt')
    return context


def phone_request(port, method, path, key=None, body=None):
    connection = http.client.HTTPSConnection('127.0.0.1', port, timeout=10, context=trusting_llocal(app.phone.CERTIFICATES))
    headers = {'Content-Type': 'application/json', **({'Cookie': f'llocal_key={key}'} if key else {})}
    connection.request(method, path, json.dumps(body) if body is not None else None, headers)
    response = connection.getresponse()
    result = response.status, {name.lower(): value for name, value in response.getheaders()}, response.read()
    connection.close()
    return result


def test_the_phone_link_is_https_and_carries_the_access_code(llocal):
    status = llocal.get('/api/phone').json()
    assert status['port'] == 7880 and status['url'].startswith('https://') and status['url'].endswith(f':7880/?key={access_code()}')
    assert status['certificate'].startswith('https://') and status['certificate'].endswith(':7880/llocal-ca.crt')


def test_a_phone_that_installed_llocals_certificate_connects_without_a_warning_and_anyone_may_fetch_it(phone_server, certificates):
    status, headers, body = phone_request(phone_server, 'GET', '/llocal-ca.crt')
    assert status == 200 and headers['content-type'] == 'application/x-x509-ca-cert'
    assert body == (certificates / 'llocal-ca.crt').read_bytes() and b'BEGIN CERTIFICATE' in body


def test_the_authority_stays_while_the_phone_certificate_is_made_again_at_each_start(certificates):
    authority = (certificates / 'llocal-ca.crt').read_bytes()
    first = (certificates / 'phone.crt').read_bytes()
    app.phone.phone_certificate()
    assert (certificates / 'llocal-ca.crt').read_bytes() == authority and (certificates / 'phone.crt').read_bytes() != first


def test_a_plain_http_request_gets_no_page(phone_server):
    connection = http.client.HTTPConnection('127.0.0.1', phone_server, timeout=10)
    with pytest.raises((http.client.HTTPException, ConnectionError)):
        connection.request('GET', '/')
        connection.getresponse()
    connection.close()


def test_the_access_code_stays_the_same_until_a_new_one_is_made(llocal):
    first = llocal.get('/api/phone').json()['url']
    assert llocal.get('/api/phone').json()['url'] == first
    assert llocal.post('/api/phone/new-code').json()['url'] != first


def test_the_pc_page_is_not_remote(llocal):
    assert llocal.get('/api/client').json() == {'remote': False}


def test_a_phone_without_the_code_is_turned_away(phone_server):
    status, _, body = phone_request(phone_server, 'GET', '/api/chats')
    assert status == 401 and b'Phone link' in body and b'?key=' in body and b'new address' in body


def test_a_wrong_code_in_the_link_is_turned_away(phone_server):
    assert phone_request(phone_server, 'GET', '/?key=guessed')[0] == 401


def test_the_link_sets_the_code_as_a_lasting_http_only_cookie(phone_server):
    status, headers, _ = phone_request(phone_server, 'GET', f'/?key={access_code()}')
    cookie = headers['set-cookie']
    assert status == 303 and headers['location'] == '/'
    assert cookie.startswith(f'llocal_key={access_code()};') and 'HttpOnly' in cookie and 'SameSite=Lax' in cookie and 'Secure' in cookie


def test_a_phone_with_the_code_gets_the_app_as_remote(phone_server):
    status, _, body = phone_request(phone_server, 'GET', '/api/client', access_code())
    assert status == 200 and json.loads(body) == {'remote': True}


def test_a_phone_gets_setup(phone_server):
    status, _, body = phone_request(phone_server, 'GET', '/api/assistant', access_code())
    assert status == 200 and 'models' in json.loads(body)


@pytest.fixture
def pc_launchers(monkeypatch):
    launched = []
    monkeypatch.setattr(app.server, 'open_for_user', launched.append)
    return launched


@pytest.mark.parametrize('path', PC_ONLY)
def test_pc_only_functions_are_refused_to_the_phone(phone_server, pc_launchers, path):
    assert phone_request(phone_server, 'POST', path, access_code(), {'on': True, 'id': 'writer'})[0] == 403
    assert pc_launchers == []


def test_a_new_code_locks_out_the_old_link(phone_server, llocal):
    old = access_code()
    llocal.post('/api/phone/new-code')
    assert phone_request(phone_server, 'GET', '/api/client', old)[0] == 401
    assert phone_request(phone_server, 'GET', '/api/client', access_code())[0] == 200
