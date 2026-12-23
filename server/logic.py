"""방치 판정 로직 (순수 함수, DB와 Flask에 의존하지 않는다). 담당: 손선아

규칙을 튜닝·교체해도 API 코드는 바뀌지 않도록 입출력을 고정했다.
입력 좌표는 모두 같은 좌표계(픽셀)로 가정한다. 기준값(TUNING)은 환경 변수 AOD_*로 바꿀 수 있다.
"""
import os
from datetime import datetime, timedelta
from types import SimpleNamespace


def _f(name, default):
    return float(os.environ.get(name, default))


# 기준값. 근거가 있는 값이 아니라 시험으로 정할 설정값이다.
TUNING = SimpleNamespace(
    # 가림(occlusion) 대응: 탐지가 이 시간(초) 끊겨도 체류 타이머를 유지한다.
    OCCLUSION_GRACE_SEC=_f("AOD_OCCLUSION_GRACE_SEC", 3),
    # '위치 변화 없음' 판정: 박스 중심이 (박스 긴 변 x 이 값) 이상 움직이면 타이머를 다시 시작한다.
    MOVE_RATIO=_f("AOD_MOVE_RATIO", 0.5),
    # 위험 단계: 체류 시간이 유예 시간의 이 배수 이상이면 DANGER
    DANGER_MULTIPLIER=_f("AOD_DANGER_MULTIPLIER", 2),
    # 조합 규칙: 두 박스의 확장 영역이 겹치면 '함께 있음'으로 본다 (박스 긴 변 x 이 값)
    COMBO_MARGIN_RATIO=_f("AOD_COMBO_MARGIN_RATIO", 0.3),
    # 알림 확인이 없으면 이 시간(분) 뒤 다음 담당자에게 넘긴다.
    ESCALATION_MINUTES=_f("AOD_ESCALATION_MINUTES", 5),
    # 조치 확인 후에도 물체가 남아 있으면 이 시간(초) 뒤 재알림
    REALERT_SEC=_f("AOD_REALERT_SEC", 60),
)


def parse_ts(value):
    """ISO 문자열, 에폭 초(숫자), None을 datetime(naive, 로컬)으로 바꾼다."""
    if value is None:
        return datetime.now()
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value)
    return datetime.fromisoformat(str(value))


def hhmm_to_min(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def in_window(ts, start, end):
    """시작이 종료보다 늦으면(예: 22:00~06:00) 다음 날로 넘어가는 시간대로 본다."""
    now = ts.hour * 60 + ts.minute
    s, e = hhmm_to_min(start), hhmm_to_min(end)
    if s == e:
        return True
    return s <= now < e if s < e else (now >= s or now < e)


def active_grace(schedules, ts):
    """ts에 적용되는 설정이 있으면 유예 시간(초), 없으면 None(감시 안 함)."""
    best = None
    for sc in schedules:
        if sc.get("USE_YN", "Y") == "Y" and in_window(ts, sc["START_TIME"], sc["END_TIME"]):
            g = sc["GRACE_SEC"]
            best = g if best is None else min(best, g)
    return best


def point_in_polygon(pt, poly):
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def foot_point(bbox):
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2, y2)


def center(bbox):
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def long_side(bbox):
    x1, y1, x2, y2 = bbox
    return max(x2 - x1, y2 - y1, 1e-9)


def near(a, b, margin_ratio):
    """b 박스를 margin만큼 키웠을 때 a와 겹치는지."""
    m = margin_ratio * long_side(b)
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b[0] - m, b[1] - m, b[2] + m, b[3] + m
    return ax1 < bx2 and ax2 > bx1 and ay1 < by2 and ay2 > by1


def priority_of(level, zone_type):
    """우선순위 1(높음)~3(낮음). 가중치는 근거 없는 설정값이다."""
    p = 1 if level == "DANGER" else 2
    if zone_type == "비상구":
        p = max(1, p - 1)
    return p


def level_of(dwell_sec, grace, danger_multiplier):
    if dwell_sec >= grace * danger_multiplier:
        return "DANGER"
    if dwell_sec >= grace:
        return "CHECK"
    return None  # 정상: 저장하지 않는다


def reason_text(class_name, zone_name, dwell_sec, grace, level):
    return (f"{zone_name}에서 {class_name}이(가) 위치 변화 없이 {int(dwell_sec)}초 머묾 "
            f"(유예 {int(grace)}초, 판정 {level})")


class SessionState:
    """세션별 추적 상태. 서버를 재시작하면 사라진다."""

    def __init__(self, camera_id):
        self.camera_id = camera_id
        # (track_id, zone_id) -> dict(first, last, anchor, class_id, bbox, conf, event_id)
        self.dwell = {}


