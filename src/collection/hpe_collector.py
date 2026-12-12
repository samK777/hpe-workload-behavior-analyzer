# -*- coding: utf-8 -*-


import os
import sys
import csv
import time
import platform
import argparse
import threading
import subprocess
from datetime import datetime

import psutil


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_INTERVAL = 1.0

DEFAULT_PROCESS_INTERVAL = 5.0

DEFAULT_DURATION = 300

IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

# ------------------------------------------------------------
# Cross-platform default output directory.
# On Windows this keeps the original D:\HPE\... layout if that
# drive exists, otherwise (and on macOS/Linux) it falls back to
# a folder under the user's home directory, which always exists
# and is always writable.
# ------------------------------------------------------------

def _default_output_dir():

    if IS_WINDOWS:

        windows_path = r"D:\HPE\workload-ai-agent\data\raw"

        if os.path.exists("D:\\"):

            return windows_path

    return os.path.join(
        os.path.expanduser("~"),
        "HPE",
        "workload-ai-agent",
        "data",
        "raw",
    )


DEFAULT_OUTPUT_DIR = _default_output_dir()


WORKLOAD_TYPES = [
    "normal",
    "cpu_intensive",
    "gpu_intensive",
    "memory_intensive",
    "disk_intensive",
    "network_intensive",
    "mixed",
    "bursty",
    "stress",
]


# ============================================================
# GPU SAMPLER
# ============================================================
# Best-effort GPU utilization via Windows' native "GPU Engine"
# performance counters - the same source Task Manager's GPU column
# reads from. Works for any vendor (AMD/Intel/NVIDIA integrated or
# discrete), unlike nvidia-smi/pynvml which are NVIDIA-only.
#
# Polls on its own background thread at a coarser interval than
# system sampling, because spawning a PowerShell process (~200-400ms)
# on every 0.5s system sample would itself starve the collector's
# main sampling loop - the same class of self-inflicted overload bug
# already fixed in cpu_intensive's worker count. The main loop only
# ever reads the last cached value, never blocks on it.
#
# No-op (always returns 0.0) on macOS/Linux, where this counter set
# does not exist - keeps the collector working unchanged there.

class GpuSampler:

    POLL_INTERVAL_S = 2.0

    # Sums the "Utilization Percentage" of every 3D-engine instance
    # across every process - an approximation of overall GPU busy-ness
    # (mirrors, but does not exactly replicate, Task Manager's GPU%).
    _PS_COMMAND = (
        "(Get-Counter '\\GPU Engine(*engtype_3D)\\Utilization Percentage' "
        "-ErrorAction SilentlyContinue).CounterSamples | "
        "Measure-Object -Property CookedValue -Sum | "
        "Select-Object -ExpandProperty Sum"
    )

    def __init__(self):

        self._value = 0.0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None

        if IS_WINDOWS:

            self._thread = threading.Thread(
                target=self._poll_loop,
                name="gpu-sampler",
                daemon=True,
            )
            self._thread.start()

    def _poll_loop(self):

        while not self._stop_event.is_set():

            try:

                result = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", self._PS_COMMAND],
                    capture_output=True,
                    text=True,
                    timeout=self.POLL_INTERVAL_S * 3,
                )

                raw = (result.stdout or "").strip()
                value = max(0.0, min(float(raw), 100.0)) if raw else 0.0

                with self._lock:
                    self._value = value

            except Exception:

                # GPU sampling is best-effort - any failure (no GPU
                # Engine counter set, PowerShell unavailable, timeout)
                # just leaves the last known value in place.
                pass

            self._stop_event.wait(self.POLL_INTERVAL_S)

    def sample(self):

        with self._lock:
            return round(self._value, 2)

    def stop(self):

        self._stop_event.set()

        if self._thread is not None:
            self._thread.join(timeout=3)


# ============================================================
# SYSTEM COLLECTOR
# ============================================================

