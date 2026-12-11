#!/usr/bin/env python3
"""Measure dump recovery in two private MariaDB instances on the DB VM."""

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep


# Use the same reservation schema as the submitted service.
SCHEMA_SQL = r"""/*M!999999\- enable the sandbox mode */ 

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;
DROP TABLE IF EXISTS `reservation_slots`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `reservation_slots` (
  `room_id` varchar(24) NOT NULL,
  `booking_date` date NOT NULL,
  `slot_number` tinyint(3) unsigned NOT NULL,
  `reservation_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`room_id`,`booking_date`,`slot_number`),
  KEY `reservation_id` (`reservation_id`,`room_id`,`booking_date`),
  CONSTRAINT `reservation_slots_ibfk_1` FOREIGN KEY (`reservation_id`, `room_id`, `booking_date`) REFERENCES `reservations` (`id`, `room_id`, `booking_date`) ON DELETE CASCADE,
  CONSTRAINT `CONSTRAINT_1` CHECK (`slot_number` < 26)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `reservations`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `reservations` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `student_id` varchar(32) NOT NULL,
  `room_id` varchar(24) NOT NULL,
  `booking_date` date NOT NULL,
  `start_slot` tinyint(3) unsigned NOT NULL,
  `end_slot` tinyint(3) unsigned NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `one_booking_per_day` (`student_id`,`booking_date`),
  UNIQUE KEY `reservation_room_date` (`id`,`room_id`,`booking_date`),
  KEY `idx_reservations_date_room_start` (`booking_date`,`room_id`,`start_slot`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`start_slot` < `end_slot` and `end_slot` <= 26 and `end_slot` - `start_slot` <= 6)
) ENGINE=InnoDB AUTO_INCREMENT=7 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

"""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def checked(command, **kwargs):
    result = subprocess.run(command, capture_output=True, **kwargs)
    if result.returncode:
        detail = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise RuntimeError(f"{Path(command[0]).name} 실패: {detail}")
    return result.stdout


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def sql_client(sock, user):
    return ["mariadb", "--no-defaults", "--protocol=socket", f"--socket={sock}", f"--user={user}"]


def sql(sock, user, command, database=None):
    args = [*sql_client(sock, user), "--skip-column-names", "--batch"]
    if database:
        args.append(database)
    return checked(args, input=command.encode()).decode().strip()


@contextmanager
def db_instance(folder, user):
    folder.mkdir()
    db_path = folder / "data"
    sock = folder / "db.sock"
    checked([
        "mariadb-install-db", "--no-defaults", f"--datadir={db_path}",
        "--skip-test-db", "--auth-root-authentication-method=socket",
        f"--auth-root-socket-user={user}", "--innodb-log-file-size=32M",
    ], timeout=120)

    with (folder / "startup.log").open("wb") as log_file:
        process = subprocess.Popen([
            "mariadbd", "--no-defaults", f"--datadir={db_path}", f"--socket={sock}",
            f"--pid-file={folder / 'db.pid'}", f"--tmpdir={folder}",
            "--skip-networking", "--innodb-buffer-pool-size=64M", "--innodb-log-file-size=32M",
        ], stdout=log_file, stderr=subprocess.STDOUT)
        try:
            deadline = monotonic() + 20
            while monotonic() < deadline and process.poll() is None:
                if sock.exists():
                    probe = subprocess.run([*sql_client(sock, user), "--batch", "--skip-column-names",
                                            "-e", "SELECT @@datadir"], capture_output=True, timeout=3)
                    if probe.returncode == 0:
                        if Path(probe.stdout.decode().strip()).resolve() != db_path.resolve():
                            raise RuntimeError("시험 MariaDB 데이터 경로 불일치")
                        break
                sleep(0.1)
            else:
                detail = (folder / "startup.log").read_text(errors="replace")
                raise RuntimeError(f"격리 MariaDB 시작 실패\n{detail[-3000:]}")
            yield sock, process
        finally:
            stop(process)


def insert_sample(sock, user, number):
    sql(sock, user, f"""
        START TRANSACTION;
        INSERT INTO reservations (id, student_id, room_id, booking_date, start_slot, end_slot)
        VALUES ({number}, 'student{number}', '4-{number}', '2037-01-01', 0, 2);
        INSERT INTO reservation_slots (room_id, booking_date, slot_number, reservation_id)
        VALUES ('4-{number}', '2037-01-01', 0, {number}),
               ('4-{number}', '2037-01-01', 1, {number});
        COMMIT;
    """, "studyroom")


