# WardClear 프론트엔드 API 연결 명세서

- 프로젝트: WardClear
- 작성 담당: 김나라
- 문서 목적: 프론트엔드 화면과 백엔드 API 연결 관계 및 데이터 구조 정리
- 기준 문서: `server/API_SPEC.md`
- 기준 코드: `server/app.py`, `server/store.py`
- 작성 기준: 현재 구현된 백엔드 코드

---

## 1. 기본 연결 정보

| 항목 | 내용 |
|---|---|
| 서버 주소 | `http://localhost:5000` |
| 서버 기본 실행 주소 | `http://127.0.0.1:5000` |
| API 기본 경로 | `/api` |
| 데이터 형식 | JSON |
| 문자 인코딩 | UTF-8 |
| 인증 | 없음 |
| 서버 실행 | `python app.py` |

프론트엔드에서 API를 호출할 때는 기본 서버 주소 뒤에 `/api`를 붙인다.

예시:

`http://localhost:5000/api/events`

※ 프론트엔드와 백엔드가 서로 다른 컴퓨터에서 실행되는 경우에는 `localhost` 대신 백엔드 컴퓨터의 IP 주소를 사용해야 한다.

---

## 2. 화면별 API 연결

### 2-1. 실시간 현황

| 기능 | 메서드 | API 경로 |
|---|---|---|
| 서버 상태 확인 | GET | `/api/health` |
| 카메라 목록 조회 | GET | `/api/cameras` |
| 구역 목록 조회 | GET | `/api/zones` |
| 구역별 이벤트 통계 | GET | `/api/stats/zones` |
| 전체 이벤트 조회 | GET | `/api/events` |
| 미조치 이벤트 조회 | GET | `/api/events?status=OPEN` |
| 미확인 알림 조회 | GET | `/api/alerts?unread=1` |

화면에서 사용할 주요 데이터:
- 서버 연결 상태
- 카메라 정보
- 구역 이름
- 구역별 이벤트 발생 건수
- 미조치 이벤트 건수
- 이벤트 위험 단계
- 미확인 알림 수

주의사항:
- 현재 구현된 API에는 실시간 영상 스트리밍을 화면에 직접 전달하는 기능이 없다.
- `/api/frame`은 영상 프레임이나 탐지 결과를 서버에 전달하는 API이며, 화면에 영상을 출력하는 API가 아니다.
- 실시간 현황은 이벤트 및 통계 API를 이용해 데이터를 표시한다.

### 2-2. 알림

| 기능 | 메서드 | API 경로 |
|---|---|---|
| 알림 목록 조회 | GET | `/api/alerts` |
| 미확인 알림 조회 | GET | `/api/alerts?unread=1` |
| 담당자별 알림 조회 | GET | `/api/alerts?staff_id={id}` |
| 특정 이벤트의 알림 조회 | GET | `/api/alerts?event_id={id}` |
| 알림과 연결된 이벤트 상세 조회 | GET | `/api/events/{id}` |
| 알림 읽음 처리 | POST | `/api/alerts/{id}/read` |
| 미확인 알림 담당자 전달 | POST | `/api/alerts/escalate` |

주요 데이터:
- `ALERT_ID`: 알림 번호
- `EVENT_ID`: 연결된 이벤트 번호
- `STAFF_ID`: 담당자 번호
- `STAFF_NAME`: 담당자 이름
- `PRIORITY`: 알림 우선순위
- `SENT_AT`: 알림 발송 시각
- `READ_AT`: 읽음 처리 시각
- `ESCALATION_STEP`: 담당자 전달 단계

주의사항:
- `READ_AT`이 비어 있으면 아직 읽지 않은 알림이다.
- `unread=1`을 전달하면 미확인 알림만 조회한다.
- 담당자별 알림 조회에는 담당자 번호가 필요하다.

### 2-3. 구역·시간대 설정

