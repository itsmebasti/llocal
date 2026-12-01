import app.config
from app.config import api_key


class FakeRegistry:
    """The user's environment in the registry, in memory."""
    HKEY_CURRENT_USER = 'HKCU'
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    def CreateKey(self, root, path):
        registry = self

        class Key:
            def __enter__(self):
                return registry

            def __exit__(self, *arguments):
                return False
        return Key()

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value


def test_ai_the_users_own_environment_variables_are_read_from_the_registry():
    variables = app.config.user_environment()
    assert 'TEMP' in variables and '%' not in variables['TEMP']


def test_the_key_is_made_once_kept_in_the_users_environment_and_read_back(monkeypatch):
    registry = FakeRegistry()
    monkeypatch.setattr(app.config, 'winreg', registry)
    monkeypatch.setattr(app.config, 'announce_environment_change', lambda: None)
    monkeypatch.delenv('LLOCAL_API_KEY')
    made = api_key()
    assert len(made) >= 40 and registry.values == {'LLOCAL_API_KEY': made}
    monkeypatch.delenv('LLOCAL_API_KEY')
    assert api_key() == made
