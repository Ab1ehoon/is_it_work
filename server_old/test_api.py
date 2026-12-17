"""YOLO 없이 API 흐름을 확인하는 테스트.  실행: python test_api.py  (server 폴더에서)"""
import os
os.environ["SAFEWARD_FAKE"] = "1"

import cv2
import numpy as np

import app as server
from detector import FakeDetector
from logic import Detection

JPG = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8))[1].tobytes()
c = server.app.test_client()
D = lambda cls, conf=0.8, x=100: Detection(cls, conf, (x, 100, x + 60, 200))


def frame(sid):
    from io import BytesIO
    r = c.post("/api/frame", data={"session_id": sid, "frame": (BytesIO(JPG), "f.jpg")})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


assert c.get("/api/health").get_json() == {"ok": True}
assert len(c.get("/api/rooms").get_json()["rooms"]) == 2

# 1) 첫 점검: 기준 화면 3장(컵만 있음) → 가위가 새로 생겨 3장 유지되면 알림
bed = [D("bed", 0.9, 300)]
server.detector = FakeDetector([[D("cup")] + bed] * 3 + [[D("cup"), D("scissors", 0.82)] + bed] * 4)
sid = c.post("/api/session/start", json={"room_no": "301"}).get_json()["session_id"]
outs = [frame(sid) for _ in range(7)]
assert all(o["calibrating"] for o in outs[:3])
assert [o["alert"] for o in outs[3:]] == [False, False, True, False], outs  # 3장째에 한 번만
assert outs[5]["new"][0]["cls"] == "scissors" and outs[5]["new"][0]["bed_no"] == 1
end = c.post("/api/session/end", json={"session_id": sid}).get_json()
assert end["counts"] == {"risk": 1, "check": 0, "normal": 1}, end   # 컵은 처음부터 있어 "변화 없음"
item = next(i for i in end["items"] if i["cls"] == "scissors")
assert item["status"] == "open"

# 2) 확인·해제 → 다음 점검부터 알리지 않음
r = c.post("/api/action", json={"item_id": item["item_id"], "action": "dismiss"}).get_json()
assert r["status"] == "dismissed"
server.detector = FakeDetector([[D("scissors", 0.9), D("knife", 0.4)]] * 3)
start = c.post("/api/session/start", json={"room_no": "301"}).get_json()
assert start["baseline"] is not None and "scissors" in start["exceptions"]
outs = [frame(start["session_id"]) for _ in range(3)]
assert outs[2]["new"] == [{"cls": "knife", "bed_no": None, "level": "check", "conf": 0.4, "change": "new"}], outs
assert not outs[2]["alert"]            # 신뢰도 0.5 미만은 '확인 필요': 알림 없이 결과에만
c.post("/api/session/end", json={"session_id": start["session_id"]})

# 3) 이력·오류
h = c.get("/api/history/301").get_json()
assert len(h["rounds"]) == 2 and h["rounds"][0]["counts"]["check"] == 1
assert c.post("/api/session/start", json={"room_no": "999"}).get_json()["error"]["code"] == "ROOM_NOT_FOUND"
assert c.post("/api/session/end", json={"session_id": "nope"}).status_code == 404
from io import BytesIO
bad = c.post("/api/frame", data={"session_id": "nope", "frame": (BytesIO(JPG), "f.jpg")})
assert bad.get_json()["error"]["code"] == "SESSION_NOT_FOUND"
print("모든 테스트 통과")
