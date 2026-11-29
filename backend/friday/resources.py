"""Live CPU / RAM / GPU-VRAM snapshot for the HUD and the VRAM guard."""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass

import psutil

log = logging.getLogger(__name__)


@dataclass
class GpuStats:
    name: str
    vram_total_mb: int
    vram_used_mb: int
    vram_free_mb: int
    util_percent: int
    temperature_c: int | None


@dataclass
class ResourceSnapshot:
    cpu_percent: float
    ram_total_mb: int
    ram_used_mb: int
    ram_percent: float
    gpu: GpuStats | None

    def to_dict(self) -> dict:
        return asdict(self)


class _Nvml:
    """Lazy NVML wrapper; degrades to None if no NVIDIA driver is present."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handle = None
        self._failed = False

    def _init(self):
        if self._handle is not None or self._failed:
            return self._handle
        try:
            import pynvml

            pynvml.nvmlInit()
            self._handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception as exc:  # no NVIDIA GPU / driver
            log.warning("NVML unavailable, GPU stats disabled: %s", exc)
            self._failed = True
        return self._handle

    def stats(self) -> GpuStats | None:
        with self._lock:
            handle = self._init()
            if handle is None:
                return None
            import pynvml

            try:
                mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                name = pynvml.nvmlDeviceGetName(handle)
                try:
                    temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
                except pynvml.NVMLError:
                    temp = None
            except pynvml.NVMLError as exc:
                log.warning("NVML query failed: %s", exc)
                return None
            mb = 1024 * 1024
            return GpuStats(
                name=name.decode() if isinstance(name, bytes) else name,
                vram_total_mb=mem.total // mb,
                vram_used_mb=mem.used // mb,
                vram_free_mb=mem.free // mb,
                util_percent=util.gpu,
                temperature_c=temp,
            )


_nvml = _Nvml()


def gpu_stats() -> GpuStats | None:
    return _nvml.stats()


def snapshot() -> ResourceSnapshot:
    vm = psutil.virtual_memory()
    mb = 1024 * 1024
    return ResourceSnapshot(
        cpu_percent=psutil.cpu_percent(interval=None),
        ram_total_mb=vm.total // mb,
        ram_used_mb=(vm.total - vm.available) // mb,
        ram_percent=vm.percent,
        gpu=gpu_stats(),
    )
