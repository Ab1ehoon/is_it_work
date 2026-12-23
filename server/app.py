"""방치 물체 감지(CCTV) API 서버 (Flask). 담당: 김상훈

경로와 응답 형식은 API_SPEC.md를 따른다.  실행:  python app.py  →  http://localhost:5000
다른 PC에서 접속하려면 AOD_HOST=0.0.0.0 으로 실행한다(인증이 없으니 공용 네트워크에서는 쓰지 말 것).
"""
import os
import threading
import uuid
from pathlib import Path
from datetime import datetime, timedelta

from flask import (
    Flask, g, jsonify, redirect, render_template, request, session
)
from werkzeug.exceptions import HTTPException

import logic as judge   # 판정 로직(logic.py)
from store import Repo

from auth import AuthService
from test_staff_repository import TestStaffRepository

ROLES = {"GUARDIAN", "CAREGIVER", "NURSE"}
ROOT = Path(__file__).resolve().parent.parent   # 저장소 루트(yolo26s.pt가 있는 곳)


def _default_model():
    p = ROOT / "yolo26s.pt"
    return str(p) if p.exists() else ""


class Config:
    DB_PATH = os.environ.get("AOD_DB_PATH", str(Path(__file__).resolve().parent / "aod.db"))
    # YOLO 가중치. 비어 있으면 이미지 입력(/api/frame의 image)은 쓸 수 없고 detections JSON만 받는다.
    MODEL_PATH = os.environ.get("AOD_MODEL_PATH") or _default_model()
    # COCO 사전학습 모델(yolo26s.pt)로 시험할 때의 라벨 대응. 휠체어·수액걸이는 COCO에 없어 직접 학습한
    # 가중치가 있어야 한다. 학습한 가중치의 클래스 이름이 TB_OBJ_CLASS와 같으면 이 대응은 필요 없다.
    LABEL_MAP = {"chair": "의자", "backpack": "가방", "handbag": "가방", "bed": "병상(이동침대)"}


class ApiError(Exception):
    def __init__(self, code, message, status=400):
        self.code, self.message, self.status = code, message, status


def need(body, *keys):
    for k in keys:
        if body.get(k) in (None, ""):
            raise ApiError("missing_field", f"'{k}' 값이 필요합니다.")


def valid_polygon(p):
    if not (isinstance(p, list) and len(p) >= 3 and all(isinstance(v, list) and len(v) == 2 for v in p)):
        raise ApiError("bad_polygon", "polygon은 [[x,y], ...] 형식의 3개 이상 꼭짓점이어야 합니다.")


def valid_hhmm(s):
    try:
        judge.hhmm_to_min(s)
        if not (0 <= int(s[:2]) < 24 and 0 <= int(s[3:]) < 60 and len(s) == 5):
            raise ValueError
    except Exception:
        raise ApiError("bad_time", "시각은 'HH:MM'(24시간) 형식이어야 합니다.")