class SystemCollector:

    def __init__(self, output_file):

        self.output_file = output_file

        self.previous_disk = (
            psutil.disk_io_counters()
        )

        self.previous_network = (
            psutil.net_io_counters()
        )

        self.previous_time = (
            time.monotonic()
        )

        self.sample_number = 0

        self.file = None

        self.writer = None

        self.gpu_sampler = GpuSampler()


    # ========================================================
    # INITIALIZE
    # ========================================================

    def initialize(self):

        self.file = open(
            self.output_file,
            "w",
            newline="",
            encoding="utf-8"
        )

        fields = [

            "timestamp",
            "sample_number",

            "experiment_id",
            "workload_id",
            "workload_type",

            "elapsed_seconds",

            # CPU
            "cpu_percent",
            "cpu_frequency_mhz",
            "load_1m",
            "cpu_core_avg",
            "cpu_core_max",

            # GPU (Windows only - "GPU Engine" perf counters; 0.0 on
            # macOS/Linux, where this counter set does not exist)
            "gpu_percent",

            # Memory
            "memory_percent",
            "memory_used_mb",
            "memory_available_mb",
            "memory_cached_mb",

            "swap_percent",
            "swap_used_mb",

            # Disk
            "disk_read_mbps",
            "disk_write_mbps",
            "disk_usage_percent",

            # Network
            "network_rx_mbps",
            "network_tx_mbps",

            "network_packets_sent",
            "network_packets_recv",

            "network_errors_in",
            "network_errors_out",

            "network_drops_in",
            "network_drops_out",

        ]

        self.writer = csv.DictWriter(
            self.file,
            fieldnames=fields
        )

        self.writer.writeheader()


    # ========================================================
    # DISK RATE
    # ========================================================

    def get_disk_rate(self, elapsed):

        current = psutil.disk_io_counters()

        if (
            current is None
            or self.previous_disk is None
        ):

            return 0.0, 0.0


        read_bytes = (
            current.read_bytes
            - self.previous_disk.read_bytes
        )

        write_bytes = (
            current.write_bytes
            - self.previous_disk.write_bytes
        )


        self.previous_disk = current


        read_mbps = (
            read_bytes
            / elapsed
            / (1024 ** 2)
        )

        write_mbps = (
            write_bytes
            / elapsed
            / (1024 ** 2)
        )


        return (

            round(
                max(read_mbps, 0),
                4
            ),

            round(
                max(write_mbps, 0),
                4
            )

        )


    # ========================================================
    # NETWORK RATE
    # ========================================================

    def get_network_rate(self, elapsed):

        current = psutil.net_io_counters()

        if (
            current is None
            or self.previous_network is None
        ):

            return 0.0, 0.0


        rx_bytes = (
            current.bytes_recv
            - self.previous_network.bytes_recv
        )

        tx_bytes = (
            current.bytes_sent
            - self.previous_network.bytes_sent
        )


        self.previous_network = current


        rx_mbps = (
            rx_bytes
            / elapsed
            / (1024 ** 2)
        )

        tx_mbps = (
            tx_bytes
            / elapsed
            / (1024 ** 2)
        )


        return (

            round(
                max(rx_mbps, 0),
                4
            ),

            round(
                max(tx_mbps, 0),
                4
            )

        )


    # ========================================================
    # COLLECT SYSTEM SAMPLE
    # ========================================================

    def collect(
        self,
        experiment_id,
        workload_id,
        workload_type
    ):

        start = time.monotonic()


        # ----------------------------------------------------
        # ELAPSED
        # ----------------------------------------------------

        elapsed = (
            start
            - self.previous_time
        )

        if elapsed <= 0:

            elapsed = 1.0


        self.previous_time = start

        self.sample_number += 1


        timestamp = (
            datetime.now()
            .isoformat(
                timespec="milliseconds"
            )
        )


        # ====================================================
        # CPU
        # ====================================================

        cpu_percent = (
            psutil.cpu_percent(
                interval=None
            )
        )


        # cpu_freq() is unreliable/unavailable on many Macs
        # (especially Apple Silicon) - guard against None or
        # an exception instead of assuming it always works.
        try:

            freq = psutil.cpu_freq()

        except Exception:

            freq = None


        if freq and freq.current:

            cpu_frequency = round(
                freq.current,
                2
            )

        else:

            cpu_frequency = 0.0


        cores = psutil.cpu_percent(
            interval=None,
            percpu=True
        )


        if cores:

            cpu_core_avg = round(
                sum(cores)
                / len(cores),
                2
            )

            cpu_core_max = round(
                max(cores),
                2
            )

        else:

            cpu_core_avg = 0.0
            cpu_core_max = 0.0


        # ====================================================
        # LOAD
        # ====================================================
        # getloadavg() works natively on macOS and Linux, but
        # does not exist on Windows - keep the same fallback.

        try:

            load_1m = round(
                psutil.getloadavg()[0],
                2
            )

        except (
            AttributeError,
            OSError
        ):

            load_1m = 0.0


        # ====================================================
        # MEMORY
        # ====================================================

        memory = (
            psutil.virtual_memory()
        )


        memory_percent = (
            memory.percent
        )


        memory_used_mb = round(
            memory.used
            / (1024 ** 2),
            2
        )


        memory_available_mb = round(
            memory.available
            / (1024 ** 2),
            2
        )


        # "cached" does not exist in psutil's macOS memory
        # stats (it's a Linux-only field) - the getattr default
        # already covers this, kept as-is for clarity.

        memory_cached_mb = round(
            getattr(
                memory,
                "cached",
                0
            )
            / (1024 ** 2),
            2
        )


        # ====================================================
        # SWAP
        # ====================================================

        swap = (
            psutil.swap_memory()
        )


        swap_percent = (
            swap.percent
        )


        swap_used_mb = round(
            swap.used
            / (1024 ** 2),
            2
        )


        # ====================================================
        # DISK
        # ====================================================

        disk_read, disk_write = (
            self.get_disk_rate(
                elapsed
            )
        )


        try:

            # os.sep is "/" on macOS/Linux and "\\" on Windows,
            # so os.path.abspath(os.sep) already resolves to
            # the correct root ("/" or "C:\\") on every platform.
            disk_usage = (
                psutil.disk_usage(
                    os.path.abspath(
                        os.sep
                    )
                )
            )

            disk_usage_percent = (
                disk_usage.percent
            )

        except Exception:

            disk_usage_percent = 0.0


        # ====================================================
        # NETWORK
        # ====================================================

        network_rx, network_tx = (
            self.get_network_rate(
                elapsed
            )
        )


        network = (
            psutil.net_io_counters()
        )


        if network:

            packets_sent = (
                network.packets_sent
            )

            packets_recv = (
                network.packets_recv
            )

            errors_in = (
                network.errin
            )

            errors_out = (
                network.errout
            )

            drops_in = (
                network.dropin
            )

            drops_out = (
                network.dropout
            )

        else:

            packets_sent = 0
            packets_recv = 0

            errors_in = 0
            errors_out = 0

            drops_in = 0
            drops_out = 0


        # ====================================================
        # WRITE
        # ====================================================

        row = {

            "timestamp":
                timestamp,

            "sample_number":
                self.sample_number,

            "experiment_id":
                experiment_id,

            "workload_id":
                workload_id,

            "workload_type":
                workload_type,

            "elapsed_seconds":
                round(
                    elapsed,
                    4
                ),

            "cpu_percent":
                round(
                    cpu_percent,
                    2
                ),

            "cpu_frequency_mhz":
                cpu_frequency,

            "load_1m":
                load_1m,

            "cpu_core_avg":
                cpu_core_avg,

            "cpu_core_max":
                cpu_core_max,

            "gpu_percent":
                self.gpu_sampler.sample(),

            "memory_percent":
                round(
                    memory_percent,
                    2
                ),

            "memory_used_mb":
                memory_used_mb,

            "memory_available_mb":
                memory_available_mb,

            "memory_cached_mb":
                memory_cached_mb,

            "swap_percent":
                round(
                    swap_percent,
                    2
                ),

            "swap_used_mb":
                swap_used_mb,

            "disk_read_mbps":
                disk_read,

            "disk_write_mbps":
                disk_write,

            "disk_usage_percent":
                round(
                    disk_usage_percent,
                    2
                ),

            "network_rx_mbps":
                network_rx,

            "network_tx_mbps":
                network_tx,

            "network_packets_sent":
                packets_sent,

            "network_packets_recv":
                packets_recv,

            "network_errors_in":
                errors_in,

            "network_errors_out":
                errors_out,

            "network_drops_in":
                drops_in,

            "network_drops_out":
                drops_out,

        }


        self.writer.writerow(row)

        self.file.flush()


    # ========================================================
    # CLOSE
    # ========================================================

    def close(self):

        if self.file:

            self.file.close()

        self.gpu_sampler.stop()


