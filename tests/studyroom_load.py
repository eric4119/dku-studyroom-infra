from argparse import ArgumentParser
from ipaddress import IPv4Address
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from math import ceil
from time import perf_counter, sleep
from urllib.request import urlopen
from zoneinfo import ZoneInfo

parser = ArgumentParser(description="Studyroom read-only load test")
parser.add_argument("load_balancer_ip", type=IPv4Address)
args = parser.parse_args()

day = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
url = f"http://{args.load_balancer_ip}/api/reservations?date={day}&user=student1"


def request_once():
    started = perf_counter()
    try:
        with urlopen(url, timeout=3) as response:
            response.read()
            return response.status, (perf_counter() - started) * 1000
    except OSError:
        return 0, (perf_counter() - started) * 1000


duration = 30
for rate in (5, 50):
    count = rate * duration
    print(f"\n시작: {rate} req/s × {duration}s ({count}건)")
    with ThreadPoolExecutor(max_workers=64) as pool:
        started = perf_counter()
        jobs = []
        for i in range(count):
            delay = started + i / rate - perf_counter()
            if delay > 0:
                sleep(delay)
            jobs.append(pool.submit(request_once))
        results = [job.result() for job in jobs]

    elapsed = perf_counter() - started
    success = sorted(ms for status, ms in results if status == 200)
    failures = count - len(success)
    p95 = f"{success[ceil(len(success) * 0.95) - 1]:.1f} ms" if success else "측정 불가"
    print(f"완료 처리량: {count / elapsed:.1f} req/s | 성공 응답 p95: {p95}")
    print(f"성공: {len(success)} | 실패: {failures} | 오류율: {failures / count:.2%}")
