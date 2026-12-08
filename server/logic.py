"""점검 세션 로직: 침대 주변 판정, 연속 탐지 확인, 예외 목록, 링 버퍼 녹화."""
import os
import time
from collections import deque

import cv2

from detector import BED_CLASS, HAZARD_CLASSES

CONFIRM_HITS = 3        # 같은 위험이 연속 3번 탐지되면 인정 (1초 1장 기준 약 3초) → 팀에서 실험으로 조정
MISS_TOLERANCE = 1      # 한 번 정도 놓쳐도 연속으로 봄 (탐지 깜빡임 대비)
BED_MARGIN = 0.35       # 침대 박스를 가로·세로로 35% 넓힌 범위를 "침대 주변"으로 봄
LOW_CONF = 0.5          # 이 미만이면 "확인 필요"
BUFFER_SEC, AFTER_SEC = 5, 5
CLIP_DIR = os.environ.get("CLIP_DIR", "clips")


def near_bed(box, bed):
    bx1, by1, bx2, by2 = bed
    mx, my = (bx2 - bx1) * BED_MARGIN, (by2 - by1) * BED_MARGIN
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return bx1 - mx <= cx <= bx2 + mx and by1 - my <= cy <= by2 + my


def judge(dets, high_risk_room=False):
    """탐지 결과 → 위험 항목 목록. 침대가 안 보이면 판정 보류(None)."""
    beds = [d for d in dets if d.cls == BED_CLASS]
    if not beds:
        return None
    bed = max(beds, key=lambda d: d.conf).box
    items = []
    for d in dets:
        if d.cls not in HAZARD_CLASSES:
            continue
        if d.cls == "floor_obstacle" or near_bed(d.box, bed):
            level = "위험" if d.conf >= LOW_CONF else "확인 필요"
            if d.cls == "rail_down" and not high_risk_room:
                level = "확인 필요"   # 레일 내림은 고위험 병실에서만 '위험'
            items.append({"cls": d.cls, "level": level, "conf": round(d.conf, 3)})
    return items


def blur_people(frame, boxes, pad=0.15):
    out = frame.copy()
    h, w = out.shape[:2]
    for x1, y1, x2, y2 in boxes:
        px, py = (x2 - x1) * pad, (y2 - y1) * pad
        x1, y1 = max(0, int(x1 - px)), max(0, int(y1 - py))
        x2, y2 = min(w, int(x2 + px)), min(h, int(y2 + py))
        if x2 > x1 and y2 > y1:
            out[y1:y2, x1:x2] = cv2.GaussianBlur(out[y1:y2, x1:x2], (51, 51), 0)
    return out


class Session:
    def __init__(self, sid, room, exceptions, high_risk=False, fps=1):
        self.sid, self.room, self.high_risk, self.fps = sid, room, high_risk, fps
        self.exceptions = set(exceptions)          # 이전에 '확인·해제'된 항목은 알리지 않음
        self.hits, self.miss = {}, {}               # 항목별 연속 탐지 수 / 놓친 수
        self.confirmed = {}                          # 이번 점검에서 인정된 위험 {cls: item}
        self.buffer = deque(maxlen=BUFFER_SEC * fps) # 링 버퍼: 최근 N초 프레임 (메모리에만)
        self.clip, self.after_left = None, 0
        self.clips = []
        self.started = time.time()
        self.best = (-1.0, None)                     # 가장 선명한 프레임 (재판정용)

    def _sharpness(self, frame):
        return cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()

    def step(self, frame, detector):
        s = self._sharpness(frame)
        if s > self.best[0]:
            self.best = (s, frame)

        dets = detector.detect(frame)
        items = judge(dets, self.high_risk)
        new_alerts = []
        seen = {i["cls"]: i for i in (items or []) if i["cls"] not in self.exceptions}
        for cls in set(self.hits) | set(seen):
            if cls in seen:
                self.hits[cls] = self.hits.get(cls, 0) + 1
                self.miss[cls] = 0
                if self.hits[cls] == CONFIRM_HITS and cls not in self.confirmed:
                    self.confirmed[cls] = seen[cls]
                    new_alerts.append(seen[cls])
            elif items is not None:            # 침대가 보이는데 이번엔 안 보임
                self.miss[cls] = self.miss.get(cls, 0) + 1
                if self.miss[cls] > MISS_TOLERANCE:
                    self.hits[cls] = 0

        self._record(frame, detector, trigger=bool(new_alerts))
        self.buffer.append(frame)
        return {"bed_visible": items is not None, "alert": bool(new_alerts), "new": new_alerts,
                "dets": [d.to_dict() for d in dets]}

    # ---- 링 버퍼 녹화 (추가 기능) ----
    def _record(self, frame, detector, trigger):
        if self.clip is not None:
            self.clip.append(frame)
            self.after_left -= 1
            if self.after_left <= 0:
                self._save_clip(detector)
        elif trigger:
            self.clip = list(self.buffer) + [frame]
            self.after_left = AFTER_SEC * self.fps

    def _save_clip(self, detector):
        frames, self.clip = self.clip, None
        if not frames:
            return
        os.makedirs(CLIP_DIR, exist_ok=True)
        path = os.path.join(CLIP_DIR, f"{self.sid}_{len(self.clips) + 1}.mp4")
        h, w = frames[0].shape[:2]
        vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), max(self.fps, 1), (w, h))
        for f in frames:
            vw.write(blur_people(f, detector.people(f)))   # 사람을 가린 뒤에만 저장
        vw.release()
        self.clips.append(path)

    def finish(self, detector):
        if self.clip is not None:
            self._save_clip(detector)
        self.buffer.clear()                         # 가리기 전 원본은 메모리에서 폐기
        fallback = None
        if not self.confirmed and self.best[1] is not None:
            # 영상에서 아무것도 인정되지 않았으면 가장 선명한 프레임 1장으로 재판정
            fallback = judge(detector.detect(self.best[1], track=False), self.high_risk)
        self.best = (-1.0, None)
        return {"room": self.room, "items": list(self.confirmed.values()),
                "recheck": fallback, "clips": self.clips,
                "duration_sec": round(time.time() - self.started)}
