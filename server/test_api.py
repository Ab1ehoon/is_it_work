import pytest

from app import create_app

POLY = [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]


def box(cx, cy, w=100, h=100):
    return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]


@pytest.fixture
def ctx(tmp_path):
    app = create_app({"DB_PATH": str(tmp_path / "t.db"), "MODEL_PATH": "", "TESTING": True})
    c = app.test_client()
    cam = c.post("/api/cameras", json={"camera_name": "3F", "source_type": "FILE", "source_url": "a.mp4"}).get_json()["camera_id"]
    zone = c.post("/api/zones", json={"camera_id": cam, "zone_name": "복도A", "zone_type": "복도", "polygon": POLY}).get_json()["zone_id"]
    c.put(f"/api/zones/{zone}/schedules", json={"schedules": [{"start_time": "22:00", "end_time": "06:00", "grace_sec": 10}]})
    c.post("/api/staff", json={"staff_name": "요양보호사A", "staff_role": "CAREGIVER", "escalation_order": 1})
    c.post("/api/staff", json={"staff_name": "간호A", "staff_role": "NURSE", "escalation_order": 2})
    sid = c.post("/api/session", json={"camera_id": cam}).get_json()["session_id"]
    return c, sid, zone


def t(sec, hh=23, mm=0):
    return f"2026-12-20T{hh:02d}:{mm:02d}:{sec:02d}"


def frame(c, sid, ts, dets):
    r = c.post("/api/frame", json={"session_id": sid, "ts": ts, "detections": dets})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def chair(tid=1, cx=500, cy=500):
    return {"class_name": "의자", "track_id": tid, "bbox": box(cx, cy), "conf": 0.9}


def test_check_then_danger_and_priority(ctx):
    c, sid, zone = ctx
    assert frame(c, sid, t(0), [chair()])["new_events"] == []
    assert frame(c, sid, t(9), [chair()])["new_events"] == []
    out = frame(c, sid, t(10), [chair()])
    assert len(out["new_events"]) == 1
    eid = out["new_events"][0]
    ev = c.get(f"/api/events/{eid}").get_json()
    assert ev["LEVEL_CD"] == "CHECK" and ev["STATUS"] == "OPEN" and ev["alerts"][0]["PRIORITY"] == 2
    assert "위치 변화 없이" in ev["REASON"]
    out = frame(c, sid, t(20), [chair()])
    assert out["level_ups"] == [eid]
    ev = c.get(f"/api/events/{eid}").get_json()
    assert ev["LEVEL_CD"] == "DANGER" and ev["alerts"][0]["PRIORITY"] == 1
    assert frame(c, sid, t(22), [chair()])["new_events"] == []  # 같은 이벤트를 중복 생성하지 않음


def test_outside_night_window_ignored(ctx):
    c, sid, _ = ctx
    frame(c, sid, "2026-12-20T14:00:00", [chair()])
    out = frame(c, sid, "2026-12-20T14:01:00", [chair()])
    assert out["new_events"] == []


def test_auto_close_when_object_gone(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair()])
    eid = frame(c, sid, t(10), [chair()])["new_events"][0]
    out = frame(c, sid, t(20), [])  # 3초 유예를 넘겨 안 보임
    assert out["auto_closed"] == [eid]
    ev = c.get(f"/api/events/{eid}").get_json()
    assert ev["STATUS"] == "CLOSED" and ev["CLOSE_TYPE"] == "AUTO"
    assert ev["actions"][-1]["ACTION_TYPE"] == "AUTO_CLOSE"


def test_occlusion_grace_keeps_timer(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair()])
    frame(c, sid, t(5), [])           # 5초 안 보임 (유예 3초 초과 -> 타이머 초기화)
    out = frame(c, sid, t(11), [chair()])
    assert out["new_events"] == []     # 다시 시작했으므로 아직 방치 아님


def test_short_occlusion_keeps_timer(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair()])
    frame(c, sid, t(4), [chair()])
    frame(c, sid, t(6), [])            # 2초 가림 (유예 3초 이내)
    out = frame(c, sid, t(10), [chair()])
    assert len(out["new_events"]) == 1  # 최초 t(0) 기준으로 10초 경과


