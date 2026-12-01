from datetime import datetime
import json
import re

from .config import PICTURES


def picture_name(request_text):
    words = re.sub(r'[^\w\s-]', '', request_text).split()[:6]
    return f"{datetime.now():%Y-%m-%d %H-%M-%S} {' '.join(words)}".strip()


class DiskPictures:
    def names(self):
        PICTURES.mkdir(parents=True, exist_ok=True)
        return sorted((path.stem for path in PICTURES.glob('*.json')), reverse=True)

    def exists(self, name):
        return (PICTURES / f'{name}.json').exists()

    def info(self, name):
        return json.loads((PICTURES / f'{name}.json').read_text(encoding='utf-8'))

    def media(self, name):
        return (PICTURES / f"{name}.{self.info(name)['format']}").read_bytes()

    def save(self, name, media, info):
        PICTURES.mkdir(parents=True, exist_ok=True)
        (PICTURES / f"{name}.{info['format']}").write_bytes(media)
        self.save_info(name, info)

    def save_info(self, name, info):
        (PICTURES / f'{name}.json').write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding='utf-8')

    def remove(self, name):
        (PICTURES / f"{name}.{self.info(name)['format']}").unlink()
        (PICTURES / f'{name}.json').unlink()


class SessionPictures:
    def __init__(self):
        self.entries = {}

    def names(self):
        return sorted(self.entries, reverse=True)

    def exists(self, name):
        return name in self.entries

    def info(self, name):
        return self.entries[name]['info']

    def media(self, name):
        return self.entries[name]['media']

    def save(self, name, media, info):
        self.entries[name] = {'media': media, 'info': info}

    def save_info(self, name, info):
        self.entries[name]['info'] = info

    def remove(self, name):
        del self.entries[name]
