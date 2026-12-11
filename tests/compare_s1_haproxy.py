#!/usr/bin/env python3
"""Compare HAProxy health checks in an isolated loopback experiment."""

from contextlib import ExitStack
import csv
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import socket
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep


PROBE_PERIOD = 0.25
FAULT_SECONDS = 7.0
RECOVERY_SECONDS = 6.0


def start_backend(stack, fault):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(502 if fault.is_set() else 200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    stack.callback(server.server_close)
    stack.callback(server.shutdown)
    return server.server_port


def stop_proxy(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start_proxy(stack, binary, directory, tag, interval, app_ports):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    control = directory / f"{tag}.sock"
    config = directory / f"{tag}.cfg"
    config.write_text(f"""global
    stats socket {control} mode 600 level user

defaults
    mode http
    timeout connect 1s
    timeout client 3s
    timeout server 3s
    timeout check 2s

frontend studyroom_http
    bind 127.0.0.1:{port}
    default_backend studyroom_apps

backend studyroom_apps
    balance roundrobin
    option httpchk GET /api/health
    http-check expect status 200
    default-server inter {interval}s fall 2 rise 2
    server app1 127.0.0.1:{app_ports[0]} check
    server app2 127.0.0.1:{app_ports[1]} check
""", encoding="utf-8")
    subprocess.run([binary, "-c", "-f", str(config)], stdout=subprocess.DEVNULL, check=True)
    process = subprocess.Popen([binary, "-db", "-f", str(config)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    stack.callback(stop_proxy, process)
    deadline = monotonic() + 5
    while not control.exists() and monotonic() < deadline and process.poll() is None:
        sleep(0.05)
    if not control.exists() or process.poll() is not None:
        raise RuntimeError(f"시험 HAProxy 시작 실패 | {tag}")
    return port, control


def parse_status(payload):
    records = csv.DictReader(payload.removeprefix("# ").splitlines())
    return {
        row["svname"]: row["status"]
        for row in records
        if row["pxname"] == "studyroom_apps" and row["svname"] in {"app1", "app2"}
    }


def backend_status(control):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(1)
        client.connect(str(control))
        client.sendall(b"show stat\n")
        with client.makefile("r", encoding="utf-8") as response:
            return parse_status(response.read())


def http_status(port):
    conn = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        conn.request("GET", "/api/health")
        with conn.getresponse() as response:
            response.read()
            return response.status
    finally:
        conn.close()


def wait_for_healthy(proxies):
    deadline = monotonic() + 8
    while monotonic() < deadline:
        if all(backend_status(path) == {"app1": "UP", "app2": "UP"} and http_status(port) == 200
               for port, path in proxies.values()):
            return
        sleep(PROBE_PERIOD)
    raise RuntimeError("시험 백엔드 두 대가 모두 UP 상태에 도달하지 않음")


def measure(proxies, fault):
    down, up = {}, {}
    bad_gateway = dict.fromkeys(proxies, 0)
    other_errors = dict.fromkeys(proxies, 0)
    fault.set()
    start = monotonic()
    recovered = None
    tick = start
    try:
        while True:
            now = monotonic()
            if recovered is None and now - start >= FAULT_SECONDS:
                fault.clear()
                recovered = monotonic()
            for tag, (port, control) in proxies.items():
                state = backend_status(control).get("app1", "")
                if recovered is None and state.startswith("DOWN"):
                    down.setdefault(tag, monotonic() - start)
                if recovered is not None and tag in down and state == "UP":
                    up.setdefault(tag, monotonic() - recovered)
                status = http_status(port)
                if recovered is None and status != 200:
                    counts = bad_gateway if status == 502 else other_errors
                    counts[tag] += 1
            if recovered is not None and monotonic() - recovered >= RECOVERY_SECONDS:
                break
            tick += PROBE_PERIOD
            sleep(max(0, tick - monotonic()))
    finally:
        fault.clear()

    if set(down) != set(proxies) or set(up) != set(proxies):
        raise RuntimeError(f"DOWN·UP 검증 미완료 | DOWN 관측 {sorted(down)}, UP 관측 {sorted(up)}")
    return {tag: (down[tag], up[tag], bad_gateway[tag], other_errors[tag]) for tag in proxies}


def main():
    binary = shutil.which("haproxy") or "/usr/sbin/haproxy"
    print("격리 시험 | 로드 밸런서 VM 내부의 별도 HAProxy 두 개와 시험 HTTP 서버", flush=True)
    subprocess.run([binary, "-v"], check=True)
    print("기준 inter 2s / 비교 inter 1s | fall 2, rise 2 동일", flush=True)
    print("동일 502 장애 7초 × 3회 | 0.25초 간격으로 상태와 요청 결과 확인", flush=True)

    results = {"기준": [], "비교": []}
    fault = Event()
    with ExitStack() as stack:
        directory = Path(stack.enter_context(TemporaryDirectory(prefix="dku-s1-", dir="/tmp")))
        app_ports = (start_backend(stack, fault), start_backend(stack, Event()))
        proxies = {
            "기준": start_proxy(stack, binary, directory, "baseline", 2, app_ports),
            "비교": start_proxy(stack, binary, directory, "candidate", 1, app_ports),
        }
        for attempt in range(1, 4):
            wait_for_healthy(proxies)
            sleep(0.2 + (attempt - 1) * 0.45)
            for tag, values in measure(proxies, fault).items():
                results[tag].append(values)
                down, up, bad_gateway, other = values
                print(f"{attempt}회 {tag} | 제외 {down:.2f}초 | 재편입 {up:.2f}초"
                      f" | 장애 중 502 {bad_gateway}건 | 다른 오류 {other}건", flush=True)

    for tag, values in results.items():
        down_times, up_times, errors, other = zip(*values)
        print(f"요약 {tag} | 제외 중앙값 {median(down_times):.2f}초"
              f" | 재편입 중앙값 {median(up_times):.2f}초"
              f" | 502 합계 {sum(errors)}건 | 다른 오류 합계 {sum(other)}건", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"S1 격리 시험 실패 | {error}", file=sys.stderr)
        sys.exit(1)
