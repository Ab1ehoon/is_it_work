"""라운딩 병실 낙상 위험 감지 서버 (Flask).

웹 화면과 나중의 안드로이드 앱이 같은 API(/api/...)를 쓰도록 분리했다.
저장소는 우선 메모리(dict)로 두고, 팀 DB가 준비되면 store.py의 함수만 Oracle로 바꾼다.
"""
import uuid

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request

import store
from detector import make_detector
from logic import Session

app = Flask(__name__)
detector = make_detector()
sessions = {}


@app.get("/api/health")
def health():
    return jsonify({"ok": True})


@app.get("/")
def index():
    return render_template("index.html", rooms=store.list_rooms())


@app.post("/api/session/start")
def start():
    room = request.json["room"]
    sid = uuid.uuid4().hex[:8]
    fps = int(request.json.get("fps", 1))
    sessions[sid] = Session(sid, room, store.get_exceptions(room), store.is_high_risk(room), fps)
    return jsonify({"session": sid, "room": room})


@app.post("/api/frame")
def frame():
    sid = request.form["session"]
    s = sessions.get(sid)
    if s is None:
        return jsonify({"error": "unknown session"}), 404
    data = request.files["frame"].read()
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return jsonify({"error": "bad image"}), 400
    return jsonify(s.step(img, detector))


@app.post("/api/session/end")
def end():
    s = sessions.pop(request.json["session"], None)
    if s is None:
        return jsonify({"error": "unknown session"}), 404
    summary = s.finish(detector)
    store.save_round(s.sid, summary)
    return jsonify({"session": s.sid, **summary})


@app.post("/api/action")
def action():
    """조치 기록: action = 'done'(조치 완료) | 'dismiss'(확인·해제 → 다음부터 알리지 않음)"""
    j = request.json
    store.save_action(j["session"], j["room"], j["cls"], j["action"], j.get("user", "nurse"))
    return jsonify({"ok": True})


@app.get("/api/history/<room>")
def history(room):
    return jsonify(store.history(room))


if __name__ == "__main__":
    # 폰 카메라는 HTTPS에서만 열린다. 시험용: ssl_context="adhoc" (pip install pyopenssl)
    app.run(host="0.0.0.0", port=5000, debug=True)
