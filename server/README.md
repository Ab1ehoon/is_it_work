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
