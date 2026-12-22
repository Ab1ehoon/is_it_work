"""YOLO 탐지·추적 래퍼. 담당: 손선아

가중치(AOD_MODEL_PATH)가 있을 때만 이미지 입력을 지원한다. 가중치의 클래스 이름은 TB_OBJ_CLASS.CLASS_NAME과
같아야 하고, COCO 모델(yolo26s.pt)로 시험할 때는 app.py의 LABEL_MAP으로 대응시킨다.

주의: 추적기 상태가 서버에 하나뿐이라 카메라·세션이 여러 개면 track_id가 섞인다(영상 1개 시연은 문제없음).
"""


MIN_CONF = 0.25  # 판정에 넘기는 최소 신뢰도 (추적 연결용 conf=0.1과 별개)


class Detector:
    def __init__(self, model_path, class_name_to_id, label_map=None):
        from ultralytics import YOLO  # 지연 import
        self.model = YOLO(model_path)
        self.name_to_id = class_name_to_id
        self.label_map = label_map or {}   # 모델 라벨 → TB_OBJ_CLASS.CLASS_NAME (COCO 모델로 시험할 때)

    def track(self, image_bgr):
        res = self.model.track(
            image_bgr,
            persist=True,
            conf=0.1,
            tracker="bytetrack.yaml",
            verbose=False
        )[0]
        out = []
        if res.boxes is None:
            return out
        for b in res.boxes:
            name = res.names[int(b.cls)]
            cid = self.name_to_id.get(self.label_map.get(name, name))
            if cid is None:
                continue
            if float(b.conf) < MIN_CONF:
                continue
            tid = int(b.id) if b.id is not None else None
            out.append({"class_id": cid, "track_id": tid, "bbox": [float(v) for v in b.xyxy[0]],
                        "conf": float(b.conf)})
        return out