def create_app(config=None, repo_factory=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    app.secret_key = os.environ.get(
        "WARD_CLEAR_SECRET_KEY",
        "dev-only-change-this-key"
    )

    if config:
        app.config.update(config)
    cfg = judge.TUNING   # 판정 기준값(logic.py)
    factory = repo_factory or (lambda: Repo(app.config["DB_PATH"]))
    sessions = {}
    lock = threading.Lock()
    detector = {"obj": None}
    test_detector = {"obj": None}  # 의자·가방 테스트 전용 모델

    boot = factory()
    boot.init()
    boot.close()

    # 직원 로그인 인증 서비스
    staff_repository = TestStaffRepository()
    auth_service = AuthService(staff_repository)

    def repo():
        if "repo" not in g:
            g.repo = factory()
        return g.repo

    @app.teardown_appcontext
    def _close(_):
        r = g.pop("repo", None)
        if r is not None:
            r.close()

    @app.after_request
    def _cors(resp):  # 화면을 다른 포트에서 열 때를 위한 개발용 설정
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,PATCH,DELETE,OPTIONS"
        return resp

    @app.route("/api/<path:_p>", methods=["OPTIONS"])
    def _options(_p):
        return "", 204

    @app.errorhandler(ApiError)
    def _api_error(e):
        return jsonify(error={"code": e.code, "message": e.message}), e.status

    @app.errorhandler(404)
    def _404(_):
        return jsonify(error={"code": "not_found", "message": "경로가 없습니다."}), 404

    @app.errorhandler(Exception)
    def _500(e):
        if isinstance(e, HTTPException):
            return jsonify(error={"code": e.name.lower().replace(" ", "_"), "message": e.description}), e.code
        app.logger.exception(e)
        return jsonify(error={"code": "server_error", "message": str(e)}), 500

    def body():
        return request.get_json(silent=True) or {}

    def ts_of(b=None):
        v = (b or {}).get("ts") if b is not None else None
        v = v if v is not None else request.args.get("ts")
        try:
            return judge.parse_ts(v)
        except Exception:
            raise ApiError("bad_ts", "ts는 ISO 8601 문자열 또는 에폭 초여야 합니다.")

    def must(obj, what):
        if obj is None:
            raise ApiError("not_found", f"{what}을(를) 찾을 수 없습니다.", 404)
        return obj

    # ------------------------------------------------------------------ 기본
    @app.get("/")
    def index():  # 개발용 확인 화면(읽기 전용). 실제 화면은 김나라가 이 자리를 교체한다.
        auth = login_required()
        if auth:
            return auth
        return redirect("/dashboard")

    @app.get("/test")
    def test_page():  # /test 는 YOLO 탐지 시험 화면(/yolo-test)으로 보낸다
        return redirect("/yolo-test")

    @app.get("/pipeline-test")
    def pipeline_test_page():  # 개발용: 웹캠·영상 파일 프레임을 /api/frame에 보내 판정을 확인하는 화면(기존 /test)
        return render_template("test.html")

    @app.get("/alerts")
    def alerts_page():
        auth = login_required()
        if auth:
            return auth
        return render_template("alerts.html")
    
    @app.get("/login")
    def login_page():
        return render_template("login.html")

    @app.post("/api/login")
    def login_api():
        data = body()

        login_id = data.get("user_id", "")
        password = data.get("password", "")

        staff = auth_service.authenticate(login_id, password)

        if not staff:
            return jsonify({
                "success": False,
                "message": "아이디 또는 비밀번호를 확인해 주세요."
            }), 401

        session.clear()
        session["staff"] = staff

        return jsonify({
            "success": True,
            "staff": staff
        })

    @app.post("/api/logout")
    def logout_api():
        session.clear()
        return jsonify({"success": True})

    def login_required():
        if not session.get("staff"):
            return redirect("/login")
        return None

    @app.get("/settings")
    def settings_page():
        auth = login_required()
        if auth:
            return auth
        return render_template("settings.html")
    
    @app.get("/history")
    def history_page():
        auth = login_required()
        if auth:
            return auth
        return render_template("history.html")
    
    @app.get("/yolo-test")
    def yolo_test_page(): # 개발용: YOLO26 의자·가방 탐지 전용 테스트 화면
        return render_template("yolo_test.html")

    @app.post("/api/test/detect")
    def test_detect():
        # HTML에서 전송한 이미지 받기
        file = request.files.get("frame")

        if file is None:
            raise ApiError("missing_image", "frame 이미지가 필요합니다.")

        # 테스트 전용 YOLO 모델 최초 1회 로딩
        with lock:
            if test_detector["obj"] is None:
                model_path = ROOT / "model" / "yolo26s.pt"

                if not model_path.exists():
                    raise ApiError(
                        "model_not_found",
                        "model/yolo26s.pt 파일이 없습니다.",
                        500
                    )

                try:
                    from ultralytics import YOLO
                except ImportError:
                    raise ApiError(
                        "missing_dependency",
                        "ultralytics 패키지를 설치해야 합니다.",
                        500
                    )

                test_detector["obj"] = YOLO(str(model_path))

        # 이미지 읽기
        import cv2
        import numpy as np

        raw = np.frombuffer(file.read(), np.uint8)
        img = cv2.imdecode(raw, cv2.IMREAD_COLOR)

        if img is None:
            raise ApiError("bad_image", "이미지를 읽을 수 없습니다.")

        # YOLO 객체 탐지
        with lock:
            results = test_detector["obj"](
                img,
                conf=0.25,
                verbose=False
            )[0]

        detections = []

        # 의자와 가방만 추출
        target_classes = {"chair", "backpack", "handbag"}

        for box in results.boxes:
            class_id = int(box.cls[0])
            class_name = results.names[class_id]

            if class_name in target_classes:
                detections.append({
                    "class": class_name,
                    "confidence": round(float(box.conf[0]), 3),
                    "box": [
                        round(float(v))
                        for v in box.xyxy[0].tolist()
                    ]
                })

        return jsonify({
            "success": True,
            "detections": detections
        })

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", time=datetime.now().isoformat(timespec="seconds"),
                       detector_ready=bool(app.config["MODEL_PATH"]))
    @app.get("/dashboard")
    def dashboard_page():
        auth = login_required()
        if auth:
            return auth
        return render_template("dashboard.html")

    

    # ------------------------------------------------------- 카메라·구역·설정
    @app.get("/api/cameras")
    def cameras_list():
        return jsonify(cameras=repo().cameras())

    @app.post("/api/cameras")
    def cameras_add():
        b = body()
        need(b, "camera_name", "source_type", "source_url")
        if b["source_type"] not in ("FILE", "STREAM"):
            raise ApiError("bad_source_type", "source_type은 FILE 또는 STREAM입니다.")
        cid = repo().add_camera(b["camera_name"], b.get("location"), b["source_type"], b["source_url"])
        return jsonify(camera_id=cid), 201

    @app.get("/api/zones")
    def zones_list():
        cam = request.args.get("camera_id", type=int)
        return jsonify(zones=repo().zones(cam, with_schedules=True))

    @app.post("/api/zones")
    def zones_add():
        b = body()
        need(b, "camera_id", "zone_name", "polygon")
        valid_polygon(b["polygon"])
        must(repo().camera(b["camera_id"]), "카메라")
        zid = repo().add_zone(b["camera_id"], b["zone_name"], b.get("zone_type"), b["polygon"])
        return jsonify(zone_id=zid), 201

    @app.put("/api/zones/<int:zid>")
    def zones_update(zid):
        b = body()
        need(b, "zone_name", "polygon")
        valid_polygon(b["polygon"])
        must(repo().zone(zid), "구역")
        repo().update_zone(zid, b["zone_name"], b.get("zone_type"), b["polygon"])
        return jsonify(zone_id=zid)

    @app.delete("/api/zones/<int:zid>")
    def zones_delete(zid):
        must(repo().zone(zid), "구역")
        repo().delete_zone(zid)
        return "", 204

    @app.get("/api/zones/<int:zid>/schedules")
    def sched_get(zid):
        must(repo().zone(zid), "구역")
        return jsonify(schedules=repo().schedules(zid))

    @app.put("/api/zones/<int:zid>/schedules")
    def sched_put(zid):
        b = body()
        must(repo().zone(zid), "구역")
        items = b.get("schedules")
        if not isinstance(items, list):
            raise ApiError("missing_field", "'schedules' 배열이 필요합니다.")
        for it in items:
            need(it, "start_time", "end_time", "grace_sec")
            valid_hhmm(it["start_time"]); valid_hhmm(it["end_time"])
            if not isinstance(it["grace_sec"], int) or it["grace_sec"] <= 0:
                raise ApiError("bad_grace", "grace_sec는 1 이상의 정수(초)여야 합니다.")
        repo().replace_schedules(zid, items)
        return jsonify(schedules=repo().schedules(zid))

    # ---------------------------------------------------- 클래스·규칙·담당자
    @app.get("/api/classes")
    def classes_list():
        return jsonify(classes=repo().classes())

    @app.get("/api/combo-rules")
    def rules_list():
        return jsonify(rules=repo().rules())

    @app.patch("/api/combo-rules/<int:rid>")
    def rules_patch(rid):
        b = body()
        if b.get("use_yn") not in ("Y", "N"):
            raise ApiError("bad_use_yn", "use_yn은 Y 또는 N입니다.")
        if repo().set_rule_use(rid, b["use_yn"]) == 0:
            raise ApiError("not_found", "규칙을 찾을 수 없습니다.", 404)
        return jsonify(rule_id=rid, use_yn=b["use_yn"])

    @app.get("/api/staff")
    def staff_list():
        return jsonify(staff=repo().staff())

    @app.post("/api/staff")
    def staff_add():
        b = body()
        need(b, "staff_name", "staff_role")
        if b["staff_role"] not in ROLES:
            raise ApiError("bad_role", "staff_role은 GUARDIAN, CAREGIVER, NURSE 중 하나입니다.")
        sid = repo().add_staff(b["staff_name"], b["staff_role"], int(b.get("escalation_order", 1)))
        return jsonify(staff_id=sid), 201

    # --------------------------------------------------------- 세션·프레임
    @app.post("/api/session")
    def session_start():
        b = body()
        need(b, "camera_id")
        must(repo().camera(b["camera_id"]), "카메라")
        sid = uuid.uuid4().hex
        sessions[sid] = judge.SessionState(b["camera_id"])
        return jsonify(session_id=sid), 201

    @app.delete("/api/session/<sid>")
    def session_end(sid):
        if sessions.pop(sid, None) is None:
            raise ApiError("not_found", "세션을 찾을 수 없습니다.", 404)
        return "", 204

    def first_staff(r):
        st = r.staff()
        return st[0] if st else None

    def run_frame(sid, detections, ts):
        r = repo()
        state = sessions.get(sid)
        if state is None:
            raise ApiError("no_session", "세션이 없습니다. POST /api/session으로 먼저 시작하세요.", 404)
        classes = {c["CLASS_ID"]: c for c in r.classes()}
        rules = [(x["CLASS_ID_A"], x["CLASS_ID_B"]) for x in r.rules(only_active=True)]
        zones = r.zones(state.camera_id, with_schedules=True)
        for d in detections:
            if "class_id" not in d and "class_name" in d:
                match = [k for k, v in classes.items() if v["CLASS_NAME"] == d["class_name"]]
                if not match:
                    raise ApiError("bad_class", f"알 수 없는 class_name: {d['class_name']}")
                d["class_id"] = match[0]
            if d.get("class_id") not in classes:
                raise ApiError("bad_class", f"알 수 없는 class_id: {d.get('class_id')}")
            if not (isinstance(d.get("bbox"), list) and len(d["bbox"]) == 4):
                raise ApiError("bad_bbox", "bbox는 [x1,y1,x2,y2] 형식이어야 합니다.")
        res = judge.evaluate(state, detections, ts, zones, classes, rules, cfg)
        staff = first_staff(r)
        created, upgraded, closed, realerted = [], [], [], []
        for info in res["new_events"]:
            eid = r.add_event(info["zone_id"], info["class_id"], info["track_id"], info["first_seen"],
                              info["dwell_sec"], info["level"], info["conf"], info["bbox"], info["reason"])
            state.dwell[info["key"]]["event_id"] = eid
            if staff:
                r.add_alert(eid, staff["STAFF_ID"], judge.priority_of(info["level"], info["zone_type"]), ts, 1)
            created.append(eid)
        for info in res["level_ups"]:
            r.update_event_level(info["event_id"], info["level"], info["dwell_sec"], info["reason"])
            r.set_event_alert_priority(info["event_id"], judge.priority_of(info["level"], info["zone_type"]))
            upgraded.append(info["event_id"])
        for eid in dict.fromkeys(res["gone"]):
            ev = r.event(eid)
            if ev and ev["STATUS"] != "CLOSED":
                r.set_event_status(eid, "CLOSED", ts, "AUTO")
                r.add_action(eid, None, "AUTO_CLOSE", ts, "물체가 구역에서 사라짐")
                closed.append(eid)
        for eid in dict.fromkeys(res["still_present"]):
            ev = r.event(eid)
            if ev and ev["STATUS"] == "CONFIRMED":
                confirms = [a for a in r.actions(eid) if a["ACTION_TYPE"] == "CONFIRM"]
                if confirms and (ts - datetime.fromisoformat(confirms[-1]["ACTION_AT"])).total_seconds() > cfg.REALERT_SEC:
                    r.set_event_status(eid, "OPEN")
                    r.add_action(eid, None, "REALERT", ts, "조치 확인 후에도 물체가 남아 있음")
                    if staff:
                        r.add_alert(eid, staff["STAFF_ID"], judge.priority_of(ev["LEVEL_CD"], ev["ZONE_TYPE"]), ts, 1)
                    realerted.append(eid)
        escalated = do_escalate(r, ts)
        return {"detections": len(detections), "new_events": created, "level_ups": upgraded,
                "auto_closed": closed, "realerts": realerted, "escalated_alerts": escalated,
                "warning": None if staff else "등록된 담당자가 없어 알림이 생성되지 않았습니다."}

    @app.post("/api/frame")
    def frame():
        if request.files.get("image"):
            if not app.config["MODEL_PATH"]:
                raise ApiError("no_detector", "AOD_MODEL_PATH가 설정되지 않아 이미지 입력을 쓸 수 없습니다. "
                               "detections JSON을 보내세요.", 501)
            import cv2
            import numpy as np
            raw = np.frombuffer(request.files["image"].read(), np.uint8)
            img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
            if img is None:
                raise ApiError("bad_image", "이미지를 읽을 수 없습니다.")
            sid = request.form.get("session_id")
            ts = judge.parse_ts(request.form.get("ts"))
            with lock:
                if detector["obj"] is None:
                    from detector import Detector
                    detector["obj"] = Detector(app.config["MODEL_PATH"],
                                               {c["CLASS_NAME"]: c["CLASS_ID"] for c in repo().classes()},
                                               app.config["LABEL_MAP"])
                dets = detector["obj"].track(img)
                out = run_frame(sid, dets, ts)
            out["detection_list"] = dets
            return jsonify(out)
        b = body()
        need(b, "session_id")
        if not isinstance(b.get("detections"), list):
            raise ApiError("missing_field", "'detections' 배열 또는 image 파일이 필요합니다.")
        with lock:
            out = run_frame(b["session_id"], b["detections"], ts_of(b))
        return jsonify(out)

    # ------------------------------------------------------ 이벤트·알림·조치
    @app.get("/api/events")
    def events_list():
        a = request.args
        return jsonify(events=repo().events(a.get("status"), a.get("zone_id", type=int), a.get("level"),
                                            a.get("from"), a.get("to"), a.get("limit", 200, type=int)))

    @app.get("/api/events/<int:eid>")
    def events_get(eid):
        ev = must(repo().event(eid), "이벤트")
        ev["alerts"] = repo().alerts(event_id=eid)
        ev["actions"] = repo().actions(eid)
        return jsonify(ev)

    @app.post("/api/events/<int:eid>/confirm")
    def events_confirm(eid):
        b = body()
        ev = must(repo().event(eid), "이벤트")
        if ev["STATUS"] == "CLOSED":
            raise ApiError("already_closed", "이미 종결된 이벤트입니다.", 409)
        ts = ts_of(b)
        repo().set_event_status(eid, "CONFIRMED")
        repo().add_action(eid, b.get("staff_id"), "CONFIRM", ts, b.get("memo"))
        repo().mark_event_alerts_read(eid, ts)
        return jsonify(event_id=eid, status="CONFIRMED")

    @app.post("/api/events/<int:eid>/clip")
    def events_clip(eid):  # 녹화 모듈이 클립 저장 후 경로를 등록한다
        b = body()
        need(b, "clip_path")
        must(repo().event(eid), "이벤트")
        repo().set_clip(eid, b["clip_path"])
        return jsonify(event_id=eid, clip_path=b["clip_path"])

    @app.post("/api/events/<int:eid>/feedback")
    def events_feedback(eid):  # 추가 기능: 오경보 피드백
        b = body()
        if not isinstance(b.get("false_alarm"), bool):
            raise ApiError("missing_field", "'false_alarm'(true/false)이 필요합니다.")
        must(repo().event(eid), "이벤트")
        fid = repo().add_feedback(eid, b["false_alarm"], ts_of(b))
        return jsonify(feedback_id=fid), 201

    @app.get("/api/alerts")
    def alerts_list():
        a = request.args
        return jsonify(alerts=repo().alerts(a.get("staff_id", type=int), a.get("unread") in ("1", "true"),
                                            a.get("event_id", type=int)))

    @app.post("/api/alerts/<int:aid>/read")
    def alerts_read(aid):
        must(repo().alert(aid), "알림")
        repo().mark_read(aid, ts_of(body()))
        return jsonify(alert_id=aid)

    def do_escalate(r, now):
        staff = r.staff()
        made = []
        for al in r.pending_escalations():
            sent = datetime.fromisoformat(al["SENT_AT"])
            step = al["ESCALATION_STEP"]
            if (now - sent) >= timedelta(minutes=cfg.ESCALATION_MINUTES) and step < len(staff):
                nxt = staff[step]  # 0-index: step번째 다음 담당자
                made.append(r.add_alert(al["EVENT_ID"], nxt["STAFF_ID"], al["PRIORITY"], now, step + 1))
        return made

    @app.post("/api/alerts/escalate")
    def alerts_escalate():
        made = do_escalate(repo(), ts_of(body()))
        return jsonify(created_alerts=made)

    # ------------------------------------------------------------------ 이력
    @app.get("/api/stats/zones")
    def stats_zones():
        return jsonify(zones=repo().zone_counts(request.args.get("from"), request.args.get("to")))

    return app


if __name__ == "__main__":
    factory = None
    if os.environ.get("AOD_DB", "sqlite").lower() == "oracle":
        # AOD_DB=oracle 이면 Oracle에 저장한다. 비밀번호는 시작할 때 입력창으로만 받는다(환경변수 AOD_ORACLE_*).
        from oracle_store import OracleRepo   # oracledb는 Oracle을 쓸 때만 불러온다
        factory = OracleRepo
        print("저장소: Oracle", flush=True)
    else:
        print("저장소: SQLite (Oracle을 쓰려면 AOD_DB=oracle)", flush=True)
    create_app(repo_factory=factory).run(host=os.environ.get("AOD_HOST", "127.0.0.1"),
                                         port=int(os.environ.get("AOD_PORT", "5000")), debug=False)