| 기능 | 메서드 | API 경로 |
|---|---|---|
| 카메라 목록 조회 | GET | `/api/cameras` |
| 카메라 등록 | POST | `/api/cameras` |
| 구역 목록 조회 | GET | `/api/zones` |
| 카메라별 구역 조회 | GET | `/api/zones?camera_id={id}` |
| 구역 추가 | POST | `/api/zones` |
| 구역 수정 | PUT | `/api/zones/{id}` |
| 구역 삭제 | DELETE | `/api/zones/{id}` |
| 야간 시간 조회 | GET | `/api/zones/{id}/schedules` |
| 야간 시간 저장 | PUT | `/api/zones/{id}/schedules` |
| 탐지 클래스 조회 | GET | `/api/classes` |
| 조합 규칙 조회 | GET | `/api/combo-rules` |
| 조합 규칙 사용 여부 변경 | PATCH | `/api/combo-rules/{id}` |

구역 추가 요청 예시:

```json
{
  "camera_id": 1,
  "zone_name": "복도 출입구",
  "zone_type": "비상구",
  "polygon": [
    [100, 100],
    [300, 100],
    [300, 250],
    [100, 250]
  ]
}
```

야간 시간 저장 요청 예시:

```json
{
  "schedules": [
    {
      "start_time": "22:00",
      "end_time": "06:00",
      "grace_sec": 10
    }
  ]
}
```

카메라 등록 요청 예시:

```json
{
  "camera_name": "3층 복도 카메라",
  "location": "내과 3병동",
  "source_type": "FILE",
  "source_url": "영상 파일 경로"
}
```

조합 규칙 변경 요청 예시:

```json
{
  "use_yn": "N"
}
```

주의사항:
- 구역 좌표와 탐지 프레임의 해상도는 같아야 한다.
- 야간 시간대는 구역별로 설정한다.
- 감시 시간 설정은 `START_TIME`, `END_TIME`, `GRACE_SEC`를 사용한다.
- 구역 삭제는 실제 데이터 삭제가 아니라 `USE_YN`을 `N`으로 변경하는 방식이다.
- 조합 규칙 사용 여부는 `Y` 또는 `N`으로 변경한다.

### 2-4. 조치 기록

| 기능 | 메서드 | API 경로 |
|---|---|---|
| 이벤트 목록 조회 | GET | `/api/events` |
| 미조치 이벤트 조회 | GET | `/api/events?status=OPEN` |
| 위험 단계별 조회 | GET | `/api/events?level={level}` |
| 구역별 조회 | GET | `/api/events?zone_id={id}` |
| 기간별 조회 | GET | `/api/events?from={date}&to={date}` |
| 이벤트 상세 조회 | GET | `/api/events/{id}` |
| 조치 확인 | POST | `/api/events/{id}/confirm` |
| 영상 클립 경로 등록 | POST | `/api/events/{id}/clip` |
| 오경보 피드백 | POST | `/api/events/{id}/feedback` |

조치 확인 요청 예시:

```json
{
  "staff_id": 1,
  "memo": "물체 이동 및 주변 정리 완료"
}
```

오경보 피드백 요청 예시:

```json
{
  "false_alarm": true
}
```

영상 클립 경로 등록 요청 예시:

```json
{
  "clip_path": "영상 클립 파일 경로"
}
```

주의사항:
- 이미 `CLOSED` 상태인 이벤트는 조치 확인 요청 시 오류가 발생할 수 있다.
- 조치 확인이 완료되면 이벤트 상태가 `CONFIRMED`로 변경된다.
- 조치 확인 시 해당 이벤트와 연결된 알림도 읽음 처리된다.
- `CLIP_PATH`는 영상 파일 경로이며, 브라우저에서 바로 재생할 수 있는 URL인지는 별도 확인이 필요하다.

---

## 3. 공통 데이터 필드

실제 SQLite 저장소에서 조회하는 데이터는 대부분 대문자 컬럼명을 사용한다.

