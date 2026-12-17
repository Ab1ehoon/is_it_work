"""합쳐진 서버(server/app.py): 기존 웹캠 점검 API와 방치 물체 감지 API가 한 앱에서 함께 동작하는지 확인."""
import os
import tempfile
from io import BytesIO

os.environ["SAFEWARD_FAKE"] = "1"
os.environ["AOD_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "merged.db")

import cv2
import numpy as np

import app as server
from detector import FakeDetector
from logic import Detection

JPG = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8))[1].tobytes()
POLY = [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]


def test_both_health_routes():
    c = server.app.test_client()
    assert c.get("/api/health").get_json() == {"ok": True}           # 기존
    j = c.get("/api/aod/health").get_json()                           # 방치 물체 감지
    assert j["status"] == "ok" and j["detector_ready"] is False       # FAKE 모드라 모델 경로 없음


def test_legacy_round_still_works_next_to_aod():
    c = server.app.test_client()
    server.detector = FakeDetector([[Detection("scissors", 0.8, (100, 100, 160, 200))]] * 3)
    sid = c.post("/api/session/start", json={"room_no": "301"}).get_json()["session_id"]
    r = c.post("/api/frame", data={"session_id": sid, "frame": (BytesIO(JPG), "f.jpg")})
    assert r.status_code == 200 and r.get_json()["calibrating"] is True   # frame 필드 → 기존 경로
    assert c.post("/api/session/end", json={"session_id": sid}).status_code == 200


def test_aod_flow_through_same_frame_path():
    c = server.app.test_client()
    cam = c.post("/api/cameras", json={"camera_name": "3F", "source_type": "FILE", "source_url": "a.mp4"}).get_json()["camera_id"]
    zone = c.post("/api/zones", json={"camera_id": cam, "zone_name": "복도A", "zone_type": "복도", "polygon": POLY}).get_json()["zone_id"]
    c.put(f"/api/zones/{zone}/schedules", json={"schedules": [{"start_time": "22:00", "end_time": "06:00", "grace_sec": 10}]})
    c.post("/api/staff", json={"staff_name": "요양보호사A", "staff_role": "CAREGIVER", "escalation_order": 1})
    sid = c.post("/api/session", json={"camera_id": cam}).get_json()["session_id"]   # /api/session/start와 별개
    det = [{"class_name": "의자", "track_id": 1, "bbox": [450, 450, 550, 550], "conf": 0.9}]
    out = None
    for sec in (0, 5, 11):
        r = c.post("/api/frame", json={"session_id": sid, "ts": f"2026-12-20T23:00:{sec:02d}", "detections": det})
        assert r.status_code == 200, r.get_json()
        out = r.get_json()
    assert len(out["new_events"]) == 1                                # JSON → 방치 물체 감지 경로
    assert c.get("/api/events").get_json()["events"][0]["CLASS_NAME"] == "의자"


def test_frame_errors_keep_each_format():
    c = server.app.test_client()
    bad = c.post("/api/frame", data={"session_id": "nope", "frame": (BytesIO(JPG), "f.jpg")})
    assert bad.get_json()["error"]["code"] == "SESSION_NOT_FOUND"      # 기존 형식 유지
    bad = c.post("/api/frame", json={"session_id": "nope", "detections": []})
    assert bad.status_code == 404 and bad.get_json()["error"]["code"] == "no_session"
    # 모델 없이 이미지 입력 → 501 (FAKE 모드)
    r = c.post("/api/frame", data={"session_id": "x", "image": (BytesIO(JPG), "f.jpg")})
    assert r.status_code in (404, 501)
