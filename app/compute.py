"""Hardware-aware compute selection, live telemetry and CUDA OOM fallback.

Two levels of OOM protection:

1. In-process: `ComputeManager.run_with_fallback(fn)` runs `fn("cuda")`; on a
   CUDA out-of-memory error it frees the CUDA cache, reports the fallback and
   re-runs the same call with `fn("cpu")`. `HybridPipeline` uses it per item,
   so a long batch keeps every finished item and continues on the CPU.
2. Engine level: the VoiceStudio engine runs in its own process.
   `is_oom_log_line()` lets `BackendSupervisor` spot an OOM in the engine log;
   it then restarts the engine on the CPU (which also releases all VRAM).
   VoiceStudio checkpoints dubbing and long-form jobs and resumes them.
"""
from __future__ import annotations

import gc
import logging
import os
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

import psutil

log = logging.getLogger(__name__)

# Minimum VRAM for the default OmniVoice model in fp16 plus working memory.
MIN_GPU_MB_FOR_AUTO = 3500
MIN_RAM_GB_FOR_HYBRID = 8

_OOM_SIGNATURES = (
    "cuda out of memory",
    "outofmemoryerror",
    "cuda error: out of memory",
    "cublas_status_alloc_failed",
    "cudnn_status_alloc_failed",
    "failed to allocate memory",
    "cudaerrormemoryallocation",
    "out of memory",  # engine HTTP errors word it generically
)


# --------------------------------------------------------------------------
# OOM detection and cleanup
# --------------------------------------------------------------------------
def is_cuda_oom(exc: BaseException) -> bool:
    """True for torch.cuda.OutOfMemoryError and equivalent allocation failures.

    Matched by class name and message so it needs no torch import and also
    catches ONNX Runtime / CTranslate2 wording.
    """
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if type(exc).__name__ == "OutOfMemoryError":
            return True
        msg = str(exc).lower()
        if any(sig in msg for sig in _OOM_SIGNATURES):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def is_oom_log_line(line: str) -> bool:
    low = line.lower()
    return any(sig in low for sig in _OOM_SIGNATURES)


def free_cuda_memory() -> None:
    """Collect garbage and release cached CUDA blocks, if torch is present."""
    gc.collect()
    try:
        import torch  # noqa: PLC0415

        if torch.cuda.is_available():
            torch.cuda.synchronize()
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception as exc:  # torch missing or the context is already broken
        log.debug("CUDA cache release skipped: %s", exc)


# --------------------------------------------------------------------------
# Hardware inventory and telemetry
# --------------------------------------------------------------------------
@dataclass
class GpuInfo:
    index: int
    name: str
    total_mb: int
    free_mb: int
    used_mb: int = 0
    util_percent: int = 0
    temperature_c: int | None = None
    driver: str = ""


@dataclass
class HardwareProfile:
    cpu_name: str
    physical_cores: int
    logical_cores: int
    ram_total_gb: float
    ram_available_gb: float
    gpus: list[GpuInfo] = field(default_factory=list)
    cuda_runtime: str = ""

    @property
    def has_nvidia(self) -> bool:
        return bool(self.gpus)