| 구분 | 필드명 | 설명 |
|---|---|---|
| 카메라 | `CAMERA_ID` | 카메라 번호 |
| 카메라 | `CAMERA_NAME` | 카메라 이름 |
| 카메라 | `LOCATION` | 설치 위치 |
| 카메라 | `SOURCE_TYPE` | 영상 입력 유형 |
| 카메라 | `SOURCE_URL` | 영상 입력 경로 |
| 구역 | `ZONE_ID` | 구역 번호 |
| 구역 | `CAMERA_ID` | 연결된 카메라 번호 |
| 구역 | `ZONE_NAME` | 구역 이름 |
| 구역 | `ZONE_TYPE` | 구역 유형 |
| 구역 | `polygon` | 구역 좌표 배열 |
| 구역 | `USE_YN` | 사용 여부 |
| 시간 설정 | `SCHEDULE_ID` | 시간 설정 번호 |
| 시간 설정 | `START_TIME` | 감시 시작 시간 |
| 시간 설정 | `END_TIME` | 감시 종료 시간 |
| 시간 설정 | `GRACE_SEC` | 유예 시간(초) |
| 탐지 클래스 | `CLASS_ID` | 탐지 클래스 번호 |
| 탐지 클래스 | `CLASS_NAME` | 탐지 물체 이름 |
| 탐지 클래스 | `IN_USE_YN` | 사용 중인 물체 여부 |
| 조합 규칙 | `RULE_ID` | 조합 규칙 번호 |
| 조합 규칙 | `DESCRIPTION` | 조합 규칙 설명 |
| 이벤트 | `EVENT_ID` | 이벤트 번호 |
| 이벤트 | `CLASS_NAME` | 탐지 물체 이름 |
| 이벤트 | `LEVEL_CD` | 위험 단계 |
| 이벤트 | `STATUS` | 이벤트 상태 |
| 이벤트 | `FIRST_SEEN_AT` | 최초 감지 시각 |
| 이벤트 | `DWELL_SEC` | 체류 시간(초) |
| 이벤트 | `CONFIDENCE` | AI 탐지 신뢰도 |
| 이벤트 | `BBOX` | 물체 탐지 좌표 |
| 이벤트 | `REASON` | 판정 근거 |
| 이벤트 | `CLIP_PATH` | 영상 클립 경로 |
| 알림 | `ALERT_ID` | 알림 번호 |
| 알림 | `STAFF_ID` | 담당자 번호 |
| 알림 | `STAFF_NAME` | 담당자 이름 |
| 알림 | `PRIORITY` | 우선순위 |
| 알림 | `SENT_AT` | 알림 발송 시각 |
| 알림 | `READ_AT` | 읽음 처리 시각 |
| 조치 | `ACTION_ID` | 조치 번호 |
| 조치 | `ACTION_TYPE` | 조치 유형 |
| 조치 | `ACTION_AT` | 조치 시각 |
| 조치 | `MEMO` | 조치 내용 |
| 담당자 | `STAFF_NAME` | 담당자 이름 |
| 담당자 | `STAFF_ROLE` | 담당자 역할 |
| 통계 | `EVENT_CNT` | 전체 이벤트 수 |
| 통계 | `OPEN_CNT` | 미조치 이벤트 수 |

참고:
- `polygon`은 JSON 문자열이 아니라 Python에서 배열로 변환된 상태로 반환된다.
- `BBOX`도 JSON 문자열이 아니라 좌표 배열로 반환된다.
- 이벤트 상세 데이터에는 `alerts`, `actions`라는 소문자 필드가 추가된다.

---

## 4. API 응답 데이터 구조

프론트엔드에서 API 응답을 사용할 때는 백엔드가 반환하는 목록 이름을 기준으로 접근한다.

| API | 응답 구조 | 프론트엔드 접근 예시 |
|---|---|---|
| GET `/api/health` | 서버 상태 객체 | `data.status` |
| GET `/api/cameras` | `{ cameras: [...] }` | `data.cameras` |
| GET `/api/zones` | `{ zones: [...] }` | `data.zones` |
| GET `/api/classes` | `{ classes: [...] }` | `data.classes` |
| GET `/api/combo-rules` | `{ rules: [...] }` | `data.rules` |
| GET `/api/staff` | `{ staff: [...] }` | `data.staff` |
| GET `/api/events` | `{ events: [...] }` | `data.events` |
| GET `/api/alerts` | `{ alerts: [...] }` | `data.alerts` |
| GET `/api/stats/zones` | `{ zones: [...] }` | `data.zones` |

예시: 이벤트 목록 가져오기

```javascript
const response = await fetch("http://localhost:5000/api/events");
const data = await response.json();

const events = data.events;
```

예시: 이벤트 정보 화면에 표시하기

