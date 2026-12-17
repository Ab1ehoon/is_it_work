# 방치 물체 감지 서버 (CCTV)

의료시설 CCTV 영상에서 복도·비상구 앞 등에 **일정 시간 방치된 물체**(휠체어, 수액걸이, 병상, 의자, 가방)를 찾아 보호자·요양보호사에게 알리고,
조치 여부를 기록하는 Flask API 서버. 경로와 요청·응답 형식은 `API_SPEC.md`에 있다.

## 실행 (저장소 루트에서 가상환경을 켠 상태)

```bash
cd server
python app.py
```

- 브라우저에서 http://localhost:5000 → 개발용 확인 화면(이벤트·알림 목록), http://localhost:5000/api/health → 상태
- http://localhost:5000/test → **웹캠·영상 파일 시험 화면**(개발용). 프레임을 `/api/frame`에 보내 방치 판정을 확인한다.
  시험용 구역(화면 전체)·야간 시간대(22:00~06:00)를 자동으로 만들고, 서버 시각 대신 '가상 시작 시각'부터 흐르는 시각을 보낸다.
  웹캠은 `localhost`에서만 허용된다. 서비스 입력은 CCTV이며, 웹캠은 개발 중 확인용이다.
- 다른 PC에서 접속하려면 `AOD_HOST=0.0.0.0 python app.py` (인증이 없으니 공용 네트워크에서는 쓰지 말 것)
- 처음 이미지를 보낼 때 YOLO 모델을 불러오느라 몇 초 걸린다. 저장소 루트의 `yolo26s.pt`가 있으면 자동으로 쓴다.

## 파일과 담당

| 파일 | 내용 | 담당 |
| --- | --- | --- |
| `app.py` | API 경로, 세션·알림·조치 흐름 | 김상훈 |
| `logic.py` | 방치 판정(순수 함수)과 기준값(`TUNING`) | 손선아 |
| `detector.py` | YOLO 탐지·추적 | 손선아 |
| `store.py` | 저장소(지금은 SQLite → Oracle로 교체) | 김헌 |
| `schema.sql` | Oracle 테이블 생성 스크립트(초안) | 김헌 |
| `templates/index.html` | 개발용 확인 화면(읽기 전용) | 김나라가 실제 화면으로 교체 |
| `templates/test.html` | 웹캠·영상 파일 시험 화면(`/test`, 개발용) | |
| `test_api.py` | 자동 테스트 | |

## 시험

```bash
pip install pytest        # 처음 한 번
python -m pytest test_api.py -q
```

## 환경 변수

| 변수 | 기본값 | 뜻 |
| --- | --- | --- |
| `AOD_DB_PATH` | `server/aod.db` | SQLite 파일 (git 제외) |
| `AOD_MODEL_PATH` | 저장소 루트의 `yolo26s.pt` | YOLO 가중치. 학습 후 `best.pt`로 바꾼다 |
| `AOD_HOST`, `AOD_PORT` | `127.0.0.1`, `5000` | 서버 주소 |
| `AOD_OCCLUSION_GRACE_SEC` 등 | `logic.py`의 `TUNING` 참고 | 판정 기준값 |

## 알아둘 한계

- **휠체어·수액걸이는 `yolo26s.pt`(COCO 모델)로 탐지할 수 없다.** `app.py`의 `LABEL_MAP`이 chair→의자, backpack·handbag→가방, bed→병상만 대응시킨다.
  6개 클래스를 모두 쓰려면 직접 학습한 가중치가 필요하고, 그 클래스 이름은 `TB_OBJ_CLASS.CLASS_NAME`과 같아야 한다. (손선아)
- 추적기 상태가 서버에 하나뿐이라 카메라·세션이 여러 개면 `track_id`가 섞인다. 영상 1개로 시연하는 동안은 문제없다.
- 새로 나타난 물체는 추적기가 한 번 더 이어서 본 뒤에 결과로 나온다(한 프레임 늦음).
- 구역 좌표와 프레임 크기는 같은 해상도여야 한다(`API_SPEC.md` 참고).
- 저장소는 SQLite다. `schema.sql`(Oracle)은 실행해 보지 못했다. `TB_WATCH_ROOM`(병실 이탈 감지, 추가 기능)은 `schema.sql`에만 있고 코드에는 없다.
- 로그인, 대시보드 통계, 녹화 클립 생성은 아직 없다(클립은 경로 등록 API만 있음).
- 이전의 웹캠 점검 모드(병실·점검 세션)는 제거했다. 필요하면 git 이력(`aod-api` 브랜치 이전 커밋)에서 볼 수 있다.
