"""저장소. 지금은 메모리 버전이다(서버를 끄면 사라짐).
함수 이름과 반환 형식은 그대로 두고, 내부만 Oracle(python-oracledb)로 바꾸면 된다. (12/17 김헌)
테이블 설계는 schema.sql 참고."""
import itertools
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))   # Windows는 zoneinfo 데이터가 없을 수 있어 고정 오프셋 사용


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


ROOMS = {
    "301": {"room_no": "301", "ward": "3병동", "beds": 4, "high_risk": True},
    "302": {"room_no": "302", "ward": "3병동", "beds": 2, "high_risk": False},
}
ROUNDS = []                 # 끝난 점검
ITEMS = {}                  # item_id -> 항목
EXCEPTIONS = {}             # room_no -> {cls}
_ids = itertools.count(101)


def list_rooms():
    out = []
    for r in ROOMS.values():
        last = next((x for x in reversed(ROUNDS) if x["room_no"] == r["room_no"]), None)
        open_items = sum(1 for i in ITEMS.values() if i["room_no"] == r["room_no"] and i["status"] == "open")
        out.append({**r, "last_checked_at": last["ended_at"] if last else None, "open_items": open_items})
    return out


def get_room(room_no):
    return ROOMS.get(room_no)


def upsert_room(room_no, ward, beds, high_risk):
    ROOMS[room_no] = {"room_no": room_no, "ward": ward, "beds": int(beds), "high_risk": bool(high_risk)}


def baseline(room_no):
    """직전 점검 결과(비교 기준). 없으면 None."""
    last = next((x for x in reversed(ROUNDS) if x["room_no"] == room_no), None)
    return None if last is None else {"checked_at": last["ended_at"], "items": last["classes"]}


def exceptions(room_no):
    return EXCEPTIONS.get(room_no, set())


def save_round(session_id, room_no, user_id, summary):
    ended = now()
    items = []
    for it in summary["items"]:
        item_id = next(_ids)
        row = {**it, "item_id": item_id, "session_id": session_id, "room_no": room_no,
               "status": "open" if it["change"] == "new" else "done", "snapshot_url": None,
               "acted_at": None, "user_id": None}
        ITEMS[item_id] = row
        items.append(row)
    ROUNDS.append({"session_id": session_id, "room_no": room_no, "user_id": user_id, "ended_at": ended,
                   "counts": summary["counts"], "classes": summary["classes"],
                   "item_ids": [i["item_id"] for i in items], "rechecked": summary["rechecked"]})
    return ended, items


def act(item_id, action, user_id, memo=None):
    item = ITEMS.get(item_id)
    if item is None:
        return None
    item.update(status="done" if action == "done" else "dismissed", acted_at=now(), user_id=user_id, memo=memo)
    if action == "dismiss":
        EXCEPTIONS.setdefault(item["room_no"], set()).add(item["cls"])
    return item


def history(room_no, limit=20):
    rounds = [r for r in reversed(ROUNDS) if r["room_no"] == room_no][:limit]
    return [{**{k: r[k] for k in ("session_id", "ended_at", "user_id", "counts")},
             "items": [{k: ITEMS[i][k] for k in ("item_id", "cls", "level", "status", "acted_at")}
                       for i in r["item_ids"]]}
            for r in rounds]