```javascript
console.log(event.EVENT_ID);
console.log(event.ZONE_NAME);
console.log(event.CLASS_NAME);
console.log(event.LEVEL_CD);
console.log(event.STATUS);
```

### 4-1. 이벤트 상세 응답 구조

GET `/api/events/{id}`는 이벤트 기본 정보에 다음 항목을 추가해서 반환한다.

| 필드 | 설명 |
|---|---|
| `alerts` | 해당 이벤트의 알림 목록 |
| `actions` | 해당 이벤트의 조치 이력 |
| `BBOX` | 탐지된 물체의 위치 좌표 |
| `REASON` | 위험 판정 사유 |
| `CONFIDENCE` | 탐지 신뢰도 |
| `CLIP_PATH` | 영상 클립 경로 |

따라서 이벤트 상세 화면에서는 기본 이벤트 정보와 알림 및 조치 이력을 함께 표시할 수 있다.

### 4-2. 요청 데이터와 응답 데이터의 필드명 차이

일부 API는 요청할 때 사용하는 필드명과 조회할 때 반환하는 필드명이 다르다.

예시: 시간대 설정

요청할 때:

```json
{
  "schedules": [
    {
      "start_time": "22:00",
      "end_time": "06:00",
      "grace_sec": 10
    }
  ]
}
```

조회할 때:

```json
{
  "schedules": [
    {
      "SCHEDULE_ID": 1,
      "ZONE_ID": 1,
      "START_TIME": "22:00",
      "END_TIME": "06:00",
      "GRACE_SEC": 10
    }
  ]
}
```

프론트엔드에서는 요청 데이터와 조회 응답의 필드명을 구분해서 사용한다.

---

## 5. 이벤트 상태 및 위험 단계

| 구분 | 값 | 설명 |
|---|---|---|
| 위험 단계 | `CHECK` | 확인 필요 |
| 위험 단계 | `DANGER` | 위험 |
| 이벤트 상태 | `OPEN` | 미조치 |
| 이벤트 상태 | `CONFIRMED` | 담당자 조치 확인 |
| 이벤트 상태 | `CLOSED` | 종결 |

자동 종결 시 조치 이력에는 `AUTO_CLOSE`가 기록된다.

조치 유형:
- `CONFIRM`: 담당자 조치 확인
- `AUTO_CLOSE`: 자동 종결
- `REALERT`: 재알림

참고:
- 조치 확인 이후에도 물체가 남아 있으면 다시 `OPEN`으로 변경되고 재알림이 발생할 수 있다.
- 위험 단계와 이벤트 상태는 서로 다른 데이터이므로 구분해서 표시한다.

---

## 6. 실제 백엔드 코드 검증 결과

검증 기준: `server/app.py`, `server/store.py`

### 6-1. 실제 구현 확인 API

다음 API는 현재 `app.py`에서 경로와 기능이 구현되어 있음을 확인했다.

| 구분 | API | 구현 내용 |
|---|---|---|
| 서버 | GET `/api/health` | 서버 상태 확인 |
| 카메라 | GET, POST `/api/cameras` | 카메라 조회 및 등록 |
| 구역 | GET, POST `/api/zones` | 구역 조회 및 등록 |
| 구역 | PUT, DELETE `/api/zones/{id}` | 구역 수정 및 사용 중지 |
| 시간 | GET, PUT `/api/zones/{id}/schedules` | 시간대 조회 및 저장 |
| 클래스 | GET `/api/classes` | 탐지 클래스 조회 |
| 규칙 | GET `/api/combo-rules` | 조합 규칙 조회 |
| 규칙 | PATCH `/api/combo-rules/{id}` | 조합 규칙 사용 여부 변경 |
| 담당자 | GET, POST `/api/staff` | 담당자 조회 및 등록 |
| 이벤트 | GET `/api/events` | 이벤트 목록 조회 |
| 이벤트 | GET `/api/events/{id}` | 이벤트 상세 조회 |
| 이벤트 | POST `/api/events/{id}/confirm` | 조치 확인 |
| 이벤트 | POST `/api/events/{id}/clip` | 영상 클립 경로 등록 |
| 이벤트 | POST `/api/events/{id}/feedback` | 오경보 피드백 |
| 알림 | GET `/api/alerts` | 알림 목록 조회 |
| 알림 | POST `/api/alerts/{id}/read` | 알림 읽음 처리 |
| 알림 | POST `/api/alerts/escalate` | 미확인 알림 전달 |
| 통계 | GET `/api/stats/zones` | 구역별 이벤트 통계 |

