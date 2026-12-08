-- Oracle 테이블 초안 (SQL Developer에서 실행)
CREATE TABLE room (
  room_no      VARCHAR2(10) PRIMARY KEY,
  ward         VARCHAR2(30),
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
  risk_level   VARCHAR2(20),                 -- 위험 / 확인 필요
  conf         NUMBER(4,3)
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
  created_at   DATE DEFAULT SYSDATE,
  expire_at    DATE                          -- 보관 기간 만료일
);
