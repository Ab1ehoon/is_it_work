# 라운딩 병실 낙상 위험 감지 서버 (초안)

## 파일
- app.py       : Flask 서버, API 주소 (웹·앱 공용)
- logic.py     : 침대 주변 판정, 연속 탐지 확인, 예외 목록, 링 버퍼 녹화, 선명 프레임 재판정
- detector.py  : YOLO 래퍼 (best.pt = 팀 커스텀 모델, yolo11n.pt = 사람 가림용)
- store.py     : 저장소 (지금은 메모리, 나중에 Oracle로 교체)
- schema.sql   : Oracle 테이블 초안
- templates/index.html : 모바일 웹 화면 (카메라, 화면 가림, 1초 1장 전송, 진동·알림음, 요약·조치)

## 실행
pip install flask opencv-python numpy ultralytics
python app.py                      # best.pt가 없으면 가짜 탐지기로 실행됨
USE_STUB=1 python app.py           # 가짜 탐지기로 흐름만 시험

## API
POST /api/session/start  {"room": "301"}               -> {"session": "..."}
POST /api/frame          form: session, frame(jpg)      -> {"alert": true/false, "new": [...], "bed_visible": ...}
POST /api/session/end    {"session": "..."}             -> 점검 요약 (items, recheck, clips)
POST /api/action         {"session","room","cls","action": "done"|"dismiss"}
GET  /api/history/<room>

## 팀에서 정할 값 (logic.py 상단)
CONFIRM_HITS, MISS_TOLERANCE, BED_MARGIN, LOW_CONF, BUFFER_SEC, AFTER_SEC
클래스 이름(HAZARD_CLASSES, BED_CLASS)은 Roboflow data.yaml의 names와 맞출 것

## 주의
- 폰 카메라는 HTTPS에서만 열림. PC 웹캠(localhost)으로 먼저 시험
- 진동은 안드로이드 크롬만 지원
- 녹화는 탐지 프레임(초당 1장)으로 만들어 실제로는 사진 넘김 수준. 영상답게 하려면 전송 FPS를 올려야 함
