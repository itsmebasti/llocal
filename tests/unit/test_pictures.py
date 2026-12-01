import re

import pytest
from hypothesis import given, strategies as strategy

from app.pictures import DiskPictures, SessionPictures, picture_name

FORBIDDEN_IN_FILE_NAMES = set('<>:"/\\|?*')


@given(strategy.text(max_size=200))
def test_a_picture_name_is_a_safe_file_name(request_text):
    name = picture_name(request_text)
    assert not FORBIDDEN_IN_FILE_NAMES & set(name)
    assert name == name.strip() and not name.endswith('.')


@given(strategy.text(max_size=200))
def test_a_picture_name_is_the_time_and_at_most_six_words(request_text):
    name = picture_name(request_text)
    assert re.match(r'\d{4}-\d\d-\d\d \d\d-\d\d-\d\d', name)
    assert len(name[19:].split()) <= 6


def test_a_picture_name_keeps_the_first_words_of_the_request():
    assert picture_name('A red fox, jumping over the fence at dawn!')[20:] == 'A red fox jumping over the'


@pytest.fixture(params=['disk', 'session'])
def store(request, data_folders):
    return DiskPictures() if request.param == 'disk' else SessionPictures()


def test_a_saved_picture_reads_back(store):
    store.save('2026-10-28 10-00-00 fox', b'\x89PNG fox', {'format': 'png', 'caption': 'A fox.'})
    assert store.exists('2026-10-28 10-00-00 fox')
    assert store.media('2026-10-28 10-00-00 fox') == b'\x89PNG fox'
    assert store.info('2026-10-28 10-00-00 fox') == {'format': 'png', 'caption': 'A fox.'}


def test_names_are_newest_first(store):
    for name in ('2026-10-01 09-00-00 b', '2026-10-03 09-00-00 c', '2026-10-02 09-00-00 a'):
        store.save(name, b'', {'format': 'png'})
    assert store.names() == ['2026-10-03 09-00-00 c', '2026-10-02 09-00-00 a', '2026-10-01 09-00-00 b']


def test_changing_the_info_keeps_the_media(store):
    store.save('clip', b'mp4 bytes', {'format': 'mp4', 'caption': 'old'})
    store.save_info('clip', {'format': 'mp4', 'caption': 'new'})
    assert store.info('clip')['caption'] == 'new' and store.media('clip') == b'mp4 bytes'


def test_a_removed_picture_is_gone(store):
    store.save('gone', b'gif', {'format': 'gif'})
    store.save('kept', b'png', {'format': 'png'})
    store.remove('gone')
    assert not store.exists('gone') and store.names() == ['kept']


def test_disk_pictures_lie_next_to_their_json_sidecar(data_folders):
    DiskPictures().save('fox', b'png', {'format': 'png', 'caption': 'Fuchs'})
    folder = data_folders / 'pictures'
    assert sorted(path.name for path in folder.iterdir()) == ['fox.json', 'fox.png']