### 6-2. 서버 상태 확인 응답

GET `/api/health`

응답 예시:

```json
{
  "status": "ok",
  "time": "2026-12-18T10:00:00",
  "detector_ready": true
}
```

- `status`: 서버 상태
- `time`: 서버 현재 시각
- `detector_ready`: YOLO 모델 준비 여부

※ 위 값은 구조를 설명하기 위한 예시다.

### 6-3. 오류 응답 구조

백엔드에서 오류가 발생하면 다음과 같은 JSON 구조로 반환한다.

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "오류 내용"
  }
}
```

주요 HTTP 상태 코드:
- `400`: 잘못된 요청
- `404`: 요청한 데이터 또는 API를 찾을 수 없음
- `409`: 현재 상태에서 요청을 처리할 수 없음
- `501`: 해당 기능을 사용할 수 없음
- `500`: 서버 내부 오류

프론트엔드에서는 응답의 HTTP 상태를 확인하고 오류 메시지를 표시해야 한다.

### 6-4. 영상 및 AI 탐지 관련 확인

- `/api/session`: 영상 분석 세션 시작
- `/api/frame`: 탐지 결과 또는 영상 프레임 전달
- `/api/session/{id}`: 분석 세션 종료
- 현재 확인한 API에는 브라우저용 실시간 영상 스트리밍 기능이 없다.
- 영상 파일을 이용한 AI 탐지는 YOLO 모델 파일이 준비되어 있어야 한다.
- YOLO 모델이 준비되지 않은 상태에서 이미지 기반 탐지를 요청하면 `501` 오류가 발생할 수 있다.
- JSON 형태의 탐지 결과를 전달하는 방식은 YOLO 모델 없이도 테스트할 수 있다.

---

## 7. 프론트엔드 개발 시 주의사항

1. API 응답 필드의 대소문자를 정확하게 맞춘다.
2. 서버 응답을 임의로 만들어 실제 데이터처럼 표시하지 않는다.
3. 목록 조회와 상세 조회의 응답 구조를 구분한다.
4. 요청 데이터와 조회 응답의 필드명 차이를 확인한다.
5. API 호출 실패 시 오류 메시지를 화면에 표시한다.
6. 데이터가 없을 때는 빈 목록 또는 안내 문구를 표시한다.
7. 구역 좌표와 영상 프레임 해상도를 동일하게 유지한다.
8. 영상 클립 경로가 브라우저에서 재생 가능한 경로인지 확인한다.
9. 다른 담당자가 관리하는 백엔드 파일은 임의로 수정하지 않는다.

---

## 8. 추가 확인 및 협의가 필요한 사항

| 항목 | 확인 내용 |
|---|---|
| 실시간 영상 표시 | 현재 API에는 스트리밍 기능이 없으므로 별도 구현 여부 협의 |
| 실제 YOLO 탐지 | 모델 파일 및 실행 환경 확인 |
| 알림 갱신 | 주기적인 API 조회 또는 별도 실시간 전달 방식 결정 |
| 영상 클립 재생 | `CLIP_PATH`를 브라우저에서 재생할 수 있도록 제공하는 방식 확인 |
| 담당자 관리 | 담당자 등록 및 관리 화면의 필요 여부 확인 |
| 서버 접속 주소 | 다른 컴퓨터에서 접속할 경우 서버 IP 및 실행 설정 확인 |

---

## 9. 담당 범위

**김나라**
- 프론트엔드 화면 개발
- 화면과 백엔드 API 연결
- API 응답 데이터 화면 표시
- API 호출 오류 처리
- 실제 연동 테스트

**백엔드 담당자**
- API 구현 및 수정
- 데이터베이스 관리
- YOLO 탐지 및 이벤트 판정 로직 관리
- 서버 실행 및 테스트 환경 관리

본 문서는 `API_SPEC.md`와 현재 확인한 `app.py`, `store.py`를 기준으로 작성했다.

실제 서버 연동 테스트 결과에 따라 수정 및 보완할 수 있다.