# ============================================================
# PROCESS COLLECTOR
# ============================================================

class ProcessCollector:

    def __init__(self, output_file):

        self.output_file = output_file

        self.file = None

        self.writer = None

        self.stop_event = (
            threading.Event()
        )


    # ========================================================
    # INITIALIZE
    # ========================================================

    def initialize(self):

        self.file = open(
            self.output_file,
            "w",
            newline="",
            encoding="utf-8"
        )


        fields = [

            "timestamp",
            "sample_number",

            "experiment_id",
            "workload_id",
            "workload_type",

            "pid",
            "process_name",

            "process_cpu_percent",

            "process_memory_percent",

            "process_threads",

            "process_status",

        ]


        self.writer = csv.DictWriter(
            self.file,
            fieldnames=fields
        )


        self.writer.writeheader()


    # ========================================================
    # SNAPSHOT
    # ========================================================

    def collect_snapshot(
        self,
        experiment_id,
        workload_id,
        workload_type,
        sample_number
    ):

        timestamp = (
            datetime.now()
            .isoformat(
                timespec="milliseconds"
            )
        )


        try:

            processes = list(
                psutil.process_iter(
                    [
                        "pid",
                        "name",
                        "memory_percent",
                        "num_threads",
                        "status"
                    ]
                )
            )

        except Exception:

            return


        for proc in processes:

            try:

                info = proc.info


                # ------------------------------------------------
                # CPU
                # ------------------------------------------------
                # On macOS, reading cpu_percent()/num_threads()
                # for another user's process (or a protected
                # system process under SIP) can raise
                # AccessDenied - this is caught below and the
                # process is simply skipped, same as on Windows.

                cpu = (
                    proc.cpu_percent(
                        interval=None
                    )
                )


                # ------------------------------------------------
                # WRITE
                # ------------------------------------------------

                self.writer.writerow({

                    "timestamp":
                        timestamp,

                    "sample_number":
                        sample_number,

                    "experiment_id":
                        experiment_id,

                    "workload_id":
                        workload_id,

                    "workload_type":
                        workload_type,

                    "pid":
                        info.get(
                            "pid",
                            ""
                        ),

                    "process_name":
                        info.get(
                            "name",
                            ""
                        ),

                    "process_cpu_percent":
                        round(
                            cpu,
                            2
                        ),

                    "process_memory_percent":
                        round(
                            info.get(
                                "memory_percent",
                                0
                            ) or 0,
                            2
                        ),

                    "process_threads":
                        info.get(
                            "num_threads",
                            0
                        ) or 0,

                    "process_status":
                        info.get(
                            "status",
                            ""
                        ),

                })


            except (
                psutil.NoSuchProcess,
                psutil.AccessDenied,
                psutil.ZombieProcess,
            ):

                continue


        self.file.flush()


    # ========================================================
    # BACKGROUND LOOP
    # ========================================================

    def run(
        self,
        experiment_id,
        workload_id,
        workload_type,
        interval,
        get_sample_number
    ):

        next_run = (
            time.monotonic()
        )


        while not self.stop_event.is_set():

            self.collect_snapshot(

                experiment_id,

                workload_id,

                workload_type,

                get_sample_number()

            )


            next_run += interval


            sleep_time = (

                next_run
                - time.monotonic()

            )


            if sleep_time > 0:

                self.stop_event.wait(
                    sleep_time
                )

            else:

                next_run = (
                    time.monotonic()
                )


    # ========================================================
    # STOP
    # ========================================================

    def stop(self):

        self.stop_event.set()


    # ========================================================
    # CLOSE
    # ========================================================

    def close(self):

        if self.file:

            self.file.close()


