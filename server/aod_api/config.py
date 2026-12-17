import os


class Config:
    DB_PATH = os.environ.get("AOD_DB_PATH", "aod.db")
    # 가림(occlusion) 대응: 탐지가 이 시간(초) 끊겨도 체류 타이머를 유지한다.
    OCCLUSION_GRACE_SEC = float(os.environ.get("AOD_OCCLUSION_GRACE_SEC", "3"))
    # '위치 변화 없음' 판정: 박스 중심이 (박스 긴 변 x 이 값) 이상 움직이면 타이머를 다시 시작한다.
    MOVE_RATIO = float(os.environ.get("AOD_MOVE_RATIO", "0.5"))
    # 위험 단계: 체류 시간이 유예 시간의 이 배수 이상이면 DANGER (설정값, 근거 없음)
    DANGER_MULTIPLIER = float(os.environ.get("AOD_DANGER_MULTIPLIER", "2"))
    # 조합 규칙: 두 박스의 확장 영역이 겹치면 '함께 있음'으로 본다 (박스 긴 변 x 이 값)
    COMBO_MARGIN_RATIO = float(os.environ.get("AOD_COMBO_MARGIN_RATIO", "0.3"))
    # 알림 확인이 없으면 이 시간(분) 뒤 다음 담당자에게 넘긴다.
    ESCALATION_MINUTES = float(os.environ.get("AOD_ESCALATION_MINUTES", "5"))
    # 조치 확인 후에도 물체가 남아 있으면 이 시간(초) 뒤 재알림
    REALERT_SEC = float(os.environ.get("AOD_REALERT_SEC", "60"))
    # YOLO 가중치 경로. 비어 있으면 이미지 입력(/frame multipart)은 사용할 수 없다.
    MODEL_PATH = os.environ.get("AOD_MODEL_PATH", "")
    # COCO 사전학습 모델(yolo26s.pt)로 시험할 때의 라벨 대응. 휠체어·수액걸이는 COCO에 없어 직접 학습한
    # 가중치가 있어야 한다. 학습한 가중치의 클래스 이름이 TB_OBJ_CLASS와 같으면 이 대응은 필요 없다.
    LABEL_MAP = {"chair": "의자", "backpack": "가방", "handbag": "가방", "bed": "병상(이동침대)"}
