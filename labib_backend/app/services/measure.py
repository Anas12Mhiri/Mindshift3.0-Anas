"""Mesure RÉELLE de l'énergie GPU pendant une exécution locale, via nvidia-smi.

Un fil d'exécution relève la puissance de toutes les cartes NVIDIA toutes les 0,2 s ;
l'énergie est l'intégrale de la puissance sur la durée (méthode des trapèzes).
Limites : seule la carte graphique est mesurée (pas le CPU ni la RAM), et toute
autre activité du GPU pendant la requête est incluse.
"""
import shutil
import subprocess
import threading
import time

from app.config import settings


def gpu_meter_available() -> bool:
    return settings.measure_gpu_energy and shutil.which(settings.nvidia_smi_path) is not None


def _read_power_w() -> float | None:
    try:
        out = subprocess.run([settings.nvidia_smi_path, "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2)
        values = [float(x) for x in out.stdout.split() if x.replace(".", "", 1).isdigit()]
        return sum(values) if values else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


class GpuEnergyMeter:
    """Utilisation : with GpuEnergyMeter() as m: ... ; puis m.result()"""

    def __init__(self, interval: float = 0.2):
        self.interval = interval
        self.samples: list[tuple[float, float]] = []
        self._stop = threading.Event()
        self._thread = None
        self.enabled = gpu_meter_available()

    def _loop(self):
        while not self._stop.is_set():
            w = _read_power_w()
            if w is not None:
                self.samples.append((time.perf_counter(), w))
            self._stop.wait(self.interval)

    def __enter__(self):
        if self.enabled:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc):
        if self._thread:
            self._stop.set()
            self._thread.join(timeout=3)

    def result(self) -> dict | None:
        if len(self.samples) < 2:
            return None
        joules = sum((t2 - t1) * (w1 + w2) / 2 for (t1, w1), (t2, w2) in zip(self.samples, self.samples[1:]))
        duration = self.samples[-1][0] - self.samples[0][0]
        return {
            "energy_wh": joules / 3600,
            "mean_power_w": joules / duration if duration else None,
            "duration_s": duration,
            "samples": len(self.samples),
            "scope": "GPU only (nvidia-smi)",
        }