def adopt_orphan(dwell, seen, key, d, ts, cfg):
    """추적기가 ID를 새로 매겨도 같은 물체의 체류 타이머를 이어받는다.

    같은 구역에서 이번 프레임에 안 보인 항목 중 같은 클래스이고, 가림 유예 안에 사라졌으며,
    기준 위치가 박스 긴 변 x MOVE_RATIO 이내인 것 가운데 가장 가까운 것을 새 키로 옮긴다.
    """
    cen = center(d["bbox"])
    limit = cfg.MOVE_RATIO * long_side(d["bbox"])
    best_key, best_dist = None, None
    for k, v in dwell.items():
        if k[1] != key[1] or k in seen or v.get("class_id") != d["class_id"]:
            continue
        if (ts - v["last"]).total_seconds() > cfg.OCCLUSION_GRACE_SEC:
            continue
        dist = ((cen[0] - v["anchor"][0]) ** 2 + (cen[1] - v["anchor"][1]) ** 2) ** 0.5
        if dist <= limit and (best_dist is None or dist < best_dist):
            best_key, best_dist = k, dist
    return dwell.pop(best_key) if best_key is not None else None


def evaluate(state, detections, ts, zones, classes, rules, cfg):
    """한 프레임을 평가한다.

    zones:   [{ZONE_ID, ZONE_NAME, ZONE_TYPE, polygon(list), schedules(list)}]
    classes: {class_id: {CLASS_NAME, IN_USE_YN}}
    rules:   [(class_id_a, class_id_b)]  (사용 중인 규칙만)
    detections: [{class_id, track_id, bbox[x1,y1,x2,y2], conf}]
    반환: dict(
        new_events=[...],      # 새로 방치 판정된 것
        level_ups=[...],       # CHECK -> DANGER
        gone=[...],            # 사라져서 종료할 이벤트 id
        still_present=[...],   # 아직 남아 있는 이벤트 id (재알림 판단용)
    )
    """
    out = {"new_events": [], "level_ups": [], "gone": [], "still_present": []}
    rule_set = {frozenset(r) for r in rules}

    # 1) 사용 중 클래스 / 조합 규칙으로 제외
    candidates = []
    for d in detections:
        c = classes.get(d["class_id"])
        if c is None or c["IN_USE_YN"] == "Y":
            continue
        skip = False
        for o in detections:
            if o is d:
                continue
            if frozenset((d["class_id"], o["class_id"])) in rule_set and (
                    near(d["bbox"], o["bbox"], cfg.COMBO_MARGIN_RATIO)):
                skip = True
                break
        if not skip:
            candidates.append(d)

    # 2) 구역·시간대 적용, 체류 시간 갱신
    seen = set()
    for d in candidates:
        fp = foot_point(d["bbox"])
        for z in zones:
            grace = active_grace(z["schedules"], ts)
            if grace is None or not point_in_polygon(fp, z["polygon"]):
                continue
            key = (d.get("track_id"), z["ZONE_ID"])
            if key[0] is None:
                continue
            seen.add(key)
            st = state.dwell.get(key)
            if st is None:  # 새 트랙 ID: 방금 사라진 같은 물체가 있으면 타이머를 이어받는다
                st = adopt_orphan(state.dwell, seen, key, d, ts, cfg)
                if st is not None:
                    state.dwell[key] = st
            cen = center(d["bbox"])
            if st is not None:
                moved = ((cen[0] - st["anchor"][0]) ** 2 + (cen[1] - st["anchor"][1]) ** 2) ** 0.5
                if moved > cfg.MOVE_RATIO * long_side(d["bbox"]):
                    # 움직였다: 타이머 재시작. 열린 이벤트가 있으면 사라진 것으로 본다.
                    if st.get("event_id"):
                        out["gone"].append(st["event_id"])
                    st = None
            if st is None:
                st = {"first": ts, "anchor": cen, "event_id": None}
                state.dwell[key] = st
            st.update(last=ts, class_id=d["class_id"], bbox=d["bbox"], conf=d.get("conf"),
                      zone=z, grace=grace)
            dwell = (ts - st["first"]).total_seconds()
            lv = level_of(dwell, grace, cfg.DANGER_MULTIPLIER)
            if lv is None:
                continue
            cname = classes[d["class_id"]]["CLASS_NAME"]
            info = dict(key=key, zone_id=z["ZONE_ID"], zone_type=z.get("ZONE_TYPE"),
                        class_id=d["class_id"], track_id=d["track_id"], first_seen=st["first"],
                        dwell_sec=int(dwell), level=lv, bbox=d["bbox"], conf=d.get("conf"),
                        reason=reason_text(cname, z["ZONE_NAME"], dwell, grace, lv))
            if st["event_id"] is None:
                out["new_events"].append(info)
            else:
                out["still_present"].append(st["event_id"])
                if st.get("level") == "CHECK" and lv == "DANGER":
                    info["event_id"] = st["event_id"]
                    out["level_ups"].append(info)
            st["level"] = lv

    # 3) 가림 유예: 오래 안 보이면 항목 삭제, 열린 이벤트는 종료 대상
    for key in list(state.dwell):
        if key in seen:
            continue
        st = state.dwell[key]
        if (ts - st["last"]).total_seconds() > cfg.OCCLUSION_GRACE_SEC:
            if st.get("event_id"):
                out["gone"].append(st["event_id"])
            del state.dwell[key]
    return out
