"""SafeWard API 서버 (Flask). 경로와 응답 형식은 'SafeWard API 명세서'를 따른다.

실행:  python app.py  →  http://localhost:5000 (웹캠 테스트 화면), /api/health
YOLO 없이 시험: SAFEWARD_FAKE=1 로 실행
"""
import os
import uuid
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request

import store
from detector import make_detector
from aod_api.app import register as register_aod   # 방치 물체 감지(CCTV) API
from logic import RoundJudge

app = Flask(__name__)
detector = make_detector()
WATCH = {c.strip() for c in os.getenv("SAFEWARD_WATCH", "").split(",") if c.strip()} or None
SESSIONS = {}   # session_id -> {"room_no", "user_id", "judge"}   (기존 웹캠 점검 모드)

# 방치 물체 감지 API(카메라·구역·시간대·이벤트·알림·조치). 경로는 API_SPEC.md 참고.
# /api/frame은 기존 웹캠 점검 모드와 같은 경로를 나눠 쓴다(아래 frame()에서 구분).
_ROOT = Path(__file__).resolve().parent.parent
_model = os.getenv("AOD_MODEL_PATH") or (
    str(_ROOT / "yolo26s.pt") if os.getenv("SAFEWARD_FAKE") != "1" and (_ROOT / "yolo26s.pt").exists() else "")
aod = register_aod(
    app,
    {"MODEL_PATH": _model, "DB_PATH": os.getenv("AOD_DB_PATH", str(Path(__file__).resolve().parent / "aod.db"))},
    mount_frame=False, health_path="/api/aod/health")


def err(status, code, message):
    return jsonify({"error": {"code": code, "message": message}}), status


def body():
    return request.get_json(silent=True) or {}


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({"ok": True})


@app.get("/api/rooms")
def rooms():
    return jsonify({"rooms": store.list_rooms()})


@app.post("/api/rooms")
def upsert_room():
    j = body()
    if not j.get("room_no"):
        return err(400, "BAD_REQUEST", "room_no가 필요합니다")
    store.upsert_room(j["room_no"], j.get("ward", ""), j.get("beds", 1), j.get("high_risk", False))
    return jsonify({"ok": True})


@app.post("/api/session/start")
def session_start():
    j = body()
    room_no = j.get("room_no")
    if not room_no:
        return err(400, "BAD_REQUEST", "room_no가 필요합니다")
    if store.get_room(room_no) is None:
        return err(404, "ROOM_NOT_FOUND", f"{room_no}호가 없습니다")
    base, exc = store.baseline(room_no), store.exceptions(room_no)
    sid = uuid.uuid4().hex[:8]
    SESSIONS[sid] = {"room_no": room_no, "user_id": j.get("user_id", "nurse01"),
                     "judge": RoundJudge(base["items"] if base else None, exc, WATCH)}
    return jsonify({"session_id": sid, "room_no": room_no, "baseline": base, "exceptions": sorted(exc)})


@app.post("/api/frame")
def frame():
    # 방치 물체 감지: JSON(session_id, detections) 또는 multipart의 image 필드 → aod.frame()
    # 기존 웹캠 점검 모드: multipart의 frame 필드
    if request.is_json or request.files.get("image") is not None:
        return aod.frame()
    s = SESSIONS.get(request.form.get("session_id", ""))
    if s is None:
        return err(404, "SESSION_NOT_FOUND", "없거나 이미 끝난 점검입니다")
    f = request.files.get("frame")
    if f is None:
        return err(400, "BAD_REQUEST", "frame 파일이 필요합니다")
    img = cv2.imdecode(np.frombuffer(f.read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return err(400, "BAD_IMAGE", "이미지를 읽을 수 없습니다")
    return jsonify(s["judge"].step(detector(img)))


@app.post("/api/session/end")
def session_end():
    sid = body().get("session_id", "")
    s = SESSIONS.pop(sid, None)
    if s is None:
        return err(404, "SESSION_NOT_FOUND", "없거나 이미 끝난 점검입니다")
    summary = s["judge"].summary()
    try:
        ended, items = store.save_round(sid, s["room_no"], s["user_id"], summary)
    except Exception as e:                      # DB 연결 후 저장 실패 대비
        SESSIONS[sid] = s
        return err(500, "SAVE_FAILED", str(e))
    return jsonify({"session_id": sid, "room_no": s["room_no"], "ended_at": ended,
                    "counts": summary["counts"], "items": items, "rechecked": summary["rechecked"]})


@app.post("/api/action")
def action():
    j = body()
    if j.get("action") not in ("done", "dismiss") or "item_id" not in j:
        return err(400, "BAD_REQUEST", "item_id와 action(done|dismiss)이 필요합니다")
    item = store.act(int(j["item_id"]), j["action"], j.get("user_id", "nurse01"), j.get("memo"))
    if item is None:
        return err(404, "ITEM_NOT_FOUND", "없는 항목입니다")
    return jsonify({k: item[k] for k in ("item_id", "status", "acted_at", "user_id")})


@app.get("/api/history/<room_no>")
def history(room_no):
    if store.get_room(room_no) is None:
        return err(404, "ROOM_NOT_FOUND", f"{room_no}호가 없습니다")
    return jsonify({"room_no": room_no, "rounds": store.history(room_no, int(request.args.get("limit", 20)))})


if __name__ == "__main__":
    # PC 웹캠은 localhost에서 바로 된다. 폰 카메라는 HTTPS가 필요하다(2차, ngrok 등).
    app.run(host="0.0.0.0", port=5000, debug=False)
