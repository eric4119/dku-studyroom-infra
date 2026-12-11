import os

import pymysql
from flask import Flask

app = Flask(__name__)


def connect_db():
    return pymysql.connect(
        host=os.environ["STUDYROOM_DB_HOST"],
        user="studyroom_app",
        password=os.environ["STUDYROOM_DB_PASSWORD"],
        database="studyroom",
        connect_timeout=3,
    )


@app.get("/api/health")
def health():
    try:
        with connect_db() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
    except pymysql.MySQLError:
        app.logger.exception("Database check failed")
        return {"status": "unavailable", "database": "error"}, 503

    return {"status": "ok", "database": "connected"}


from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import request
from pymysql.err import IntegrityError


ROOMS = {
    "4-1", "4-2", "4-3",
    "5-1", "5-2", "5-3", "5-4",
    "6-1", "6-2", "6-3", "6-4",
    "law-A", "law-B", "yeol-1", "yeol-2",
}
DEMO_USERS = ("student1", "student2", "student3")
SEOUL = ZoneInfo("Asia/Seoul")


def parse_date(value):
    if not isinstance(value, str):
        raise ValueError("날짜를 입력해 주세요.")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("날짜는 YYYY-MM-DD 형식이어야 합니다.")
    return parsed


def booking_started(day, slot):
    now = datetime.now(SEOUL)
    hour, minute = divmod(540 + slot * 30, 60)
    starts_at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=SEOUL)
    return now >= starts_at


@app.get("/api/reservations")
def list_reservations():
    try:
        day = parse_date(request.args.get("date"))
    except ValueError:
        return {"error": "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."}, 400

    user = request.args.get("user")
    with connect_db() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT id, student_id, room_id, start_slot, end_slot
               FROM reservations WHERE booking_date = %s
               ORDER BY room_id, start_slot""",
            (day,),
        )
        return {"reservations": [
            {"id": str(booking_id), "user": owner if owner == user else None,
             "room": room, "date": day.isoformat(), "start": start, "end": end}
            for booking_id, owner, room, start, end in cursor.fetchall()
        ]}


@app.post("/api/reservations")
def create_reservation():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return {"error": "예약 정보를 입력해 주세요."}, 400

    user, room = body.get("user"), body.get("room")
    start, end = body.get("start"), body.get("end")
    try:
        day = parse_date(body.get("date"))
    except ValueError:
        return {"error": "날짜를 YYYY-MM-DD 형식으로 입력해 주세요."}, 400

    if user not in DEMO_USERS or not isinstance(room, str) or room not in ROOMS:
        return {"error": "체험 계정과 스터디룸을 확인해 주세요."}, 400
    if type(start) is not int or type(end) is not int:
        return {"error": "시간 칸은 정수여야 합니다."}, 400
    if not (0 <= start < end <= 26 and end - start <= 6):
        return {"error": "운영 시간 안에서 최대 3시간까지 예약할 수 있어요."}, 400
    if booking_started(day, start):
        return {"error": "이미 시작된 시간은 예약할 수 없어요."}, 400

    with connect_db() as connection, connection.cursor() as cursor:
        try:
            cursor.execute(
                """INSERT INTO reservations
                   (student_id, room_id, booking_date, start_slot, end_slot)
                   VALUES (%s, %s, %s, %s, %s)""",
                (user, room, day, start, end),
            )
            booking_id = cursor.lastrowid
            cursor.executemany(
                """INSERT INTO reservation_slots
                   (room_id, booking_date, slot_number, reservation_id)
                   VALUES (%s, %s, %s, %s)""",
                [(room, day, slot, booking_id) for slot in range(start, end)],
            )
            connection.commit()
        except IntegrityError as error:
            connection.rollback()
            if error.args[0] == 1062:
                return {"error": "이미 그날 예약했거나 다른 예약과 시간이 겹쳐요."}, 409
            raise

    return {"id": str(booking_id), "user": user, "room": room,
            "date": day.isoformat(), "start": start, "end": end}, 201


@app.delete("/api/reservations/<int:booking_id>")
def cancel_reservation(booking_id):
    body = request.get_json(silent=True)
    user = body.get("user") if isinstance(body, dict) else None
    if user not in DEMO_USERS:
        return {"error": "체험 계정을 확인해 주세요."}, 400

    with connect_db() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT booking_date, start_slot FROM reservations
               WHERE id = %s AND student_id = %s FOR UPDATE""",
            (booking_id, user),
        )
        booking = cursor.fetchone()
        if booking is None:
            return {"error": "해당 계정의 예약을 찾을 수 없어요."}, 404
        if booking_started(*booking):
            return {"error": "이용이 시작된 예약은 취소할 수 없어요."}, 409
        cursor.execute("DELETE FROM reservations WHERE id = %s", (booking_id,))
        connection.commit()

    return "", 204


@app.get("/api/reservations/mine")
def list_my_reservations():
    user = request.args.get("user")
    if user not in DEMO_USERS:
        return {"error": "체험 계정을 확인해 주세요."}, 400

    today = datetime.now(SEOUL).date()
    with connect_db() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT id, room_id, booking_date, start_slot, end_slot
               FROM reservations
               WHERE student_id = %s AND booking_date >= %s
               ORDER BY booking_date, start_slot""",
            (user, today),
        )
        return {"reservations": [
            {"id": str(booking_id), "user": user, "room": room,
             "date": day.isoformat(), "start": start, "end": end}
            for booking_id, room, day, start, end in cursor.fetchall()
        ]}