def test_moving_object_resets(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair(cx=500)])
    frame(c, sid, t(5), [chair(cx=700)])       # 크게 이동
    out = frame(c, sid, t(12), [chair(cx=700)])
    assert out["new_events"] == []


def test_in_use_wheelchair_excluded_and_empty_counts(ctx):
    c, sid, _ = ctx
    wc_in = {"class_name": "휠체어(탑승)", "track_id": 2, "bbox": box(300, 300), "conf": 0.9}
    frame(c, sid, t(0), [wc_in])
    assert frame(c, sid, t(30), [wc_in])["new_events"] == []
    wc_empty = {"class_name": "휠체어(빈)", "track_id": 3, "bbox": box(300, 300), "conf": 0.9}
    frame(c, sid, t(31), [wc_empty])
    assert len(frame(c, sid, t(41), [wc_empty])["new_events"]) == 1


def test_combo_rule_and_toggle(ctx):
    c, sid, _ = ctx
    iv = {"class_name": "수액걸이", "track_id": 4, "bbox": box(500, 500), "conf": 0.9}
    bed = {"class_name": "병상(이동침대)", "track_id": 5, "bbox": box(560, 500, 300, 120), "conf": 0.9}
    frame(c, sid, t(0), [iv, bed])
    out = frame(c, sid, t(15), [iv, bed])
    assert [e for e in out["new_events"]] == []  # 이동 중으로 정상 처리 (침대는 방치 후보이긴 함)
    rules = c.get("/api/combo-rules").get_json()["rules"]
    for r in rules:
        c.patch(f"/api/combo-rules/{r['RULE_ID']}", json={"use_yn": "N"})
    frame(c, sid, t(40), [iv, bed])            # 규칙을 끈 시점부터 타이머 시작
    out = frame(c, sid, t(50), [iv, bed])
    assert out["new_events"]                    # 규칙을 끄면 방치로 판정


def test_confirm_realert_escalate(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair()])
    eid = frame(c, sid, t(10), [chair()])["new_events"][0]
    # 5분 뒤 미확인 -> 다음 담당자
    out = c.post("/api/alerts/escalate", json={"ts": t(10, 23, 5)}).get_json()
    assert len(out["created_alerts"]) == 1
    alerts = c.get(f"/api/alerts?event_id={eid}").get_json()["alerts"]
    assert {a["STAFF_NAME"] for a in alerts} == {"요양보호사A", "간호A"}
    # 더 넘길 담당자가 없으면 추가 생성 없음
    assert c.post("/api/alerts/escalate", json={"ts": t(10, 23, 30)}).get_json()["created_alerts"] == []
    # 조치 확인 -> CONFIRMED, 알림 읽음
    r = c.post(f"/api/events/{eid}/confirm", json={"staff_id": 1, "ts": t(0, 23, 31)})
    assert r.get_json()["status"] == "CONFIRMED"
    assert c.get("/api/alerts?unread=1").get_json()["alerts"] == []
    # 확인 후에도 물체가 남아 있으면 60초 뒤 재알림
    frame(c, sid, t(0, 23, 32), [chair()])
    out = frame(c, sid, t(5, 23, 33), [chair()])
    assert out["realerts"] == [eid]
    assert c.get(f"/api/events/{eid}").get_json()["STATUS"] == "OPEN"


def test_history_and_stats(ctx):
    c, sid, zone = ctx
    frame(c, sid, t(0), [chair()])
    frame(c, sid, t(10), [chair()])
    assert len(c.get("/api/events?status=OPEN").get_json()["events"]) == 1
    z = c.get("/api/stats/zones").get_json()["zones"]
    assert z[0]["EVENT_CNT"] == 1 and z[0]["OPEN_CNT"] == 1


def test_validation_errors(ctx):
    c, sid, zone = ctx
    assert c.post("/api/zones", json={"camera_id": 1, "zone_name": "x", "polygon": [[0, 0]]}).status_code == 400
    r = c.put(f"/api/zones/{zone}/schedules", json={"schedules": [{"start_time": "25:00", "end_time": "06:00", "grace_sec": 5}]})
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "bad_time"
    assert c.post("/api/frame", json={"session_id": "nope", "detections": []}).status_code == 404
    assert c.post("/api/frame", json={"session_id": sid, "detections": [{"class_name": "없음", "bbox": [0, 0, 1, 1]}]}).status_code == 400
    assert c.get("/api/events/999").status_code == 404
    assert c.post("/api/staff", json={"staff_name": "x", "staff_role": "ADMIN"}).status_code == 400
    assert c.post("/api/frame", json={"session_id": sid}).status_code == 400
    assert c.get("/nope").status_code == 404
    assert c.post("/api/health").status_code == 405


