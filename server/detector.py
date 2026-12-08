"""YOLO 탐지 래퍼.

- 위험 탐지: 팀이 학습한 커스텀 모델(best.pt)
- 사람 가림: COCO 사전학습 모델(yolo11n.pt)의 person 클래스
ultralytics가 설치되지 않은 환경에서는 StubDetector로 동작해 서버 흐름만 시험할 수 있다.
"""
import os

# 커스텀 모델 클래스 이름 (Roboflow에서 내보낸 data.yaml의 names와 맞출 것)
HAZARD_CLASSES = {"floor_obstacle", "sanitizer", "chemical", "sharp", "rail_down"}
BED_CLASS = "bed"


class Detection:
    def __init__(self, cls, conf, box, track_id=None):
        self.cls, self.conf, self.box, self.track_id = cls, conf, box, track_id  # box = (x1, y1, x2, y2)

    def to_dict(self):
        return {"cls": self.cls, "conf": round(self.conf, 3), "box": [round(v) for v in self.box], "id": self.track_id}


class YoloDetector:
    def __init__(self, hazard_weights="best.pt", person_weights="yolo11n.pt", conf=0.25):
        from ultralytics import YOLO
        self.hazard = YOLO(hazard_weights)
        self.person = YOLO(person_weights)
        self.conf = conf

    def detect(self, frame, track=True):
        if track:
            r = self.hazard.track(frame, persist=True, conf=self.conf, verbose=False)[0]
        else:
            r = self.hazard(frame, conf=self.conf, verbose=False)[0]
        out = []
        for b in r.boxes:
            tid = int(b.id) if getattr(b, "id", None) is not None else None
            out.append(Detection(r.names[int(b.cls)], float(b.conf), tuple(b.xyxy[0].tolist()), tid))
        return out

    def people(self, frame):
        r = self.person(frame, classes=[0], conf=0.25, verbose=False)[0]  # COCO 0 = person
        return [tuple(b.xyxy[0].tolist()) for b in r.boxes]


class StubDetector:
    """모델 없이 서버 흐름을 시험하기 위한 가짜 탐지기. 이미지 밝기로 결과를 흉내 낸다."""

    def detect(self, frame, track=True):
        h, w = frame.shape[:2]
        dets = [Detection("bed", 0.9, (w * 0.3, h * 0.3, w * 0.7, h * 0.8), 1)]
        if frame.mean() > 127:  # 밝은 프레임이면 침대 옆에 위험물이 있다고 가정
            dets.append(Detection("sharp", 0.8, (w * 0.72, h * 0.5, w * 0.8, h * 0.6), 2))
        return dets

    def people(self, frame):
        return []


def make_detector():
    if os.environ.get("USE_STUB") == "1":
        return StubDetector()
    try:
        return YoloDetector(os.environ.get("HAZARD_WEIGHTS", "best.pt"), os.environ.get("PERSON_WEIGHTS", "yolo11n.pt"))
    except Exception as e:  # ultralytics 미설치 또는 가중치 파일 없음
        print("[detector] YOLO를 불러오지 못해 StubDetector로 실행합니다:", e)
        return StubDetector()
