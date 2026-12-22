# 야간 방치 물체 감지 서비스 API 명세 (v0.1)

기본 주소: http://localhost:5000/api
실행 명령: python app.py
요청·응답은 JSON(UTF-8)을 사용한다.

인증 기능은 아직 구현하지 않았다.
로그인 화면은 프론트엔드에서 제공하지만,
실제 계정 인증 및 사용자 권한 관리는 현재 API 범위에 포함하지 않는다.
오류는 항상 `{"error": {"code": "...", "message": "..."}}` 형식이며 HTTP 상태 코드 400(입력 오류), 404(없음), 409(상태 충돌), 501(미구현 환경)을 쓴다.
시각은 ISO 8601 문자열(`2026-12-20T23:00:00`). 좌표는 영상 프레임의 픽셀 좌표이며 구역 polygon과 탐지 bbox는 같은 좌표계여야 한다.
**프레임 해상도는 하나로 고정한다.** 구역 polygon을 그릴 때의 영상 크기와 `/frame`으로 보내는 프레임(또는 탐지 bbox)의 크기가 다르면 구역 판정이 어긋난다. 예: 가로 1280px로 줄인 영상 기준으로 구역을 저장하고, 같은 크기로 프레임을 보낸다.
`ts`는 선택값이다. 생략하면 서버 현재 시각을 쓰고, 녹화 영상을 재생해 시험할 때는 영상 시각을 넣는다.

## 화면(김나라)이 쓰는 API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | /health | 서버 상태 |
| GET/POST | /cameras | 카메라 목록 / 등록 `{camera_name, location?, source_type: FILE\|STREAM, source_url}` |
| GET | /zones?camera_id= | 구역 목록(좌표·야간 설정 포함) |
| POST | /zones | 구역 추가 `{camera_id, zone_name, zone_type?, polygon: [[x,y],...]}` (꼭짓점 3개 이상) |
| PUT/DELETE | /zones/{id} | 구역 수정 / 삭제(사용 안 함 처리) |
| GET/PUT | /zones/{id}/schedules | 야간 시간대·유예 시간 조회 / 전체 교체 `{schedules: [{start_time:"22:00", end_time:"06:00", grace_sec:10}]}`. 시작이 종료보다 늦으면 다음 날로 넘어가는 구간 |
| GET | /classes | 탐지 클래스 6종 |
| GET | /combo-rules | 조합 규칙 목록 |
| PATCH | /combo-rules/{id} | 규칙 켜기/끄기 `{use_yn: "Y"\|"N"}` (적용 전후 비교용) |
| GET/POST | /staff | 담당자 목록 / 등록 `{staff_name, staff_role: GUARDIAN\|CAREGIVER\|NURSE, escalation_order}` |
| GET | /events?status=&zone_id=&level=&from=&to=&limit= | 이벤트 목록(최신순). 미조치 목록은 `status=OPEN` |
| GET | /events/{id} | 이벤트 상세(판정 근거 REASON, BBOX, 신뢰도, CLIP_PATH, alerts, actions 포함) |
| POST | /events/{id}/confirm | 조치 확인 `{staff_id?, memo?, ts?}` → 상태 CONFIRMED, 해당 알림 읽음 처리 |
| POST | /events/{id}/feedback | (추가 기능) 오경보 피드백 `{false_alarm: true\|false}` |
| GET | /alerts?staff_id=&unread=1&event_id= | 알림 목록. 우선순위(1이 높음) 순, 같으면 최신순 |
| POST | /alerts/{id}/read | 알림 읽음 |
| GET | /stats/zones?from=&to= | 구역별 이벤트 수, 미조치 수 |

## 영상 처리(김상훈·손선아·김헌)

1. `POST /session` `{camera_id}` → `{session_id}`. 영상 하나(또는 카메라 하나)당 세션 하나.
2. `POST /frame`. 프레임마다 호출한다. 두 가지 입력 중 하나를 쓴다.
   - JSON: `{session_id, ts?, detections: [{class_id | class_name, track_id, bbox:[x1,y1,x2,y2], conf?}]}` — 탐지를 클라이언트(Colab, 별도 스크립트)가 했을 때, 또는 화면 개발용 가짜 데이터.
   - multipart: `image`(파일), `session_id`, `ts?` — 서버가 YOLO로 탐지·추적. `AOD_MODEL_PATH`에 가중치가 있어야 하며 없으면 501.
   - 응답: `{detections, new_events[], level_ups[], auto_closed[], realerts[], escalated_alerts[], warning}`
3. `DELETE /session/{id}` 세션 종료.
4. `POST /events/{id}/clip` `{clip_path}` — 녹화 모듈(김헌)이 전후 클립 저장 후 경로 등록.
5. `POST /alerts/escalate` `{ts?}` — 미확인 알림을 다음 담당자에게 넘긴다. `/frame` 호출 때마다 자동 실행되지만 프레임이 없을 때를 위해 주기 호출용으로도 둔다.

## 판정 규칙 (judge.py, 설정값은 config.py)

- 구역에 설정된 시간대 안에서만 감시한다. 시간대가 없는 구역은 감시하지 않는다.
- 물체의 발바닥 점(박스 아래 중앙)이 구역 polygon 안에 있어야 한다.
- 박스 중심이 (긴 변 × 0.5) 이상 움직이면 타이머를 다시 시작한다(위치 변화 없음 조건).
- 체류 시간 ≥ 유예 시간이면 CHECK(확인 필요), ≥ 유예 × 2이면 DANGER(위험). 정상은 저장하지 않는다.
- IN_USE_YN='Y' 클래스(휠체어(탑승))는 제외한다. 조합 규칙에 걸린 두 클래스가 가까이 있으면 둘 다 제외한다.
- 탐지가 3초 이하로 끊기면 타이머를 유지하고, 그보다 길면 초기화한다. 열린 이벤트의 물체가 사라지면 자동 종결(AUTO, 조치 이력 AUTO_CLOSE).
- 조치 확인 후 60초가 지나도 물체가 남아 있으면 OPEN으로 되돌리고 재알림(REALERT).
- 알림은 담당자 목록 첫 번째에게 보낸다. 5분 안에 확인이 없으면 다음 담당자에게 넘긴다. 우선순위는 DANGER 1, CHECK 2이고 `zone_type`이 '비상구'면 한 단계 올린다.
- 위 수치(0.5, ×2, 3초, 60초, 5분, 비상구 가중)는 모두 근거 없는 초기값이다. 평가 후 조정해야 한다.

## 프론트엔드 화면 경로

| 경로 | 화면 |
| --- | --- |
| /login | 로그인 |
| /dashboard | 실시간 현황 |
| /alerts | 알림 |
| /settings | 구역·시간대 설정 |
| /history | 조치 기록 |

※ 로그인 화면은 현재 UI만 구현하며 실제 인증 기능은 제공하지 않는다.