def data_signature(sock, user):
    return tuple(sql(sock, user, f"SELECT * FROM {table} ORDER BY {order}", "studyroom")
                 for table, order in (("reservations", "id"), ("reservation_slots", "reservation_id, slot_number")))


def counts(sock, user):
    output = sql(sock, user, "SELECT (SELECT COUNT(*) FROM reservations), (SELECT COUNT(*) FROM reservation_slots)",
                 "studyroom")
    return tuple(map(int, output.split("\t")))


def run_recovery(root, user):
    backup = root / "backup.sql"
    with db_instance(root / "original", user) as (original, original_process):
        sql(original, user, "CREATE DATABASE studyroom")
        checked([*sql_client(original, user), "studyroom"], input=SCHEMA_SQL.encode())
        insert_sample(original, user, 1)
        baseline = data_signature(original, user)
        backup_tick = monotonic()
        print(f"백업 시작 UTC | {utc_now()}", flush=True)
        dump = checked(["mariadb-dump", "--no-defaults", "--protocol=socket", f"--socket={original}",
                        f"--user={user}", "--single-transaction", "--skip-lock-tables", "studyroom"], timeout=30)
        if not dump:
            raise RuntimeError("시험 백업 파일이 비어 있음")
        backup.write_bytes(dump)

        sleep(2)
        insert_sample(original, user, 2)
        if counts(original, user) != (2, 4):
            raise RuntimeError("장애 전 시험 데이터 검사 실패")
        print(f"백업 이후 시험 예약 저장 UTC | {utc_now()}", flush=True)

        failure_tick = monotonic()
        print(f"장애 주입 UTC | {utc_now()}", flush=True)
        stop(original_process)

        with db_instance(root / "restored", user) as (restored, _):
            sql(restored, user, "CREATE DATABASE studyroom")
            checked([*sql_client(restored, user), "studyroom"], input=backup.read_bytes(), timeout=30)
            if counts(restored, user) != (1, 2) or data_signature(restored, user) != baseline:
                raise RuntimeError("복원 데이터가 백업 시점의 예약·시간 칸과 불일치")
            if sql(restored, user, "SELECT COUNT(*) FROM reservations WHERE id=2", "studyroom") != "0":
                raise RuntimeError("백업 이후 예약이 복원 결과에 포함됨")
            insert_sample(restored, user, 3)
            if counts(restored, user) != (2, 4):
                raise RuntimeError("복원 후 신규 예약 쓰기 검사 실패")
            recovery_tick = monotonic()
            print(f"복구 검증 완료 UTC | {utc_now()}", flush=True)

    print(f"복구 시간 | {recovery_tick - failure_tick:.2f}초 (격리 DB 중단부터 복원 및 읽기·쓰기 검증까지)")
    print(f"복구 지점 차이 | {failure_tick - backup_tick:.2f}초 (시험 백업 시작부터 장애 주입까지)")
    print("데이터 검증 | 백업 전 예약 1건·시간 칸 2개 일치, 백업 후 예약 1건 미복원, 복원 뒤 새 예약 쓰기 통과")


def main():
    if os.geteuid() == 0:
        raise RuntimeError("일반 ubuntu 계정에서 실행하세요")
    for binary in ("mariadb", "mariadbd", "mariadb-install-db", "mariadb-dump"):
        if not shutil.which(binary):
            raise RuntimeError(f"DB VM에서 {binary}를 찾을 수 없음")
    if shutil.disk_usage("/tmp").free < 512 * 1024 ** 2:
        raise RuntimeError("시험 인스턴스용 임시 공간이 512 MiB 미만")
    user = pwd.getpwuid(os.geteuid()).pw_name
    print("격리 DB 시험 | 임시 데이터 경로, 전용 Unix 소켓, TCP 접속 비활성화", flush=True)
    with TemporaryDirectory(prefix="dku-recovery-", dir="/tmp") as folder:
        run_recovery(Path(folder), user)
    print("임시 DB 인스턴스와 파일 정리 완료")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"격리 복구 시험 실패 | {error}", file=sys.stderr)
        sys.exit(1)
