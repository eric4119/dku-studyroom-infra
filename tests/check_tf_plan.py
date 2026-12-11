#!/usr/bin/env python3
"""Check the study-room VM budget against a Terraform plan.

Run in the project's terraform directory. Use --self-test for a local test
with example inputs and no CloudStack connection.
"""

import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


MAX_VM_COUNT = 4
MAX_ROOT_DISK_GIB = 20


def vm_inventory(module):
    for resource in module.get("resources", []):
        if resource["mode"] == "managed" and resource["type"] == "cloudstack_instance":
            yield resource["address"], resource["values"].get("root_disk_size")
    for child in module.get("child_modules", []):
        yield from vm_inventory(child)


def violations(vms):
    problems = []
    if not vms:
        problems.append("계획에 검사할 CloudStack VM이 없음")
    if len(vms) > MAX_VM_COUNT:
        problems.append(f"VM {len(vms)}대가 상한 {MAX_VM_COUNT}대를 초과")
    for address, disk in vms:
        if type(disk) is not int or disk < 1:
            problems.append(f"{address} 루트 디스크 크기 확인 불가")
        elif disk > MAX_ROOT_DISK_GIB:
            problems.append(f"{address} 루트 디스크 {disk} GiB가 상한 {MAX_ROOT_DISK_GIB} GiB를 초과")
    return problems


def read_plan():
    env = os.environ.copy()
    for name, label in (
        ("TF_VAR_api_key", "CloudStack API Key"),
        ("TF_VAR_secret_key", "CloudStack Secret Key"),
        ("TF_VAR_shared_network_id", "Shared Network ID"),
    ):
        if not env.get(name):
            env[name] = getpass(f"{label}: ").strip()
        if not env[name]:
            raise ValueError(f"{label} 입력이 비어 있음")

    with TemporaryDirectory(prefix="studyroom-policy-") as directory:
        plan = Path(directory) / "terraform.plan"
        subprocess.run(
            ["terraform", "plan", "-input=false", "-no-color", f"-out={plan}"],
            env=env,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        result = subprocess.run(
            ["terraform", "show", "-json", str(plan)],
            env=env,
            stdout=subprocess.PIPE,
            check=True,
        )
    data = json.loads(result.stdout)
    return list(vm_inventory(data["planned_values"]["root_module"]))


def run_checks(vms, example):
    if problems := violations(vms):
        for problem in problems:
            print(f"FAIL 계획 검사 | {problem}")
        return 1

    source = "예제 계획" if example else "실제 Terraform 계획"
    print(f"PASS {source} | VM {len(vms)}대, 최대 루트 디스크 {max(disk for _, disk in vms)} GiB")
    print(f"적용 규칙 | VM {MAX_VM_COUNT}대 이하, VM당 루트 디스크 {MAX_ROOT_DISK_GIB} GiB 이하")

    over_count = vms + [
        (f"cloudstack_instance.policy_test_{i}", MAX_ROOT_DISK_GIB)
        for i in range(MAX_VM_COUNT + 1 - len(vms))
    ]
    over_disk = [(vms[0][0], MAX_ROOT_DISK_GIB + 1), *vms[1:]]
    for name, changed, expected in (
        ("VM 수 초과", over_count, f"VM {MAX_VM_COUNT + 1}대가 상한 {MAX_VM_COUNT}대를 초과"),
        ("디스크 상한 초과", over_disk, f"{vms[0][0]} 루트 디스크 {MAX_ROOT_DISK_GIB + 1} GiB가 상한 {MAX_ROOT_DISK_GIB} GiB를 초과"),
    ):
        problems = violations(changed)
        if problems != [expected]:
            print(f"FAIL 위반 시험 | {name} 검사 결과가 예상과 다름")
            return 1
        print(f"PASS 위반 시험 | {problems[0]}")
    print("위반 시험은 메모리의 시험 입력만 변경함")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if not args.self_test and not Path("provider.tf").is_file():
        parser.error("스터디룸 프로젝트의 terraform 폴더에서 실행하세요.")

    try:
        if args.self_test:
            vms = [(f"cloudstack_instance.{name}", 20) for name in ("web_test", "app2", "db", "lb")]
        else:
            vms = read_plan()
        return run_checks(vms, args.self_test)
    except subprocess.CalledProcessError as error:
        print(f"Terraform {error.cmd[1]} 실행 실패 (종료 코드 {error.returncode})", file=sys.stderr)
        return 1
    except (FileNotFoundError, ValueError, KeyError, EOFError) as error:
        print(f"계획 검사 실패 | {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
