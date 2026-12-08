"""저장소. 지금은 메모리 버전이고, 함수 이름은 그대로 두고 내부만 Oracle(python-oracledb)로 바꾸면 된다.
테이블 설계는 schema.sql 참고."""
import time

ROOMS = {"301": {"high_risk": True}, "302": {"high_risk": False}}
EXCEPTIONS = {}   # room -> set(cls)
ROUNDS = []       # 점검 결과
ACTIONS = []      # 조치 기록


def list_rooms():
    return sorted(ROOMS)


def is_high_risk(room):
    return ROOMS.get(room, {}).get("high_risk", False)


def get_exceptions(room):
    return EXCEPTIONS.get(room, set())


def save_round(sid, summary):
    ROUNDS.append({"session": sid, "time": time.strftime("%Y-%m-%d %H:%M"), **summary})


def save_action(sid, room, cls, action, user):
    ACTIONS.append({"session": sid, "room": room, "cls": cls, "action": action,
                    "user": user, "time": time.strftime("%Y-%m-%d %H:%M")})
    if action == "dismiss":
        EXCEPTIONS.setdefault(room, set()).add(cls)


def history(room):
    return {"rounds": [r for r in ROUNDS if r["room"] == room],
            "actions": [a for a in ACTIONS if a["room"] == room]}
