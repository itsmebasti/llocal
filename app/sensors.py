from ctypes import wintypes
import ctypes
import shutil
import struct
import time

from .config import MODELS_DIR, run_hidden

DISK_LOW_GB = 30
from .state import sensor_lock, sensor_state


def sensors():
    with sensor_lock:
        if sensor_state['sources'] is None:
            sensor_state['sources'] = available_sources()
        if time.time() - sensor_state['read'] > 4:
            sensor_state['values'] = {key: value for source in sensor_state['sources'] for key, value in source().items()}
            sensor_state['read'] = time.time()
        return sensor_state['values']


def available_sources():
    sources = [disk_sensors]
    graphics = WindowsGraphics()
    if shutil.which('nvidia-smi'):
        sources.append(gpu_sensors)
    elif graphics.present:
        sensor_state['graphics'] = graphics
        sources.append(windows_gpu_sensors)
    firmware = AsusFirmware()
    if firmware.present:
        sensor_state['asus'] = firmware
        sources.append(asus_sensors)
    meter = ProcessorPower()
    if meter.present:
        sensor_state['processor'] = meter
        sources.append(processor_sensors)
    return sources


def disk_sensors():
    """The free space on the drive the models live on, once it runs low: one model file takes 10 to 20 GB."""
    free = round(shutil.disk_usage(MODELS_DIR.anchor).free / 2**30)
    return {'diskFree': free} if free < DISK_LOW_GB else {}


def gpu_sensors():
    """The graphics card's temperature and power, or that Windows lost it (after a driver error, or in Eco mode): nvidia-smi then fails."""
    result = run_hidden(['nvidia-smi', '--query-gpu=temperature.gpu,power.draw', '--format=csv,noheader,nounits'])
    if result.returncode:
        return {'gpuLost': True}
    temperature, power = (part.strip() for part in result.stdout.split(','))
    return {'gpuTemp': round(float(temperature)), 'gpuPower': round(float(power))}


def windows_gpu_sensors():
    temperature, fan = max(sensor_state['graphics'].readings())
    return {'gpuTemp': temperature, **({'gpuFan': fan} if fan else {})}


def asus_sensors():
    asus = sensor_state['asus']
    return {'cpuTemp': asus.status(0x00120094), 'cpuFan': (asus.status(0x00110013) & 0xFFFF) * 100, 'gpuFan': (asus.status(0x00110014) & 0xFFFF) * 100}


def processor_sensors():
    watts = sensor_state['processor'].watts()
    return {} if watts is None else {'cpuPower': watts}


class ProcessorPower:
    """The processor package's power from Windows' energy meter (Intel RAPL), by the counter's English name so a German Windows finds it too."""

    def __init__(self):
        self.pdh = ctypes.WinDLL('pdh')
        self.query, self.counter = wintypes.HANDLE(), wintypes.HANDLE()
        self.present = (self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) == 0
                        and self.pdh.PdhAddEnglishCounterW(self.query, r'\Energy Meter(rapl_package0_pkg)\Power', None, ctypes.byref(self.counter)) == 0)

    def watts(self):
        # Note: the first collection has nothing to compare with and reads as invalid; the next ones read milliwatts.
        self.pdh.PdhCollectQueryData(self.query)
        value = CounterValue()
        valid = self.pdh.PdhGetFormattedCounterValue(self.counter, 0x200, None, ctypes.byref(value)) == 0
        return round(value.double / 1000) if valid else None


class WindowsGraphics:
    """Every graphics adapter's temperature and fan as Windows' D3DKMT interface reports them (what Task Manager shows): any vendor, no admin rights."""

    def __init__(self):
        self.gdi32 = ctypes.WinDLL('gdi32')
        listing = AdapterList()
        self.gdi32.D3DKMTEnumAdapters2(ctypes.byref(listing))
        adapters = (AdapterEntry * listing.count)()
        listing.adapters = adapters
        self.gdi32.D3DKMTEnumAdapters2(ctypes.byref(listing))
        self.handles = [adapter.handle for adapter in adapters if adapter.handle and self.read(adapter.handle)]
        self.present = bool(self.handles)

    def read(self, handle):
        data = AdapterPerformance()
        query = AdapterQuery(handle, ADAPTER_PERFORMANCE_DATA, ctypes.cast(ctypes.byref(data), ctypes.c_void_p), ctypes.sizeof(data))
        answered = self.gdi32.D3DKMTQueryAdapterInfo(ctypes.byref(query)) == 0 and data.temperature
        return (round(data.temperature / 10), data.fan) if answered else None

    def readings(self):
        return [reading for reading in map(self.read, self.handles) if reading]


ADAPTER_PERFORMANCE_DATA = 62


class Luid(ctypes.Structure):
    _fields_ = [('low', wintypes.DWORD), ('high', wintypes.LONG)]


class AdapterEntry(ctypes.Structure):
    _fields_ = [('handle', wintypes.UINT), ('luid', Luid), ('sources', wintypes.ULONG), ('precise_present_regions', wintypes.BOOL)]


class AdapterList(ctypes.Structure):
    _fields_ = [('count', wintypes.ULONG), ('adapters', ctypes.POINTER(AdapterEntry))]


class AdapterPerformance(ctypes.Structure):
    _fields_ = [('adapter_index', wintypes.UINT), ('memory_frequency', ctypes.c_ulonglong), ('max_memory_frequency', ctypes.c_ulonglong),
                ('max_memory_frequency_overclocked', ctypes.c_ulonglong), ('memory_bandwidth', ctypes.c_ulonglong), ('pcie_bandwidth', ctypes.c_ulonglong),
                ('fan', wintypes.ULONG), ('power', wintypes.ULONG), ('temperature', wintypes.ULONG), ('power_state_override', ctypes.c_ubyte)]


class AdapterQuery(ctypes.Structure):
    _fields_ = [('adapter', wintypes.UINT), ('kind', wintypes.UINT), ('data', ctypes.c_void_p), ('size', wintypes.UINT)]


class CounterValue(ctypes.Structure):
    _fields_ = [('status', wintypes.DWORD), ('padding', wintypes.DWORD), ('double', ctypes.c_double)]


class AsusFirmware:
    """Reads status values from ASUS's ACPI device the way G-Helper does; only DSTS (get status) calls, nothing is changed."""

    def __init__(self):
        self.kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel32.CreateFileW.restype = wintypes.HANDLE
        self.kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.kernel32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                                  ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        self.handle = self.kernel32.CreateFileW(r'\\.\ATKACPI', 0xC0000000, 3, None, 3, 0, None)
        self.present = self.handle not in (None, ctypes.c_void_p(-1).value)

    def status(self, device_id):
        request = struct.pack('<III', 0x53545344, 8, device_id) + bytes(4)
        output = ctypes.create_string_buffer(16)
        returned = wintypes.DWORD()
        self.kernel32.DeviceIoControl(self.handle, 0x0022240C, request, len(request), output, len(output), ctypes.byref(returned), None)
        return struct.unpack('<i', output.raw[:4])[0] - 65536
