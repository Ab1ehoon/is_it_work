"""객체탐지. 기본은 YOLO26s, 시험용으로 가짜 탐지기(SAFEWARD_FAKE=1)를 쓸 수 있다."""
import os
from pathlib import Path

from logic import Detection


class YoloDetector:
    def __init__(self, name):
        from ultralytics import YOLO
        root = Path(__file__).resolve().parent.parent          # 저장소 루트의 yolo26s.pt를 먼저 찾음
        path = root / name if (root / name).exists() else name  # 없으면 Ultralytics가 내려받음
        self.model = YOLO(str(path))

    def __call__(self, img):
        r = self.model(img, verbose=False)[0]
        names = r.names
        return [Detection(names[int(c)], float(p), tuple(b))
                for b, c, p in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist())]


class FakeDetector:
    """YOLO 없이 API를 시험할 때 쓴다. script에 프레임별 탐지 결과를 넣거나, 기본 시나리오를 쓴다."""

    def __init__(self, script=None):
        self.script = list(script or [])

    def __call__(self, img):
        if self.script:
            return self.script.pop(0)
        return [Detection("scissors", 0.8, (100, 100, 160, 200))]   # 기본: 가위가 계속 보임


def make_detector():
    if os.getenv("SAFEWARD_FAKE") == "1":
        return FakeDetector()
    return YoloDetector(os.getenv("SAFEWARD_MODEL", "yolo26s.pt"))
