"""The status bar reads only the sources this PC has: nvidia-smi or else Windows' own adapter data for the graphics card, ASUS's firmware for
temperatures and fans, Windows' energy meter for the processor's power."""
import shutil
from types import SimpleNamespace
import time

import app.sensors
from app.sensors import sensors
from app.state import sensor_state


def this_pc(monkeypatch, nvidia, asus, meter=False, windows_graphics=False):
    sensor_state.update({'read': 0, 'values': {}, 'asus': None, 'processor': None, 'graphics': None, 'sources': None})

    class Graphics:
        present = windows_graphics

        def readings(self):
            return [(41, 0), (63, 2400)]

    monkeypatch.setattr(app.sensors, 'WindowsGraphics', Graphics)
    monkeypatch.setattr(app.sensors.shutil, 'disk_usage', lambda path: SimpleNamespace(free=400 * 2**30))
    monkeypatch.setattr(shutil, 'which', lambda name: 'C:/nvidia-smi.exe' if nvidia and name == 'nvidia-smi' else None)
    monkeypatch.setattr(app.sensors, 'gpu_sensors', lambda: {'gpuTemp': 50, 'gpuPower': 40})

    class Firmware:
        present = asus

        def status(self, device_id):
            return {0x00120094: 55, 0x00110013: 21, 0x00110014: 20}[device_id]

    monkeypatch.setattr(app.sensors, 'AsusFirmware', Firmware)

    class Meter:
        present = meter
        readings = iter([None, 34])

        def watts(self):
            return next(self.readings)

    monkeypatch.setattr(app.sensors, 'ProcessorPower', Meter)


def test_a_pc_without_nvidia_smi_or_asus_firmware_has_no_readings(monkeypatch):
    this_pc(monkeypatch, nvidia=False, asus=False)
    assert sensors() == {}


def test_only_the_sources_present_are_read(monkeypatch):
    this_pc(monkeypatch, nvidia=True, asus=False)
    assert sensors() == {'gpuTemp': 50, 'gpuPower': 40}


def test_asus_fan_speeds_are_reported_in_rpm(monkeypatch):
    this_pc(monkeypatch, nvidia=False, asus=True)
    assert sensors() == {'cpuTemp': 55, 'cpuFan': 2100, 'gpuFan': 2000}


def test_the_processor_power_shows_once_the_energy_meter_has_two_samples(monkeypatch):
    this_pc(monkeypatch, nvidia=True, asus=False, meter=True)
    assert sensors() == {'gpuTemp': 50, 'gpuPower': 40}
    sensor_state['read'] = 0
    assert sensors() == {'gpuTemp': 50, 'gpuPower': 40, 'cpuPower': 34}


def test_ai_this_pc_reads_its_processor_power_in_watts():
    meter = app.sensors.ProcessorPower()
    if not meter.present:
        return
    meter.watts()
    time.sleep(1)
    assert 1 <= meter.watts() <= 250


def test_the_free_disk_space_shows_once_it_runs_low(monkeypatch):
    this_pc(monkeypatch, nvidia=False, asus=False)
    monkeypatch.setattr(app.sensors.shutil, 'disk_usage', lambda path: SimpleNamespace(free=12 * 2**30))
    assert sensors() == {'diskFree': 12}


def test_a_graphics_card_without_nvidia_smi_is_read_through_windows_hottest_first(monkeypatch):
    this_pc(monkeypatch, nvidia=False, asus=False, windows_graphics=True)
    assert sensors() == {'gpuTemp': 63, 'gpuFan': 2400}


def test_nvidia_smi_stays_the_graphics_cards_source_where_it_exists_since_it_gives_watts(monkeypatch):
    this_pc(monkeypatch, nvidia=True, asus=False, windows_graphics=True)
    assert sensors() == {'gpuTemp': 50, 'gpuPower': 40}


def test_ai_windows_reports_this_pcs_graphics_adapters_temperatures():
    from app.sensors import WindowsGraphics
    graphics = WindowsGraphics()
    assert graphics.present and all(0 < temperature < 110 for temperature, fan in graphics.readings())


LOST = SimpleNamespace(returncode=4, stdout='NVIDIA-SMI has failed because you do not have sufficient permissions. Please try running as an administrator.\n')


def test_a_graphics_card_windows_lost_shows_as_lost_instead_of_readings(monkeypatch):
    monkeypatch.setattr(app.sensors, 'run_hidden', lambda command: LOST)
    assert app.sensors.gpu_sensors() == {'gpuLost': True}
    monkeypatch.setattr(app.sensors, 'run_hidden', lambda command: SimpleNamespace(returncode=0, stdout='52, 39.55\n'))
    assert app.sensors.gpu_sensors() == {'gpuTemp': 52, 'gpuPower': 40}


def test_a_lost_graphics_card_has_no_memory_reading(monkeypatch):
    import app.models
    monkeypatch.setattr(shutil, 'which', lambda name: 'C:/nvidia-smi.exe')
    monkeypatch.setattr(app.models, 'run_hidden', lambda command: LOST)
    assert app.models.gpu_now() is None


def test_a_job_that_fails_while_the_graphics_card_is_lost_says_so_instead_of_a_bare_http_error(monkeypatch):
    import app.models
    monkeypatch.setattr(shutil, 'which', lambda name: 'C:/nvidia-smi.exe')
    monkeypatch.setattr(app.models, 'run_hidden', lambda command: LOST)
    assert 'graphics card is not reachable' in app.models.failure_text(RuntimeError('HTTP Error 500: Internal Server Error'))
    monkeypatch.setattr(app.models, 'run_hidden', lambda command: SimpleNamespace(returncode=0, stdout='1000, 16376\n'))
    assert app.models.failure_text(RuntimeError('HTTP Error 500: Internal Server Error')) == 'HTTP Error 500: Internal Server Error'
