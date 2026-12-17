"""YOLO 탐지 래퍼. ultralytics와 가중치(AOD_MODEL_PATH)가 있을 때만 이미지 입력을 지원한다.

이 파일은 이 환경에서 실행해 검증하지 못했다(ultralytics 미설치). 손선아가 학습한 가중치로
실제 동작을 확인해야 한다. 가중치의 클래스 이름은 TB_OBJ_CLASS.CLASS_NAME과 같아야 한다.
"""


class Detector:
    def __init__(self, model_path, class_name_to_id, label_map=None):
        from ultralytics import YOLO  # 지연 import
        self.model = YOLO(model_path)
        self.name_to_id = class_name_to_id
        self.label_map = label_map or {}   # 모델 라벨 → TB_OBJ_CLASS.CLASS_NAME (COCO 모델로 시험할 때)

    def track(self, image_bgr):
        res = self.model.track(image_bgr, persist=True, verbose=False)[0]
        out = []
        if res.boxes is None:
            return out
        for b in res.boxes:
            name = res.names[int(b.cls)]
            cid = self.name_to_id.get(self.label_map.get(name, name))
            if cid is None:
                continue
            tid = int(b.id) if b.id is not None else None
            out.append({"class_id": cid, "track_id": tid, "bbox": [float(v) for v in b.xyxy[0]],
                        "conf": float(b.conf)})
        return out
