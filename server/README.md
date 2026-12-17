# SafeWard 서버 (Flask API)

경로와 응답 형식은 **SafeWard API 명세서**를 따른다. 저장소는 아직 메모리 버전이라 서버를 끄면 기록이 사라진다(Oracle 연결은 12/17 김헌).

## 실행 (저장소 루트에서, 가상환경 켠 상태)

```bash
cd server
python app.py
```

- 브라우저에서 http://localhost:5000 → **웹캠 테스트 화면** (1차 목표 시연용)
- http://localhost:5000/api/health → `{"ok": true}`
- 처음 실행 때 YOLO26s 모델을 불러오느라 10~30초 걸린다. 저장소 루트의 `yolo26s.pt`를 쓴다.

## 웹캠 테스트 방법 (1차 목표: 탐지 → 알림)

1. 병실을 고르고 **점검 시작** → 웹캠 권한 허용
2. 처음 **3초는 기준 화면**을 기억한다. 이때 화면에 있던 물건은 알리지 않는다.
3. 그다음 가위·병·컵 등을 화면에 넣고 **3초 이상** 두면 알림음과 함께 "새로 생긴 위험"이 뜬다.
4. **점검 종료** → 결과 표에서 조치 완료 / 확인·해제
5. 같은 병실을 다시 점검하면 직전 점검이 비교 기준이 된다. 확인·해제한 물건은 다시 알리지 않는다.

## YOLO 없이 API만 시험

```bash
python test_api.py                 # 자동 테스트: "모든 테스트 통과"가 나오면 정상
SAFEWARD_FAKE=1 python app.py      # Git Bash. PowerShell은 $env:SAFEWARD_FAKE="1"; python app.py
```

## 설정 (환경 변수)

| 변수 | 기본값 | 뜻 |
| --- | --- | --- |
| `SAFEWARD_MODEL` | `yolo26s.pt` | 모델 파일. 학습 후 `best.pt`로 바꾼다 |
| `SAFEWARD_WATCH` | (전체) | 감시할 클래스, 쉼표로 구분. 예: `scissors,knife,bottle` |
| `SAFEWARD_FAKE` | | `1`이면 가짜 탐지기 |

판정 기준값(연속 3프레임, 신뢰도 0.5, 기준 화면 3프레임)은 `logic.py` 맨 위에 있다.

## 파일

| 파일 | 내용 | 담당 |
| --- | --- | --- |
| `app.py` | API 경로 | 김상훈 |
| `logic.py` | 변화 감지·판정 (Flask와 무관, 웹캠 스크립트에서도 사용 가능) | 손선아 |
| `detector.py` | YOLO 탐지 | 손선아 |
| `store.py` | 저장소 (메모리 → Oracle로 교체) | 김헌 |
| `schema.sql` | Oracle 테이블 | 김헌 |
| `templates/index.html` | 웹캠 테스트 화면 | 김나라가 실제 화면으로 교체 |
| `test_api.py` | 자동 테스트 | |

## 구현된 경로

| 경로 | 상태 |
| --- | --- |
| GET /api/health, GET·POST /api/rooms | 완료 |
| POST /api/session/start, /api/frame, /api/session/end | 완료 |
| POST /api/action, GET /api/history/{room_no} | 완료 |
| POST /api/login·logout, GET /api/dashboard, /api/clips | 아직 (12/23) |
| 선명 프레임 재판정(`rechecked`), 녹화·사람 가림 | 아직 (12/21~23) |


---

## 방치 물체 감지(CCTV) API — 12/17 합침

기존 웹캠 점검 모드는 그대로 두고, 방치 물체 감지 API를 같은 서버(`app.py`)에 붙였다. 새 코드는 `aod_api/`에 있고
기존 파일(`logic.py`, `detector.py`, `store.py`, `schema.sql`)은 수정하지 않았다. `app.py`만 약 12줄 추가했다.

| 구분 | 경로 | 기준 |
| --- | --- | --- |
| 기존 (웹캠 점검 모드) | `/api/rooms`, `/api/session/start`·`end`, `/api/action`, `/api/history/{room_no}` | 병실 번호 + 점검 1회 |
| 신규 (방치 물체 감지) | `/api/cameras`, `/api/zones`, `/api/session`, `/api/events`, `/api/alerts` 등 (`API_SPEC.md`) | 카메라 + 구역 + 시간대 |

- **`/api/frame`은 두 모드가 같이 쓴다.** JSON(`session_id`, `detections`) 또는 multipart의 `image` 필드면 방치 물체 감지,
  multipart의 `frame` 필드면 기존 웹캠 점검 모드로 간다.
- **health는 둘 다 있다.** `/api/health`(기존, `{"ok": true}`), `/api/aod/health`(방치 물체 감지, 모델 연결 여부 포함).
- 방치 물체 감지의 저장소는 지금 **SQLite**(`server/aod.db`, git 제외)다. 테이블·컬럼 이름은 테이블 명세서와 같다.
  Oracle로 옮길 때는 `aod_api/repo.py`의 `Repo`와 같은 메서드를 가진 클래스를 만들어 `repo_factory`로 넘기면 된다. (김헌)
- 판정 로직은 `aod_api/judge.py`(Flask·DB 없는 순수 함수). 기준값은 `aod_api/config.py`와 환경 변수(`AOD_*`).
- 이미지 입력은 가중치가 있어야 한다. 저장소 루트의 `yolo26s.pt`가 있으면 자동으로 쓰지만 이 모델은 COCO 모델이라
  **휠체어·수액걸이를 알지 못한다.** `config.py`의 `LABEL_MAP`으로 chair→의자, backpack·handbag→가방, bed→병상만 대응한다.
  6개 클래스를 모두 쓰려면 직접 학습한 가중치가 필요하고, 그 가중치의 클래스 이름은 `TB_OBJ_CLASS.CLASS_NAME`과 같아야 한다. (손선아)

### 시험

```bash
cd server
SAFEWARD_FAKE=1 python test_api.py     # 기존 웹캠 점검 모드 (모든 테스트 통과)
python -m pytest tests -q              # 방치 물체 감지 + 합친 서버 (pip install pytest)
```

### 아직 안 된 것 / 한계

- `aod_api/detector.py`의 YOLO 추적(`model.track`)은 실제 모델로 실행해 보지 못했다.
- Oracle 연결, Oracle용 `CREATE TABLE`(테이블 명세서 기준)은 없다.
- 두 모드가 공존하는 상태다. 웹캠 점검 모드(병실·점검 세션)는 제출 기획서와 맞지 않으므로, 팀 합의 후 정리해야 한다.
