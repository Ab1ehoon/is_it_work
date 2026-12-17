import threading
import uuid
from datetime import datetime, timedelta

import types

from flask import Blueprint, Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

from . import judge
from .config import Config
from .repo import Repo

ROLES = {"GUARDIAN", "CAREGIVER", "NURSE"}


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


def register(app, config=None, repo_factory=None, mount_frame=True, health_path="/api/health"):
    """기존 Flask 앱(app)에 방치 물체 감지 API를 붙인다. 경로는 API_SPEC.md와 같다.

    mount_frame=False이면 /api/frame을 등록하지 않고, 호출한 쪽이 반환값의 frame()을 직접 연결한다.
    (기존 웹캠 점검 모드의 /api/frame과 같은 경로를 나눠 쓰기 위함)
    """
    for k, v in vars(Config).items():
        if k.isupper():
            app.config.setdefault(k, v)
    if config:
        app.config.update(config)
    bp = Blueprint("aod", __name__)
    cfg = type("Cfg", (), {k: app.config[k] for k in (
        "OCCLUSION_GRACE_SEC", "MOVE_RATIO", "DANGER_MULTIPLIER", "COMBO_MARGIN_RATIO",
        "ESCALATION_MINUTES", "REALERT_SEC")})
    factory = repo_factory or (lambda: Repo(app.config["DB_PATH"]))
    sessions = {}
    lock = threading.Lock()
    detector = {"obj": None}

    boot = factory()
    boot.init()
    boot.close()

    def repo():
        if "repo" not in g:
            g.repo = factory()
        return g.repo

    @app.teardown_appcontext
    def _close(_):
        r = g.pop("repo", None)
        if r is not None:
            r.close()

    @bp.after_request
    def _cors(resp):  # 화면을 다른 포트에서 열 때를 위한 개발용 설정
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,PATCH,DELETE,OPTIONS"
        return resp

    @bp.route("/api/<path:_p>", methods=["OPTIONS"])
    def _options(_p):
        return "", 204

    @bp.errorhandler(ApiError)
    def _api_error(e):
        return jsonify(error={"code": e.code, "message": e.message}), e.status

    @bp.errorhandler(404)
    def _404(_):
        return jsonify(error={"code": "not_found", "message": "경로가 없습니다."}), 404

    @bp.errorhandler(Exception)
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
    def health():
        return jsonify(status="ok", time=datetime.now().isoformat(timespec="seconds"),
                       detector_ready=bool(app.config["MODEL_PATH"]))

    bp.add_url_rule(health_path, "health", health, methods=["GET"])

    # ------------------------------------------------------- 카메라·구역·설정
    @bp.get("/api/cameras")
    def cameras_list():
        return jsonify(cameras=repo().cameras())

    @bp.post("/api/cameras")
    def cameras_add():
        b = body()
        need(b, "camera_name", "source_type", "source_url")
        if b["source_type"] not in ("FILE", "STREAM"):
            raise ApiError("bad_source_type", "source_type은 FILE 또는 STREAM입니다.")
        cid = repo().add_camera(b["camera_name"], b.get("location"), b["source_type"], b["source_url"])
        return jsonify(camera_id=cid), 201

    @bp.get("/api/zones")
    def zones_list():
        cam = request.args.get("camera_id", type=int)
        return jsonify(zones=repo().zones(cam, with_schedules=True))

    @bp.post("/api/zones")
    def zones_add():
        b = body()
        need(b, "camera_id", "zone_name", "polygon")
        valid_polygon(b["polygon"])
        must(repo().camera(b["camera_id"]), "카메라")
        zid = repo().add_zone(b["camera_id"], b["zone_name"], b.get("zone_type"), b["polygon"])
        return jsonify(zone_id=zid), 201

    @bp.put("/api/zones/<int:zid>")
    def zones_update(zid):
        b = body()
        need(b, "zone_name", "polygon")
        valid_polygon(b["polygon"])
        must(repo().zone(zid), "구역")
        repo().update_zone(zid, b["zone_name"], b.get("zone_type"), b["polygon"])
        return jsonify(zone_id=zid)

    @bp.delete("/api/zones/<int:zid>")
    def zones_delete(zid):
        must(repo().zone(zid), "구역")
        repo().delete_zone(zid)
        return "", 204

    @bp.get("/api/zones/<int:zid>/schedules")
    def sched_get(zid):
        must(repo().zone(zid), "구역")
        return jsonify(schedules=repo().schedules(zid))

    @bp.put("/api/zones/<int:zid>/schedules")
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
    @bp.get("/api/classes")
    def classes_list():
        return jsonify(classes=repo().classes())

    @bp.get("/api/combo-rules")
    def rules_list():
        return jsonify(rules=repo().rules())

    @bp.patch("/api/combo-rules/<int:rid>")
    def rules_patch(rid):
        b = body()
        if b.get("use_yn") not in ("Y", "N"):
            raise ApiError("bad_use_yn", "use_yn은 Y 또는 N입니다.")
        if repo().set_rule_use(rid, b["use_yn"]) == 0:
            raise ApiError("not_found", "규칙을 찾을 수 없습니다.", 404)
        return jsonify(rule_id=rid, use_yn=b["use_yn"])

    @bp.get("/api/staff")
    def staff_list():
        return jsonify(staff=repo().staff())

    @bp.post("/api/staff")
    def staff_add():
        b = body()
        need(b, "staff_name", "staff_role")
        if b["staff_role"] not in ROLES:
            raise ApiError("bad_role", "staff_role은 GUARDIAN, CAREGIVER, NURSE 중 하나입니다.")
        sid = repo().add_staff(b["staff_name"], b["staff_role"], int(b.get("escalation_order", 1)))
        return jsonify(staff_id=sid), 201

    # --------------------------------------------------------- 세션·프레임
    @bp.post("/api/session")
    def session_start():
        b = body()
        need(b, "camera_id")
        must(repo().camera(b["camera_id"]), "카메라")
        sid = uuid.uuid4().hex
        sessions[sid] = judge.SessionState(b["camera_id"])
        return jsonify(session_id=sid), 201

    @bp.delete("/api/session/<sid>")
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

    def frame():
        if request.files.get("image"):
            if not app.config["MODEL_PATH"]:
                raise ApiError("no_detector", "AOD_MODEL_PATH가 설정되지 않아 이미지 입력을 쓸 수 없습니다. "
                               "detections JSON을 보내세요.", 501)
            import cv2
            import numpy as np
            if detector["obj"] is None:
                from .detector import Detector
                detector["obj"] = Detector(app.config["MODEL_PATH"],
                                           {c["CLASS_NAME"]: c["CLASS_ID"] for c in repo().classes()},
                                           app.config.get("LABEL_MAP"))
            raw = np.frombuffer(request.files["image"].read(), np.uint8)
            img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
            if img is None:
                raise ApiError("bad_image", "이미지를 읽을 수 없습니다.")
            sid = request.form.get("session_id")
            ts = judge.parse_ts(request.form.get("ts"))
            with lock:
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

    if mount_frame:
        bp.add_url_rule("/api/frame", "frame", frame, methods=["POST"])

    # ------------------------------------------------------ 이벤트·알림·조치
    @bp.get("/api/events")
    def events_list():
        a = request.args
        return jsonify(events=repo().events(a.get("status"), a.get("zone_id", type=int), a.get("level"),
                                            a.get("from"), a.get("to"), a.get("limit", 200, type=int)))

    @bp.get("/api/events/<int:eid>")
    def events_get(eid):
        ev = must(repo().event(eid), "이벤트")
        ev["alerts"] = repo().alerts(event_id=eid)
        ev["actions"] = repo().actions(eid)
        return jsonify(ev)

    @bp.post("/api/events/<int:eid>/confirm")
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

    @bp.post("/api/events/<int:eid>/clip")
    def events_clip(eid):  # 녹화 모듈이 클립 저장 후 경로를 등록한다
        b = body()
        need(b, "clip_path")
        must(repo().event(eid), "이벤트")
        repo().set_clip(eid, b["clip_path"])
        return jsonify(event_id=eid, clip_path=b["clip_path"])

    @bp.post("/api/events/<int:eid>/feedback")
    def events_feedback(eid):  # 추가 기능: 오경보 피드백
        b = body()
        if not isinstance(b.get("false_alarm"), bool):
            raise ApiError("missing_field", "'false_alarm'(true/false)이 필요합니다.")
        must(repo().event(eid), "이벤트")
        fid = repo().add_feedback(eid, b["false_alarm"], ts_of(b))
        return jsonify(feedback_id=fid), 201

    @bp.get("/api/alerts")
    def alerts_list():
        a = request.args
        return jsonify(alerts=repo().alerts(a.get("staff_id", type=int), a.get("unread") in ("1", "true"),
                                            a.get("event_id", type=int)))

    @bp.post("/api/alerts/<int:aid>/read")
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

    @bp.post("/api/alerts/escalate")
    def alerts_escalate():
        made = do_escalate(repo(), ts_of(body()))
        return jsonify(created_alerts=made)

    # ------------------------------------------------------------------ 이력
    @bp.get("/api/stats/zones")
    def stats_zones():
        return jsonify(zones=repo().zone_counts(request.args.get("from"), request.args.get("to")))

    def frame_from_outside():
        """블루프린트 밖(기존 /api/frame)에서 호출할 때도 오류를 같은 JSON 형식으로 돌려준다."""
        try:
            return frame()
        except ApiError as e:
            return jsonify(error={"code": e.code, "message": e.message}), e.status

    app.register_blueprint(bp)
    return types.SimpleNamespace(frame=frame_from_outside)


def create_app(config=None, repo_factory=None):
    """단독 실행·테스트용. 합쳐진 서버(server/app.py)는 register()를 쓴다."""
    app = Flask(__name__)
    register(app, config, repo_factory)

    @app.errorhandler(404)
    def _404(_):
        return jsonify(error={"code": "not_found", "message": "경로가 없습니다."}), 404

    @app.errorhandler(HTTPException)
    def _http(e):
        return jsonify(error={"code": e.name.lower().replace(" ", "_"), "message": e.description}), e.code

    return app