class Telemetry:
    """Reads CPU/RAM via psutil and NVIDIA GPUs via NVML (nvidia-ml-py)."""

    def __init__(self) -> None:
        self._nvml = None
        try:
            import pynvml  # noqa: PLC0415  (package nvidia-ml-py)

            pynvml.nvmlInit()
            self._nvml = pynvml
        except Exception as exc:
            log.info("NVML unavailable (%s); GPU telemetry disabled", exc)

    def gpus(self) -> list[GpuInfo]:
        if self._nvml is None:
            return []
        n = self._nvml
        out: list[GpuInfo] = []
        try:
            driver = n.nvmlSystemGetDriverVersion()
            driver = driver.decode() if isinstance(driver, bytes) else driver
            for i in range(n.nvmlDeviceGetCount()):
                h = n.nvmlDeviceGetHandleByIndex(i)
                name = n.nvmlDeviceGetName(h)
                name = name.decode() if isinstance(name, bytes) else name
                mem = n.nvmlDeviceGetMemoryInfo(h)
                try:
                    util = n.nvmlDeviceGetUtilizationRates(h).gpu
                except Exception:
                    util = 0
                try:
                    temp = n.nvmlDeviceGetTemperature(h, n.NVML_TEMPERATURE_GPU)
                except Exception:
                    temp = None
                out.append(GpuInfo(i, name, mem.total // 2**20, mem.free // 2**20, mem.used // 2**20, util, temp, driver))
        except Exception as exc:
            log.warning("NVML query failed: %s", exc)
        return out

    def snapshot(self) -> dict[str, Any]:
        vm = psutil.virtual_memory()
        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_used_gb": round((vm.total - vm.available) / 2**30, 1),
            "ram_total_gb": round(vm.total / 2**30, 1),
            "gpus": self.gpus(),
        }


def _cpu_name() -> str:
    if os.name == "nt":
        try:
            import winreg  # noqa: PLC0415

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    import platform  # noqa: PLC0415

    return platform.processor() or "CPU"


# --------------------------------------------------------------------------
# Execution plan
# --------------------------------------------------------------------------
@dataclass
class ComputePlan:
    mode: str            # requested: auto | gpu | cpu | hybrid
    device: str          # effective neural-inference device: cuda | cpu
    hybrid: bool         # CPU stages run concurrently with GPU inference
    gpu_index: int
    precision: str
    cpu_threads: int
    reason: str

    @property
    def badge(self) -> str:
        if self.device == "cpu":
            return "CPU"
        return "Hybrid" if self.hybrid else "GPU"


class ComputeManager:
    def __init__(self, config, telemetry: Telemetry | None = None):
        self.config = config
        self.telemetry = telemetry or Telemetry()
        self._profile: HardwareProfile | None = None
        self.forced_cpu_reason: str = ""  # set after an OOM fallback

    # -- inventory ----------------------------------------------------
    def profile(self, refresh: bool = False) -> HardwareProfile:
        if self._profile is None or refresh:
            vm = psutil.virtual_memory()
            self._profile = HardwareProfile(
                cpu_name=_cpu_name(),
                physical_cores=psutil.cpu_count(logical=False) or 1,
                logical_cores=psutil.cpu_count(logical=True) or 1,
                ram_total_gb=round(vm.total / 2**30, 1),
                ram_available_gb=round(vm.available / 2**30, 1),
                gpus=self.telemetry.gpus(),
            )
        return self._profile

    # -- planning -----------------------------------------------------
    def plan(self) -> ComputePlan:
        mode = self.config.get("compute.mode", "auto")
        precision = self.config.get("compute.precision", "fp16")
        threads = int(self.config.get("compute.cpu_threads", 0) or 0)
        prof = self.profile()
        threads = threads or prof.physical_cores
        idx = int(self.config.get("compute.gpu_index", 0) or 0)
        gpu = next((g for g in prof.gpus if g.index == idx), prof.gpus[0] if prof.gpus else None)
        idx = gpu.index if gpu else 0

        def cpu_plan(reason: str) -> ComputePlan:
            return ComputePlan(mode, "cpu", False, idx, "fp32" if precision in ("fp16", "bf16") else precision, threads, reason)

        if self.forced_cpu_reason:
            return cpu_plan(self.forced_cpu_reason)
        if mode == "cpu":
            return cpu_plan("CPU only selected in Settings")
        if gpu is None:
            return cpu_plan("No NVIDIA GPU detected")
        if mode == "gpu":
            return ComputePlan(mode, "cuda", False, idx, precision, threads, f"NVIDIA GPU only: {gpu.name}")
        if mode == "hybrid":
            return ComputePlan(mode, "cuda", True, idx, precision, threads, f"Hybrid: {gpu.name} + {threads} CPU threads")
        # auto
        if gpu.total_mb < MIN_GPU_MB_FOR_AUTO:
            return cpu_plan(f"{gpu.name} has {gpu.total_mb} MB VRAM; auto mode needs {MIN_GPU_MB_FOR_AUTO} MB")
        hybrid = prof.ram_total_gb >= MIN_RAM_GB_FOR_HYBRID and prof.physical_cores >= 4
        why = f"Auto: {gpu.name} ({gpu.total_mb} MB)" + (f" + {threads} CPU threads" if hybrid else "")
        return ComputePlan(mode, "cuda", hybrid, idx, precision, threads, why)

    def backend_env(self, plan: ComputePlan) -> dict[str, str]:
        """Environment for the VoiceStudio engine process."""
        env = {
            "OMNIVOICE_DEVICE": plan.device,
            "OMP_NUM_THREADS": str(plan.cpu_threads),
            "MKL_NUM_THREADS": str(plan.cpu_threads),
            "OPENBLAS_NUM_THREADS": str(plan.cpu_threads),
            "OMNIVOICE_SHERPA_ASR_THREADS": str(plan.cpu_threads),
            "VU3INI_COMPUTE_MODE": plan.mode,
            "VU3INI_PRECISION": plan.precision,
            "VU3INI_BATCH_SIZE": str(self.config.get("compute.batch_size", 1)),
        }
        if plan.device == "cuda":
            env["CUDA_VISIBLE_DEVICES"] = str(plan.gpu_index)
            env["CUDA_MODULE_LOADING"] = "LAZY"
            env["OMNIVOICE_DOTS_TTS_PRECISION"] = {"fp16": "fp16", "bf16": "bf16", "int8": "q8_0"}.get(plan.precision, "fp32")
        else:
            # Hide GPUs entirely so no engine allocates VRAM by accident.
            env["CUDA_VISIBLE_DEVICES"] = ""
        return env

    def force_cpu(self, reason: str) -> None:
        self.forced_cpu_reason = reason

    def clear_forced_cpu(self) -> None:
        self.forced_cpu_reason = ""

    # -- in-process fallback -------------------------------------------
    def run_with_fallback(
        self,
        fn: Callable[[str], Any],
        device: str | None = None,
        on_fallback: Callable[[str], None] | None = None,
    ) -> Any:
        """Run fn(device); on CUDA OOM free VRAM and re-run fn("cpu")."""
        device = device or self.plan().device
        if device == "cpu":
            return fn("cpu")
        try:
            return fn(device)
        except BaseException as exc:
            if not is_cuda_oom(exc) or not self.config.get("compute.auto_cpu_fallback", True):
                raise
            msg = "GPU memory is full. Freed the GPU cache and continued this task on the CPU."
            log.warning("%s (%s)", msg, exc)
            free_cuda_memory()
            if on_fallback:
                on_fallback(msg)
            return fn("cpu")


# --------------------------------------------------------------------------
# Hybrid CPU + GPU pipeline
# --------------------------------------------------------------------------
class HybridPipeline:
    """Overlap CPU work with GPU inference.

    `cpu_stage(item)` (decode, resample, VAD, chunking...) runs on a pool of
    CPU threads while `gpu_stage(prepared, device)` runs on one inference
    thread, so item N+1 is prepared while item N is on the GPU. Each GPU
    call goes through `run_with_fallback`; after the first OOM the rest of
    the batch stays on the CPU, and results already produced are kept.
    """

    def __init__(self, manager: ComputeManager, cpu_workers: int | None = None,
                 on_fallback: Callable[[str], None] | None = None):
        self.manager = manager
        self.cpu_workers = max(1, cpu_workers or manager.plan().cpu_threads // 2 or 1)
        self.on_fallback = on_fallback
        self.device = manager.plan().device
        self.fell_back = False

    def _notify(self, msg: str) -> None:
        self.fell_back = True
        self.device = "cpu"
        if self.on_fallback:
            self.on_fallback(msg)

    def run(self, items: Iterable[Any], cpu_stage: Callable[[Any], Any],
            gpu_stage: Callable[[Any, str], Any], progress: Callable[[int, int], None] | None = None) -> list[Any]:
        items = list(items)
        results: list[Any] = [None] * len(items)
        prepared: queue.Queue = queue.Queue(maxsize=self.cpu_workers * 2)
        errors: list[BaseException] = []

        def producer() -> None:
            with ThreadPoolExecutor(self.cpu_workers, thread_name_prefix="vu3ini-cpu") as pool:
                futures = [(i, pool.submit(cpu_stage, it)) for i, it in enumerate(items)]
                for i, fut in futures:
                    try:
                        prepared.put((i, fut.result()))
                    except BaseException as exc:  # surface to the caller
                        errors.append(exc)
                        break
            prepared.put(None)

        t = threading.Thread(target=producer, name="vu3ini-cpu-producer", daemon=True)
        t.start()
        done = 0
        while True:
            entry = prepared.get()
            if entry is None:
                break
            i, data = entry
            results[i] = self.manager.run_with_fallback(
                lambda dev, d=data: gpu_stage(d, dev), device=self.device, on_fallback=self._notify
            )
            done += 1
            if progress:
                progress(done, len(items))
        t.join()
        if errors:
            raise errors[0]
        return results
