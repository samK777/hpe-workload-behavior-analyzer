# -*- coding: utf-8 -*-
"""
Real load generators for each HPE workload type. Each function blocks for
`duration` seconds while actively generating the corresponding kind of load,
scaled by `intensity` ("low" / "medium" / "high"), so it can be run as a
separate OS process paired with one hpe_collector.py run.

No third-party dependencies beyond psutil (already required by the collector).
"""

import os
import time
import random
import socket
import tempfile
import threading
import multiprocessing

import psutil


INTENSITY_LEVELS = ["low", "medium", "high"]


# ============================================================
# CPU INTENSIVE
# ============================================================

def _cpu_burn(end_time):
    x = 0.0001
    while time.monotonic() < end_time:
        x = (x * 1.000001 + 3.14159) % 99999.0


def cpu_intensive(duration, intensity="medium"):
    # "high" is capped at the same worker count as "medium" (not 1.5x
    # cores) - oversubscribing every core with pegged, GIL-free worker
    # processes starves the collector's own sampling thread of CPU time,
    # causing it to miss its sample interval and fail its own >=80%
    # sample-count validation (observed on multiple Windows laptops).
    # A milder cores+2 cap was tried and measured (load_1m did give a
    # distinct high/medium signal) but its sample-count margin sat right
    # at the 80% failure line even on this 12-core desktop-class
    # machine, which is more headroom than the target laptops have -
    # not safe to ship. Full collapse to "medium" is intentional: it
    # trades away a distinct "high" tier for cpu_intensive in exchange
    # for reliability across weaker hardware.
    factor = {"low": 0.5, "medium": 1.0, "high": 1.0}[intensity]
    cores = os.cpu_count() or 4
    workers = max(1, int(round(cores * factor)))
    end = time.monotonic() + duration

    procs = [
        multiprocessing.Process(target=_cpu_burn, args=(end,))
        for _ in range(workers)
    ]

    for p in procs:
        p.start()

    for p in procs:
        p.join()


# ============================================================
# MEMORY INTENSIVE
# ============================================================

def memory_intensive(duration, intensity="medium", block_mb=200):
    max_fraction = {"low": 0.25, "medium": 0.5, "high": 0.75}[intensity]
    end = time.monotonic() + duration

    available = psutil.virtual_memory().available
    block_bytes = block_mb * 1024 * 1024
    max_blocks = max(1, int((available * max_fraction) / block_bytes))

    blocks = []

    while time.monotonic() < end:

        if len(blocks) < max_blocks:
            b = bytearray(block_bytes)
            for i in range(0, len(b), 4096):
                b[i] = 1
            blocks.append(b)
        else:
            idx = random.randrange(len(blocks))
            b = blocks[idx]
            for i in range(0, len(b), 4096):
                b[i] = (b[i] + 1) % 256

        time.sleep(0.05)

    del blocks


# ============================================================
# DISK INTENSIVE
# ============================================================

def disk_intensive(duration, intensity="medium", tmp_dir=None):
    file_mb = {"low": 20, "medium": 50, "high": 100}[intensity]
    tmp_dir = tmp_dir or tempfile.gettempdir()
    end = time.monotonic() + duration
    chunk = os.urandom(1024 * 1024)
    i = 0

    while time.monotonic() < end:
        path = os.path.join(tmp_dir, f"hpe_disk_stress_{os.getpid()}_{i}.tmp")

        with open(path, "wb") as f:
            for _ in range(file_mb):
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())

        with open(path, "rb") as f:
            while f.read(1024 * 1024):
                pass

        try:
            os.remove(path)
        except OSError:
            pass

        i += 1


# ============================================================
# NETWORK INTENSIVE (loopback, no internet dependency)
# ============================================================

def network_intensive(duration, intensity="medium"):
    throttle_s = {"low": 0.05, "medium": 0.01, "high": 0.0}[intensity]
    chunk_mb = {"low": 1, "medium": 2, "high": 4}[intensity]

    end = time.monotonic() + duration

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)

    def server():
        srv.settimeout(5)
        try:
            conn, _ = srv.accept()
        except socket.timeout:
            return
        try:
            conn.settimeout(1)
            while time.monotonic() < end:
                try:
                    data = conn.recv(1024 * 1024)
                    if not data:
                        break
                except socket.timeout:
                    continue
        finally:
            conn.close()

    t = threading.Thread(target=server, daemon=True)
    t.start()

    cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    cli.connect(("127.0.0.1", port))
    chunk = os.urandom(chunk_mb * 1024 * 1024)

    while time.monotonic() < end:
        try:
            cli.sendall(chunk)
        except OSError:
            break
        if throttle_s:
            time.sleep(throttle_s)

    cli.close()
    srv.close()
    t.join(timeout=2)


# ============================================================
# BURSTY (alternating heavy / idle)
# ============================================================

def bursty(duration, intensity="medium"):
    burst_s, idle_s = {"low": (2, 8), "medium": (5, 5), "high": (8, 2)}[intensity]
    end = time.monotonic() + duration

    while time.monotonic() < end:
        burst_end = min(end, time.monotonic() + burst_s)
        remaining = burst_end - time.monotonic()
        if remaining > 0:
            cpu_intensive(remaining, intensity="high")

        idle_end = min(end, time.monotonic() + idle_s)
        remaining = idle_end - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)


# ============================================================
# NORMAL (light background-level activity)
# ============================================================

def normal(duration, intensity="medium"):
    work_n, sleep_s = {
        "low": (10000, 0.6),
        "medium": (20000, 0.4),
        "high": (35000, 0.2),
    }[intensity]

    end = time.monotonic() + duration

    while time.monotonic() < end:
        _ = sum(i * i for i in range(work_n))
        time.sleep(sleep_s)


