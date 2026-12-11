-- Oracle 테이블 (SQL Developer에서 실행). API 명세서 기준 2026-12-11 수정
-- 주의: GENERATED ... AS IDENTITY는 Oracle 12c 이상. 11g(XE)이면 시퀀스로 바꿔야 함
CREATE TABLE room (
  room_no      VARCHAR2(10) PRIMARY KEY,
  ward         VARCHAR2(30),
  beds         NUMBER(2) DEFAULT 1,
  high_risk    CHAR(1) DEFAULT 'N' CHECK (high_risk IN ('Y','N'))
);

CREATE TABLE app_user (
  user_id      VARCHAR2(30) PRIMARY KEY,
  password     VARCHAR2(100) NOT NULL,       -- 실제로는 해시 저장
  name         VARCHAR2(30),
  role         VARCHAR2(10) CHECK (role IN ('NURSE','ADMIN'))
);

CREATE TABLE round_check (                   -- 라운딩 점검 1회
  session_id   VARCHAR2(20) PRIMARY KEY,
  room_no      VARCHAR2(10) REFERENCES room(room_no),
  user_id      VARCHAR2(30) REFERENCES app_user(user_id),
  started_at   DATE,
  duration_sec NUMBER,
  rechecked    CHAR(1) DEFAULT 'N'           -- 선명 프레임 재판정 여부
);

CREATE TABLE risk_item (                     -- 점검에서 인정된 위험 항목
  item_id      NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id   VARCHAR2(20) REFERENCES round_check(session_id),
  cls          VARCHAR2(30),
  risk_level   VARCHAR2(10) CHECK (risk_level IN ('risk','check')),
  conf         NUMBER(4,3),
  bed_no       NUMBER(2),                    -- 다인실: 가장 가까운 침대 번호
  change_type  VARCHAR2(10) CHECK (change_type IN ('new','persist')),  -- API의 change
  status       VARCHAR2(10) DEFAULT 'open' CHECK (status IN ('open','done','dismissed')),
  snapshot     VARCHAR2(200)                 -- 대표 사진 경로
);

CREATE TABLE action_log (                    -- 조치 기록
  action_id    NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  item_id      NUMBER REFERENCES risk_item(item_id),
  action       VARCHAR2(10) CHECK (action IN ('DONE','DISMISS')),
  user_id      VARCHAR2(30) REFERENCES app_user(user_id),
  acted_at     DATE DEFAULT SYSDATE
);

CREATE TABLE room_exception (                -- 확인·해제된 항목: 다음 라운딩부터 알리지 않음
  room_no      VARCHAR2(10) REFERENCES room(room_no),
  cls          VARCHAR2(30),
  created_at   DATE DEFAULT SYSDATE,
  PRIMARY KEY (room_no, cls)
);

CREATE TABLE event_clip (                    -- 위험 구간 녹화 (사람 가림 후 저장, 추가 기능)
  clip_id      NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id   VARCHAR2(20) REFERENCES round_check(session_id),
  file_path    VARCHAR2(200),
  trigger_type VARCHAR2(20) CHECK (trigger_type IN ('risk_confirmed','person_near')),
  created_at   DATE DEFAULT SYSDATE,
  expire_at    DATE                          -- 보관 기간 만료일
);