def test_image_without_model_is_501(ctx):
    c, sid, _ = ctx
    import io
    r = c.post("/api/frame", data={"session_id": sid, "image": (io.BytesIO(b"x"), "f.jpg")},
               content_type="multipart/form-data")
    assert r.status_code == 501


def test_index_and_health(ctx):
    c, sid, zone = ctx
    r = c.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith(("/login", "/dashboard"))
    h = c.get("/api/health").get_json()
    assert h["status"] == "ok" and h["detector_ready"] is False


def test_legacy_webcam_routes_are_gone(ctx):
    c, sid, zone = ctx
    assert c.get("/api/rooms").status_code in (404, 405)
    assert c.post("/api/session/start", json={}).status_code in (404, 405)


def test_dev_test_page_served(ctx):
    c, sid, zone = ctx
    html = c.get("/pipeline-test").get_data(as_text=True)
    assert "방치 감지 시험 화면" in html and "/api/frame" in html


def test_test_redirects_to_yolo_test(ctx):
    c, sid, zone = ctx
    r = c.get("/test")
    assert r.status_code in (301, 302) and r.headers["Location"].endswith("/yolo-test")


def test_track_id_change_keeps_timer(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair(tid=1)])
    frame(c, sid, t(2), [chair(tid=2)])        # 추적기가 ID를 새로 매김 (같은 위치, 유예 3초 이내)
    out = frame(c, sid, t(10), [chair(tid=2)])
    assert len(out["new_events"]) == 1         # 최초 t(0) 기준으로 10초 경과


def test_track_id_change_after_grace_starts_new_timer(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair(tid=1)])
    frame(c, sid, t(5), [chair(tid=2)])        # 3초 유예를 넘겨 사라졌다가 새 ID로 나타남
    out = frame(c, sid, t(10), [chair(tid=2)])
    assert out["new_events"] == []             # t(5)부터 다시 시작했으므로 아직 방치 아님


def test_track_id_change_far_away_is_not_adopted(ctx):
    c, sid, _ = ctx
    frame(c, sid, t(0), [chair(tid=1, cx=300)])
    frame(c, sid, t(2), [chair(tid=2, cx=800)])  # 멀리 떨어진 다른 물체
    out = frame(c, sid, t(10), [chair(tid=2, cx=800)])
    assert out["new_events"] == []