# ============================================================
# STRESS (cpu + memory + disk + network together)
# ============================================================

def stress(duration, intensity="medium"):
    # "high" stress already means all four resource dimensions are stacked
    # simultaneously - also pushing each individual sub-workload to ITS OWN
    # max (1.5x CPU cores + 75% memory + max disk I/O + max network I/O, all
    # at once) has been observed to starve the collector process itself on
    # some machines, failing its own sample-count validation. Cap the
    # sub-workload intensity at "medium" so 'high' stress means "everything
    # elevated at once", not "everything individually maxed at once".
    sub_intensity = {"low": "low", "medium": "medium", "high": "medium"}[intensity]

    procs = [
        multiprocessing.Process(target=cpu_intensive, args=(duration,), kwargs={"intensity": sub_intensity}),
        multiprocessing.Process(target=memory_intensive, args=(duration,), kwargs={"intensity": sub_intensity}),
        multiprocessing.Process(target=disk_intensive, args=(duration,), kwargs={"intensity": sub_intensity}),
        multiprocessing.Process(target=network_intensive, args=(duration,), kwargs={"intensity": sub_intensity}),
    ]

    for p in procs:
        p.start()

    for p in procs:
        p.join()


# ============================================================
# GPU INTENSIVE (Windows-focused; best-effort elsewhere)
# ============================================================

def _launch_webgl_stress_page(duration, intensity="medium"):
    # GLSL ES 1.00 (WebGL1) loop bounds must be compile-time constant
    # integer literals, so intensity is baked into the shader source as
    # a literal (via string replace, below) rather than passed in as a
    # uniform - a uniform-controlled loop bound is not portable across
    # GPU drivers. More iterations = more per-pixel float math per
    # frame = real, measurably higher GPU utilization.
    loop_iters = {"low": 40, "medium": 80, "high": 160}[intensity]

    html = """<!doctype html><html><body style="margin:0;background:#000">
<canvas id="c"></canvas>
<script>
const canvas = document.getElementById('c');
canvas.width = window.screen.width;
canvas.height = window.screen.height;
const gl = canvas.getContext('webgl');
const vs = `attribute vec2 p; void main(){gl_Position=vec4(p,0.0,1.0);}`;
const fs = `precision highp float; uniform float t; uniform vec2 r;
void main(){
  vec2 uv = (gl_FragCoord.xy - 0.5*r) / min(r.x, r.y);
  vec3 col = vec3(0.0);
  for (int i = 0; i < __LOOP_ITERS__; i++) {
    float fi = float(i);
    vec2 p = uv * (1.0 + fi*0.05) + vec2(sin(t*0.3+fi), cos(t*0.2+fi))*0.5;
    col += 0.02 * vec3(sin(p.x*10.0+t), sin(p.y*10.0-t), sin((p.x+p.y)*10.0+t*2.0));
  }
  gl_FragColor = vec4(abs(col), 1.0);
}`;
function compile(type, src){const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);return s;}
const prog = gl.createProgram();
gl.attachShader(prog, compile(gl.VERTEX_SHADER, vs));
gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fs));
gl.linkProgram(prog);
gl.useProgram(prog);
const buf = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, buf);
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1,1,-1,-1,1,1,1]), gl.STATIC_DRAW);
const loc = gl.getAttribLocation(prog, 'p');
gl.enableVertexAttribArray(loc);
gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
const tLoc = gl.getUniformLocation(prog, 't');
const rLoc = gl.getUniformLocation(prog, 'r');
gl.uniform2f(rLoc, canvas.width, canvas.height);
const start = performance.now();
function frame(){
  gl.uniform1f(tLoc, (performance.now()-start)/1000.0);
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  requestAnimationFrame(frame);
}
frame();
</script></body></html>"""

    html = html.replace("__LOOP_ITERS__", str(loop_iters))

    path = os.path.join(tempfile.gettempdir(), "hpe_gpu_stress.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)

    import webbrowser
    from pathlib import Path

    # Path(...).as_uri() is required (not an f-string) on Windows, where a
    # hand-built "file://C:\Users\..." string has backslashes and a missing
    # slash after the scheme - most browsers tolerate it, some don't. as_uri()
    # always produces a correct "file:///C:/Users/..." form on every OS.
    webbrowser.open(Path(path).as_uri())

    print(
        f"[gpu_intensive] opened a WebGL stress page (intensity={intensity}, "
        f"{loop_iters} shader iterations/pixel/frame) in your default browser - "
        "leave it in the foreground while the collector runs, close the tab "
        "manually when done."
    )

    time.sleep(duration)


def gpu_intensive(duration, intensity="medium"):
    size = {"low": 2048, "medium": 4096, "high": 6144}[intensity]

    # 1) Try a real GPU compute path via PyTorch if it happens to be installed.
    try:
        import torch

        device = "cuda" if torch.cuda.is_available() else None

        if device:
            end = time.monotonic() + duration
            a = torch.rand((size, size), device=device)
            b = torch.rand((size, size), device=device)

            print(f"[gpu_intensive] using real GPU via torch/{device}, matrix size {size}")

            while time.monotonic() < end:
                _ = torch.matmul(a, b)
                torch.cuda.synchronize()

            return

    except Exception:
        pass

    # 2) Fallback: drive the GPU indirectly through the browser's WebGL/compositor.
    try:
        _launch_webgl_stress_page(duration, intensity=intensity)
        return
    except Exception as e:
        print(f"[gpu_intensive] WebGL fallback failed ({e}); falling back to CPU load")

    # 3) Last resort: CPU-approximated heavy compute, clearly not real GPU load.
    print("[gpu_intensive] no GPU path available - using CPU-approximated load")
    cpu_intensive(duration, intensity=intensity)
