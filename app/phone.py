from pathlib import Path
import os
import secrets
import shutil
import socket
import subprocess

from .config import APP_DATA, PHONE_PORT, SETTINGS, read_settings, write_settings
from .state import access, phone

CERTIFICATES = APP_DATA / 'certificates'
# Note: Git for Windows brings openssl; llocal needs Git anyway for its config history.
OPENSSL = shutil.which('openssl') or str(Path(os.environ['ProgramFiles']) / 'Git' / 'usr' / 'bin' / 'openssl.exe')
AUTHORITY_DAYS = 3650
CERTIFICATE_DAYS = 397


def access_code():
    stamp = SETTINGS.stat().st_mtime_ns if SETTINGS.exists() else None
    if stamp != access['stamp']:
        settings = read_settings()
        if not settings.get('accessCode'):
            settings['accessCode'] = secrets.token_urlsafe(12)
            write_settings(settings)
        access.update(stamp=SETTINGS.stat().st_mtime_ns, code=settings['accessCode'])
    return access['code']


def network_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        # Note: connecting a UDP socket sends nothing; it only picks the address Windows would use on the local network.
        probe.connect(('192.168.0.1', 9))
        return probe.getsockname()[0]


def phone_status():
    address = f'https://{network_address()}:{PHONE_PORT}'
    return {'url': f'{address}/?key={access_code()}', 'certificate': f'{address}/llocal-ca.crt', 'port': PHONE_PORT}


def phone_certificate():
    """llocal's own certificate authority, made once, so a phone that installed it keeps trusting llocal; and a certificate for this PC's network
    address signed by it, made again at each start, so a new address from the router is covered. Returns the phone server's certificate and key."""
    CERTIFICATES.mkdir(parents=True, exist_ok=True)
    authority, authority_key = CERTIFICATES / 'llocal-ca.crt', CERTIFICATES / 'llocal-ca.key'
    if not authority.exists():
        openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-sha256', '-days', AUTHORITY_DAYS, '-keyout', authority_key, '-out', authority,
                '-subj', f'/CN=llocal on {socket.gethostname()}', '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign')
    certificate, key, request, extensions = (CERTIFICATES / name for name in ('phone.crt', 'phone.key', 'phone.csr', 'phone.ext'))
    extensions.write_text(f'subjectAltName=IP:{network_address()},IP:127.0.0.1,DNS:localhost,DNS:{socket.gethostname()}\n'
                          'basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n', encoding='utf-8')
    openssl('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', key, '-out', request, '-subj', '/CN=llocal')
    openssl('x509', '-req', '-sha256', '-days', CERTIFICATE_DAYS, '-in', request, '-CA', authority, '-CAkey', authority_key, '-CAcreateserial',
            '-extfile', extensions, '-out', certificate)
    return certificate, key


def authority_certificate():
    return (CERTIFICATES / 'llocal-ca.crt').read_bytes()


def openssl(*arguments):
    subprocess.run([OPENSSL, *map(str, arguments)], check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def new_access_code():
    write_settings({**read_settings(), 'accessCode': secrets.token_urlsafe(12)})


PC_ONLY = ('/agent/', '/api/features/', '/api/open-swap-page', '/api/pictures/open-folder', '/api/fullscreen', '/api/settings/save', '/api/open-url')
