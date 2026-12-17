"""판정 로직: 탐지 결과 → 변화 감지 → 알림 여부.

Flask와 무관한 순수 파이썬이라, 서버(/api/frame)와 웹캠 스크립트가 같은 코드를 쓴다.
사진끼리 비교하지 않고 '탐지된 클래스 목록'을 이전 점검과 비교한다.
"""
from dataclasses import dataclass

CONF_RISK = 0.5        # 이 이상이면 '위험(risk)', 미만이면 '확인 필요(check)'
HOLD_FRAMES = 3        # 연속 N프레임(초당 1장이면 약 N초) 보여야 인정
CALIB_FRAMES = 3       # 비교 기준(이전 점검)이 없으면 첫 N프레임을 기준 화면으로 사용
REF_CLASSES = {"bed"}  # 판정 기준점: 알림 대상이 아님
IGNORE = {"person"}    # 사람은 알림 대상이 아님 (녹화·가림용)


@dataclass
class Detection:
    cls: str
    conf: float
    box: tuple  # (x1, y1, x2, y2)

    @property
    def center(self):
        x1, y1, x2, y2 = self.box
        return ((x1 + x2) / 2, (y1 + y2) / 2)


def nearest_bed(det, beds):
    """다인실: 위험물마다 가장 가까운 침대 번호(왼쪽부터 1, 2, …). 침대가 없으면 None."""
    if not beds:
        return None
    ordered = sorted(beds, key=lambda b: b.center[0])
    cx, cy = det.center
    dist = [(b.center[0] - cx) ** 2 + (b.center[1] - cy) ** 2 for b in ordered]
    return dist.index(min(dist)) + 1


class RoundJudge:
    """점검 1회(병실 하나)의 판정 상태."""

    def __init__(self, baseline=None, exceptions=(), watch=None):
        self.baseline = set(baseline) if baseline is not None else None   # 이전 점검에서 있던 클래스
        self.calibrating = baseline is None
        self.calib_seen, self.calib_count = set(), 0
        self.exceptions = set(exceptions)                                 # 확인·해제된 클래스
        self.watch = set(watch) if watch else None                        # None이면 전부 감시
        self.streak = {}       # cls -> 연속 탐지 프레임 수
        self.confirmed = {}    # cls -> 인정된 항목
        self.alerted = set()   # 이미 알린 클래스 (같은 위험은 한 번만)
        self.frames = 0

    def _watched(self, dets):
        return [d for d in dets if d.cls not in REF_CLASSES | IGNORE
                and (self.watch is None or d.cls in self.watch)]

    def step(self, dets):
        self.frames += 1
        beds = [d for d in dets if d.cls in REF_CLASSES]
        watched = self._watched(dets)
        out = {"bed_visible": bool(beds), "calibrating": False, "alert": False, "recording": False, "new": []}

        if self.calibrating:
            self.calib_seen |= {d.cls for d in watched}
            self.calib_count += 1
            if self.calib_count >= CALIB_FRAMES:
                self.baseline, self.calibrating = set(self.calib_seen), False
            out["calibrating"] = True
            return out

        present = {}
        for d in watched:                       # 클래스마다 가장 확실한 탐지 하나
            if d.cls not in present or d.conf > present[d.cls].conf:
                present[d.cls] = d
        for cls in self.streak:
            if cls not in present:
                self.streak[cls] = 0            # 끊기면 처음부터 다시 셈

        for cls, d in present.items():
            self.streak[cls] = self.streak.get(cls, 0) + 1
            if cls in self.exceptions or self.streak[cls] < HOLD_FRAMES:
                continue
            item = {"cls": cls, "bed_no": nearest_bed(d, beds),
                    "level": "risk" if d.conf >= CONF_RISK else "check",
                    "conf": round(d.conf, 2),
                    "change": "persist" if cls in self.baseline else "new"}
            prev = self.confirmed.get(cls)
            if prev is None or item["conf"] > prev["conf"]:
                self.confirmed[cls] = item
            if item["change"] == "new" and cls not in self.alerted:
                self.alerted.add(cls)
                out["new"].append(item)

        out["alert"] = any(i["level"] == "risk" for i in out["new"])
        out["recording"] = out["alert"]          # 녹화·사람 가림은 추가 기능 (김헌 담당)
        return out

    def summary(self):
        items = list(self.confirmed.values())
        new = [i for i in items if i["change"] == "new"]
        return {"items": items,
                "counts": {"risk": sum(i["level"] == "risk" for i in new),
                           "check": sum(i["level"] == "check" for i in new),
                           "normal": sum(i["change"] == "persist" for i in items)},
                "classes": sorted({i["cls"] for i in items}),   # 다음 점검의 비교 기준
                "rechecked": False}                              # 선명 프레임 재판정: 12/23 손선아