# ============================================================
# MAIN COLLECTOR
# ============================================================

class HPECollector:

    def __init__(

        self,

        experiment_id,

        workload_id,

        workload_type,

        interval,

        process_interval,

        duration,

        output_dir

    ):

        self.experiment_id = (
            experiment_id
        )

        self.workload_id = (
            workload_id
        )

        self.workload_type = (
            workload_type
        )

        self.interval = (
            interval
        )

        self.process_interval = (
            process_interval
        )

        self.duration = (
            duration
        )


        # ----------------------------------------------------
        # DIRECTORIES
        # ----------------------------------------------------

        system_dir = os.path.join(

            output_dir,

            "system"

        )


        process_dir = os.path.join(

            output_dir,

            "processes"

        )


        os.makedirs(
            system_dir,
            exist_ok=True
        )


        os.makedirs(
            process_dir,
            exist_ok=True
        )


        # ----------------------------------------------------
        # FILE NAME
        # ----------------------------------------------------

        base = (

            f"{experiment_id}_"

            f"{workload_id}_"

            f"{workload_type}"

        )


        system_file = os.path.join(

            system_dir,

            base + ".csv"

        )


        process_file = os.path.join(

            process_dir,

            base + "_processes.csv"

        )


        self.system = (
            SystemCollector(
                system_file
            )
        )


        self.process = (
            ProcessCollector(
                process_file
            )
        )


        self.system_file = (
            system_file
        )

        self.process_file = (
            process_file
        )


    # ========================================================
    # START
    # ========================================================

    def start(self):

        print("\n")

        print("=" * 75)

        print(
            "HPE MUJ AI WORKLOAD "
            "TELEMETRY COLLECTOR V4"
        )

        print("=" * 75)

        print(
            f"Platform         : "
            f"{platform.system()} "
            f"({platform.machine()})"
        )

        print(
            f"Experiment       : "
            f"{self.experiment_id}"
        )

        print(
            f"Workload ID      : "
            f"{self.workload_id}"
        )

        print(
            f"Workload Type    : "
            f"{self.workload_type}"
        )

        print(
            f"System Interval  : "
            f"{self.interval}s"
        )

        print(
            f"Process Interval : "
            f"{self.process_interval}s"
        )

        print(
            f"Duration         : "
            f"{self.duration}s"
        )

        print("=" * 75)


        # ----------------------------------------------------
        # macOS PERMISSION NOTE
        # ----------------------------------------------------
        # On macOS, psutil needs the terminal (or Python
        # interpreter) running this script to have been granted
        # "Full Disk Access" in System Settings -> Privacy &
        # Security for full process-level visibility. Without
        # it, some process rows may be silently skipped via the
        # AccessDenied handling above - this is expected
        # behaviour, not a bug.

        if IS_MAC:

            print(
                "Note: on macOS, grant your terminal app "
                "'Full Disk Access' in System Settings > "
                "Privacy & Security for complete process "
                "visibility."
            )

            print("=" * 75)


        # ----------------------------------------------------
        # INITIALIZE
        # ----------------------------------------------------

        try:

            self.system.initialize()

            self.process.initialize()

        except OSError as e:

            print(
                f"\nERROR: could not open output files "
                f"({e}). Check that the output directory "
                f"is writable, then re-run."
            )

            return False


        # ----------------------------------------------------
        # INITIALIZE CPU COUNTER
        # ----------------------------------------------------

        psutil.cpu_percent(
            interval=None
        )

        psutil.cpu_percent(
            interval=None,
            percpu=True
        )


        # ----------------------------------------------------
        # PROCESS THREAD
        # ----------------------------------------------------

        process_thread = threading.Thread(

            target=self.process.run,

            args=(

                self.experiment_id,

                self.workload_id,

                self.workload_type,

                self.process_interval,

                lambda:
                    self.system.sample_number,

            ),

            daemon=True

        )


        process_thread.start()


        # ----------------------------------------------------
        # SYSTEM LOOP
        # ----------------------------------------------------

        start_time = (
            time.monotonic()
        )


        next_sample = (
            time.monotonic()
        )


        print(
            "\nCollecting telemetry..."
        )

        print(
            "Press CTRL+C to stop.\n"
        )


        collection_error = None

        try:

            while True:

                now = (
                    time.monotonic()
                )


                if (
                    now - start_time
                    >= self.duration
                ):

                    break


                # --------------------------------------------
                # SYSTEM SAMPLE
                # --------------------------------------------

                self.system.collect(

                    self.experiment_id,

                    self.workload_id,

                    self.workload_type

                )


                # --------------------------------------------
                # PROGRESS
                # --------------------------------------------

                elapsed = (

                    time.monotonic()
                    - start_time

                )


                remaining = max(

                    0,

                    self.duration
                    - elapsed

                )


                print(

                    f"\r"
                    f"Elapsed: "
                    f"{elapsed:7.1f}s / "
                    f"{self.duration}s | "
                    f"Samples: "
                    f"{self.system.sample_number:4d} | "
                    f"Remaining: "
                    f"{remaining:7.1f}s",

                    end=""

                )

                sys.stdout.flush()


                # --------------------------------------------
                # SCHEDULE
                # --------------------------------------------

                next_sample += (
                    self.interval
                )


                sleep_time = (

                    next_sample
                    - time.monotonic()

                )


                if sleep_time > 0:

                    time.sleep(
                        sleep_time
                    )

                else:

                    next_sample = (
                        time.monotonic()
                    )


        except KeyboardInterrupt:

            print(
                "\n\nStopped manually."
            )

            collection_error = "interrupted by user"


        except Exception as e:

            print(
                f"\n\nERROR: collection failed during "
                f"run ({e})"
            )

            collection_error = str(e)


        finally:

            # ------------------------------------------------
            # IMPORTANT:
            # STOP PROCESS THREAD FIRST
            # ------------------------------------------------

            self.process.stop()


            # ------------------------------------------------
            # WAIT FOR THREAD
            # ------------------------------------------------

            process_thread.join(
                timeout=10
            )


            # ------------------------------------------------
            # NOW CLOSE FILES
            # ------------------------------------------------

            self.system.close()

            self.process.close()


        # ----------------------------------------------------
        # VALIDATE
        # ----------------------------------------------------
        # A run that produced far fewer samples than expected
        # usually means the system was too overloaded for this
        # process to keep its own sampling schedule (common
        # under high-intensity stress workloads) - that data is
        # sparse/unreliable and should not be treated as valid,
        # even though no exception was raised.

        expected_samples = max(
            1,
            int(self.duration / self.interval)
        )

        samples_ok = (
            self.system.sample_number
            >= expected_samples * 0.8
        )

        success = (
            collection_error is None
            and samples_ok
        )

        print("\n")

        print("=" * 75)

        if success:

            print(
                "COLLECTION COMPLETE"
            )

        else:

            print(
                "COLLECTION FAILED"
            )

        print("=" * 75)

        print(
            f"System samples : "
            f"{self.system.sample_number} "
            f"(expected ~{expected_samples})"
        )

        print(
            f"System CSV     : "
            f"{self.system_file}"
        )

        print(
            f"Process CSV    : "
            f"{self.process_file}"
        )

        if collection_error:

            print(
                f"Error          : "
                f"{collection_error}"
            )

        elif not samples_ok:

            print(
                "Error          : sample count too low - "
                "system may have been overloaded, data is "
                "unreliable"
            )

        print("=" * 75)

        return success


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser()


    parser.add_argument(
        "--experiment",
        default="EXP001"
    )


    parser.add_argument(
        "--workload-id",
        default="W001"
    )


    parser.add_argument(
        "--workload-type",
        choices=WORKLOAD_TYPES,
        default="normal"
    )


    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL
    )


    parser.add_argument(
        "--process-interval",
        type=float,
        default=DEFAULT_PROCESS_INTERVAL
    )


    parser.add_argument(
        "--duration",
        type=int,
        default=DEFAULT_DURATION
    )


    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help=(
            "Directory to write CSVs into. Defaults to "
            "~/HPE/workload-ai-agent/data/raw on macOS/Linux."
        )
    )


    args, _unknown = (
        parser.parse_known_args()
    )


    # ----------------------------------------------------
    # VALIDATE ARGUMENTS
    # ----------------------------------------------------
    # Fail immediately with a clear message rather than
    # silently running with nonsensical settings (e.g. a
    # zero/negative interval would divide-by-zero deep
    # inside the rate calculations and produce garbage).

    if args.duration <= 0:
        print("ERROR: --duration must be > 0")
        sys.exit(1)

    if args.interval <= 0:
        print("ERROR: --interval must be > 0")
        sys.exit(1)

    if args.process_interval <= 0:
        print("ERROR: --process-interval must be > 0")
        sys.exit(1)


    # Expand "~" and resolve relative paths so the same
    # --output-dir value behaves the same on macOS, Linux
    # and Windows.
    output_dir = os.path.abspath(
        os.path.expanduser(
            args.output_dir
        )
    )


    try:

        os.makedirs(output_dir, exist_ok=True)

    except OSError as e:

        print(f"ERROR: cannot create output directory {output_dir} ({e})")
        sys.exit(1)


    try:

        collector = HPECollector(

            experiment_id=
                args.experiment,

            workload_id=
                args.workload_id,

            workload_type=
                args.workload_type,

            interval=
                args.interval,

            process_interval=
                args.process_interval,

            duration=
                args.duration,

            output_dir=
                output_dir,

        )

    except OSError as e:

        print(f"ERROR: could not set up output directories ({e})")
        sys.exit(1)


    success = collector.start()

    sys.exit(0 if success else 1)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()