def test_end_to_end_zone_schedule_to_close(tmp_path):
    """빈 서버에서 시작해 카메라, 구역, 시간대, 세션, 프레임, 이벤트, 알림, 조치, 종료까지 한 번에 확인한다."""
    app = create_app({"DB_PATH": str(tmp_path / "e2e.db"), "MODEL_PATH": "", "TESTING": True})
    c = app.test_client()

    # 1) 카메라와 구역: 왼쪽(복도A)과 오른쪽(병실B), 지울 임시 구역
    cam = c.post("/api/cameras", json={"camera_name": "3F", "source_type": "FILE", "source_url": "a.mp4"}).get_json()["camera_id"]
    left = [[0, 0], [500, 0], [500, 1000], [0, 1000]]
    right = [[500, 0], [1000, 0], [1000, 1000], [500, 1000]]
    za = c.post("/api/zones", json={"camera_id": cam, "zone_name": "복도A", "zone_type": "복도", "polygon": left}).get_json()["zone_id"]
    zb = c.post("/api/zones", json={"camera_id": cam, "zone_name": "병실B", "zone_type": "병실", "polygon": right}).get_json()["zone_id"]
    zc = c.post("/api/zones", json={"camera_id": cam, "zone_name": "임시", "polygon": left}).get_json()["zone_id"]
    assert len(c.get(f"/api/zones?camera_id={cam}").get_json()["zones"]) == 3
    assert c.delete(f"/api/zones/{zc}").status_code == 204
    assert len(c.get(f"/api/zones?camera_id={cam}").get_json()["zones"]) == 2

    # 2) 시간대: A는 야간 10초, B는 주간에만 감시한다
    c.put(f"/api/zones/{za}/schedules", json={"schedules": [{"start_time": "22:00", "end_time": "06:00", "grace_sec": 10}]})
    c.put(f"/api/zones/{zb}/schedules", json={"schedules": [{"start_time": "08:00", "end_time": "20:00", "grace_sec": 10}]})
    assert len(c.get(f"/api/zones/{zb}/schedules").get_json()["schedules"]) == 1

    # 3) 담당자와 세션
    p1 = c.post("/api/staff", json={"staff_name": "요양보호사A", "staff_role": "CAREGIVER", "escalation_order": 1}).get_json()["staff_id"]
    c.post("/api/staff", json={"staff_name": "간호A", "staff_role": "NURSE", "escalation_order": 2})
    sid = c.post("/api/session", json={"camera_id": cam}).get_json()["session_id"]

    # 4) 밤 23시: A의 의자만 방치로 판정되고, 감시 시간이 아닌 B는 무시된다
    both = [chair(tid=1, cx=250), chair(tid=2, cx=750)]
    frame(c, sid, t(0), both)
    out = frame(c, sid, t(10), both)
    assert len(out["new_events"]) == 1
    ev_a = out["new_events"][0]
    assert c.get(f"/api/events/{ev_a}").get_json()["ZONE_ID"] == za

    # 5) 실행 중에 B의 시간대를 야간 5초로 바꾸면 바로 적용된다
    c.put(f"/api/zones/{zb}/schedules", json={"schedules": [{"start_time": "22:00", "end_time": "06:00", "grace_sec": 5}]})
    out = frame(c, sid, t(20), both)
    assert out["level_ups"] == [ev_a]          # A는 20초 경과로 위험 단계
    out = frame(c, sid, t(26), both)
    assert len(out["new_events"]) == 1         # B는 변경 후 6초 경과로 확인 필요
    ev_b = out["new_events"][0]
    assert c.get(f"/api/events/{ev_b}").get_json()["ZONE_ID"] == zb

    # 6) 이력과 구역별 통계
    assert len(c.get(f"/api/events?zone_id={za}").get_json()["events"]) == 1
    stats = {z["ZONE_NAME"]: z["EVENT_CNT"] for z in c.get("/api/stats/zones").get_json()["zones"]}
    assert stats == {"복도A": 1, "병실B": 1}

    # 7) 알림 확인: A만 조치하면 B 알림은 읽지 않은 상태로 남는다
    assert len(c.get("/api/alerts?unread=1").get_json()["alerts"]) == 2
    assert c.post(f"/api/events/{ev_a}/confirm", json={"staff_id": p1, "ts": t(30)}).get_json()["status"] == "CONFIRMED"
    unread = c.get("/api/alerts?unread=1").get_json()["alerts"]
    assert len(unread) == 1 and unread[0]["ZONE_ID"] == zb

    # 8) B 구역을 지우면 유예 시간 뒤 B의 열린 이벤트가 자동 종료된다
    assert c.delete(f"/api/zones/{zb}").status_code == 204
    out = frame(c, sid, t(40), [chair(tid=1, cx=250)])
    assert out["auto_closed"] == [ev_b]
    assert c.get(f"/api/events/{ev_a}").get_json()["STATUS"] == "CONFIRMED"

    # 9) 물체가 치워지면 A도 자동 종료되고 조치 기록이 남는다
    out = frame(c, sid, t(50), [])
    assert out["auto_closed"] == [ev_a]
    ev = c.get(f"/api/events/{ev_a}").get_json()
    assert ev["STATUS"] == "CLOSED" and ev["CLOSE_TYPE"] == "AUTO"
    assert [a["ACTION_TYPE"] for a in ev["actions"]] == ["CONFIRM", "AUTO_CLOSE"]
    assert len(c.get("/api/events?status=CLOSED").get_json()["events"]) == 2

    # 10) 세션을 끝내면 이후 프레임은 거부된다
    assert c.delete(f"/api/session/{sid}").status_code == 204
    assert c.post("/api/frame", json={"session_id": sid, "detections": []}).status_code == 404
