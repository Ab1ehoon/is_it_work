"""저장소 (SQLite 구현). 담당: 김헌 — 이 파일을 Oracle(python-oracledb)로 바꿀 자리.

테이블·컬럼은 '테이블 명세서'(Oracle)와 이름을 맞췄다. Oracle로 옮길 때는 이 파일의 Repo와 같은
메서드를 가진 OracleRepo를 만들어 create_app(repo_factory=...)에 넘기면 되고, app.py와 logic.py는 바꾸지 않는다. 시각은 ISO 문자열로 저장한다(Oracle에서는 TIMESTAMP).
"""
import json
import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS TB_CAMERA(
  CAMERA_ID INTEGER PRIMARY KEY AUTOINCREMENT, CAMERA_NAME TEXT NOT NULL, LOCATION TEXT,
  SOURCE_TYPE TEXT NOT NULL CHECK(SOURCE_TYPE IN ('FILE','STREAM')), SOURCE_URL TEXT NOT NULL,
  USE_YN TEXT NOT NULL DEFAULT 'Y' CHECK(USE_YN IN ('Y','N')));
CREATE TABLE IF NOT EXISTS TB_ZONE(
  ZONE_ID INTEGER PRIMARY KEY AUTOINCREMENT, CAMERA_ID INTEGER NOT NULL REFERENCES TB_CAMERA,
  ZONE_NAME TEXT NOT NULL, ZONE_TYPE TEXT, POLYGON TEXT NOT NULL,
  USE_YN TEXT NOT NULL DEFAULT 'Y' CHECK(USE_YN IN ('Y','N')));
CREATE TABLE IF NOT EXISTS TB_ZONE_SCHEDULE(
  SCHEDULE_ID INTEGER PRIMARY KEY AUTOINCREMENT, ZONE_ID INTEGER NOT NULL REFERENCES TB_ZONE,
  START_TIME TEXT NOT NULL, END_TIME TEXT NOT NULL, GRACE_SEC INTEGER NOT NULL,
  USE_YN TEXT NOT NULL DEFAULT 'Y' CHECK(USE_YN IN ('Y','N')));
CREATE TABLE IF NOT EXISTS TB_OBJ_CLASS(
  CLASS_ID INTEGER PRIMARY KEY, CLASS_NAME TEXT NOT NULL UNIQUE,
  IN_USE_YN TEXT NOT NULL DEFAULT 'N' CHECK(IN_USE_YN IN ('Y','N')),
  USE_YN TEXT NOT NULL DEFAULT 'Y' CHECK(USE_YN IN ('Y','N')));
CREATE TABLE IF NOT EXISTS TB_COMBO_RULE(
  RULE_ID INTEGER PRIMARY KEY AUTOINCREMENT, CLASS_ID_A INTEGER NOT NULL REFERENCES TB_OBJ_CLASS,
  CLASS_ID_B INTEGER NOT NULL REFERENCES TB_OBJ_CLASS, DESCRIPTION TEXT,
  USE_YN TEXT NOT NULL DEFAULT 'Y' CHECK(USE_YN IN ('Y','N')), UNIQUE(CLASS_ID_A, CLASS_ID_B));
CREATE TABLE IF NOT EXISTS TB_STAFF(
  STAFF_ID INTEGER PRIMARY KEY AUTOINCREMENT, STAFF_NAME TEXT NOT NULL,
  STAFF_ROLE TEXT NOT NULL CHECK(STAFF_ROLE IN ('GUARDIAN','CAREGIVER','NURSE')),
  ESCALATION_ORDER INTEGER NOT NULL DEFAULT 1,
  USE_YN TEXT NOT NULL DEFAULT 'Y' CHECK(USE_YN IN ('Y','N')));
CREATE TABLE IF NOT EXISTS TB_EVENT(
  EVENT_ID INTEGER PRIMARY KEY AUTOINCREMENT, ZONE_ID INTEGER NOT NULL REFERENCES TB_ZONE,
  CLASS_ID INTEGER NOT NULL REFERENCES TB_OBJ_CLASS, TRACK_ID INTEGER, FIRST_SEEN_AT TEXT NOT NULL,
  DWELL_SEC INTEGER NOT NULL, LEVEL_CD TEXT NOT NULL CHECK(LEVEL_CD IN ('CHECK','DANGER')),
  STATUS TEXT NOT NULL DEFAULT 'OPEN' CHECK(STATUS IN ('OPEN','CONFIRMED','CLOSED')),
  CONFIDENCE REAL, BBOX TEXT, REASON TEXT, CLIP_PATH TEXT, CLOSED_AT TEXT,
  CLOSE_TYPE TEXT CHECK(CLOSE_TYPE IN ('MANUAL','AUTO')));
CREATE TABLE IF NOT EXISTS TB_ALERT(
  ALERT_ID INTEGER PRIMARY KEY AUTOINCREMENT, EVENT_ID INTEGER NOT NULL REFERENCES TB_EVENT,
  STAFF_ID INTEGER NOT NULL REFERENCES TB_STAFF, PRIORITY INTEGER NOT NULL CHECK(PRIORITY BETWEEN 1 AND 3),
  SENT_AT TEXT NOT NULL, READ_AT TEXT, ESCALATION_STEP INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS TB_ACTION(
  ACTION_ID INTEGER PRIMARY KEY AUTOINCREMENT, EVENT_ID INTEGER NOT NULL REFERENCES TB_EVENT,
  STAFF_ID INTEGER REFERENCES TB_STAFF,
  ACTION_TYPE TEXT NOT NULL CHECK(ACTION_TYPE IN ('CONFIRM','AUTO_CLOSE','REALERT')),
  ACTION_AT TEXT NOT NULL, MEMO TEXT);
CREATE TABLE IF NOT EXISTS TB_FEEDBACK(
  FEEDBACK_ID INTEGER PRIMARY KEY AUTOINCREMENT, EVENT_ID INTEGER NOT NULL REFERENCES TB_EVENT,
  FALSE_ALARM_YN TEXT NOT NULL CHECK(FALSE_ALARM_YN IN ('Y','N')), FEEDBACK_AT TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS IX_EVENT_ZONE_TIME ON TB_EVENT(ZONE_ID, FIRST_SEEN_AT);
CREATE INDEX IF NOT EXISTS IX_EVENT_STATUS ON TB_EVENT(STATUS);
CREATE INDEX IF NOT EXISTS IX_ALERT_EVENT_READ ON TB_ALERT(EVENT_ID, READ_AT);
CREATE INDEX IF NOT EXISTS IX_ACTION_EVENT ON TB_ACTION(EVENT_ID);
"""

SEED_CLASSES = [(1, "휠체어(탑승)", "Y"), (2, "휠체어(빈)", "N"), (3, "수액걸이", "N"),
                (4, "병상(이동침대)", "N"), (5, "의자", "N"), (6, "가방", "N")]
SEED_RULES = [(3, 4, "수액걸이 + 병상: 이동 중"), (3, 1, "수액걸이 + 휠체어(탑승): 이동 중")]


def iso(dt):
    return dt.isoformat(timespec="seconds") if isinstance(dt, datetime) else dt


class Repo:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")

    # ---- 초기화 ----
    def init(self):
        self.conn.executescript(SCHEMA)
        if not self.q("SELECT 1 FROM TB_OBJ_CLASS LIMIT 1"):
            for r in SEED_CLASSES:
                self.conn.execute("INSERT INTO TB_OBJ_CLASS(CLASS_ID,CLASS_NAME,IN_USE_YN) VALUES(?,?,?)", r)
            for r in SEED_RULES:
                self.conn.execute("INSERT INTO TB_COMBO_RULE(CLASS_ID_A,CLASS_ID_B,DESCRIPTION) VALUES(?,?,?)", r)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ---- 공통 ----
    def q(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def ins(self, sql, args=()):
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        return cur.lastrowid

    def run(self, sql, args=()):
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        return cur.rowcount

    # ---- 카메라·구역·설정 ----
    def cameras(self):
        return self.q("SELECT * FROM TB_CAMERA WHERE USE_YN='Y' ORDER BY CAMERA_ID")

    def camera(self, cid):
        return self.one("SELECT * FROM TB_CAMERA WHERE CAMERA_ID=?", (cid,))

    def add_camera(self, name, location, source_type, source_url):
        return self.ins("INSERT INTO TB_CAMERA(CAMERA_NAME,LOCATION,SOURCE_TYPE,SOURCE_URL) VALUES(?,?,?,?)",
                        (name, location, source_type, source_url))

    def zones(self, camera_id=None, with_schedules=False):
        rows = (self.q("SELECT * FROM TB_ZONE WHERE USE_YN='Y' AND CAMERA_ID=? ORDER BY ZONE_ID", (camera_id,))
                if camera_id else self.q("SELECT * FROM TB_ZONE WHERE USE_YN='Y' ORDER BY ZONE_ID"))
        for r in rows:
            r["polygon"] = json.loads(r.pop("POLYGON"))
            if with_schedules:
                r["schedules"] = self.schedules(r["ZONE_ID"])
        return rows

    def zone(self, zid):
        r = self.one("SELECT * FROM TB_ZONE WHERE ZONE_ID=? AND USE_YN='Y'", (zid,))
        if r:
            r["polygon"] = json.loads(r.pop("POLYGON"))
        return r

    def add_zone(self, camera_id, name, ztype, polygon):
        return self.ins("INSERT INTO TB_ZONE(CAMERA_ID,ZONE_NAME,ZONE_TYPE,POLYGON) VALUES(?,?,?,?)",
                        (camera_id, name, ztype, json.dumps(polygon)))

    def update_zone(self, zid, name, ztype, polygon):
        return self.run("UPDATE TB_ZONE SET ZONE_NAME=?,ZONE_TYPE=?,POLYGON=? WHERE ZONE_ID=?",
                        (name, ztype, json.dumps(polygon), zid))

    def delete_zone(self, zid):
        return self.run("UPDATE TB_ZONE SET USE_YN='N' WHERE ZONE_ID=?", (zid,))

    def schedules(self, zid):
        return self.q("SELECT * FROM TB_ZONE_SCHEDULE WHERE ZONE_ID=? AND USE_YN='Y' ORDER BY SCHEDULE_ID", (zid,))

    def replace_schedules(self, zid, items):
        self.conn.execute("UPDATE TB_ZONE_SCHEDULE SET USE_YN='N' WHERE ZONE_ID=?", (zid,))
        for it in items:
            self.conn.execute("INSERT INTO TB_ZONE_SCHEDULE(ZONE_ID,START_TIME,END_TIME,GRACE_SEC) VALUES(?,?,?,?)",
                              (zid, it["start_time"], it["end_time"], it["grace_sec"]))
        self.conn.commit()

    # ---- 클래스·규칙·담당자 ----
    def classes(self):
        return self.q("SELECT * FROM TB_OBJ_CLASS WHERE USE_YN='Y' ORDER BY CLASS_ID")

    def rules(self, only_active=False):
        sql = "SELECT * FROM TB_COMBO_RULE" + (" WHERE USE_YN='Y'" if only_active else "") + " ORDER BY RULE_ID"
        return self.q(sql)

    def set_rule_use(self, rid, yn):
        return self.run("UPDATE TB_COMBO_RULE SET USE_YN=? WHERE RULE_ID=?", (yn, rid))

    def staff(self):
        return self.q("SELECT * FROM TB_STAFF WHERE USE_YN='Y' ORDER BY ESCALATION_ORDER, STAFF_ID")

    def add_staff(self, name, role, order):
        return self.ins("INSERT INTO TB_STAFF(STAFF_NAME,STAFF_ROLE,ESCALATION_ORDER) VALUES(?,?,?)", (name, role, order))

    # ---- 이벤트·알림·조치 ----
    def add_event(self, zone_id, class_id, track_id, first_seen, dwell, level, conf, bbox, reason):
        return self.ins(
            "INSERT INTO TB_EVENT(ZONE_ID,CLASS_ID,TRACK_ID,FIRST_SEEN_AT,DWELL_SEC,LEVEL_CD,CONFIDENCE,BBOX,REASON)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (zone_id, class_id, track_id, iso(first_seen), dwell, level, conf, json.dumps(bbox), reason))

    def update_event_level(self, eid, level, dwell, reason):
        self.run("UPDATE TB_EVENT SET LEVEL_CD=?,DWELL_SEC=?,REASON=? WHERE EVENT_ID=?", (level, dwell, reason, eid))

    def event(self, eid):
        r = self.one("""SELECT e.*, z.ZONE_NAME, z.ZONE_TYPE, c.CLASS_NAME FROM TB_EVENT e
                        JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
                        WHERE e.EVENT_ID=?""", (eid,))
        if r and r.get("BBOX"):
            r["BBOX"] = json.loads(r["BBOX"])
        return r

    def events(self, status=None, zone_id=None, level=None, since=None, until=None, limit=200):
        sql = """SELECT e.*, z.ZONE_NAME, c.CLASS_NAME FROM TB_EVENT e
                 JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID WHERE 1=1"""
        a = []
        for col, v, op in (("e.STATUS", status, "="), ("e.ZONE_ID", zone_id, "="), ("e.LEVEL_CD", level, "="),
                           ("e.FIRST_SEEN_AT", since, ">="), ("e.FIRST_SEEN_AT", until, "<=")):
            if v not in (None, ""):
                sql += f" AND {col}{op}?"
                a.append(v)
        sql += " ORDER BY e.FIRST_SEEN_AT DESC LIMIT ?"
        a.append(limit)
        rows = self.q(sql, a)
        for r in rows:
            if r.get("BBOX"):
                r["BBOX"] = json.loads(r["BBOX"])
        return rows

    def set_event_status(self, eid, status, closed_at=None, close_type=None):
        self.run("UPDATE TB_EVENT SET STATUS=?,CLOSED_AT=COALESCE(?,CLOSED_AT),CLOSE_TYPE=COALESCE(?,CLOSE_TYPE) WHERE EVENT_ID=?",
                 (status, iso(closed_at), close_type, eid))

    def set_clip(self, eid, path):
        return self.run("UPDATE TB_EVENT SET CLIP_PATH=? WHERE EVENT_ID=?", (path, eid))

    def add_alert(self, eid, staff_id, priority, sent_at, step):
        return self.ins("INSERT INTO TB_ALERT(EVENT_ID,STAFF_ID,PRIORITY,SENT_AT,ESCALATION_STEP) VALUES(?,?,?,?,?)",
                        (eid, staff_id, priority, iso(sent_at), step))

    def alerts(self, staff_id=None, unread=False, event_id=None, limit=200):
        sql = """SELECT a.*, e.ZONE_ID, e.CLASS_ID, e.LEVEL_CD, e.STATUS, z.ZONE_NAME, c.CLASS_NAME, s.STAFF_NAME
                 FROM TB_ALERT a JOIN TB_EVENT e ON e.EVENT_ID=a.EVENT_ID
                 JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
                 JOIN TB_STAFF s ON s.STAFF_ID=a.STAFF_ID WHERE 1=1"""
        a = []
        if staff_id:
            sql += " AND a.STAFF_ID=?"; a.append(staff_id)
        if event_id:
            sql += " AND a.EVENT_ID=?"; a.append(event_id)
        if unread:
            sql += " AND a.READ_AT IS NULL"
        sql += " ORDER BY a.PRIORITY, a.SENT_AT DESC LIMIT ?"
        a.append(limit)
        return self.q(sql, a)

    def alert(self, aid):
        return self.one("SELECT * FROM TB_ALERT WHERE ALERT_ID=?", (aid,))

    def mark_read(self, aid, at):
        return self.run("UPDATE TB_ALERT SET READ_AT=COALESCE(READ_AT,?) WHERE ALERT_ID=?", (iso(at), aid))

    def mark_event_alerts_read(self, eid, at):
        self.run("UPDATE TB_ALERT SET READ_AT=COALESCE(READ_AT,?) WHERE EVENT_ID=?", (iso(at), eid))

    def set_event_alert_priority(self, eid, priority):
        self.run("UPDATE TB_ALERT SET PRIORITY=? WHERE EVENT_ID=?", (priority, eid))

    def pending_escalations(self):
        """열린 이벤트별 '가장 최근 알림'이 아직 확인되지 않은 것."""
        return self.q("""SELECT a.* FROM TB_ALERT a JOIN TB_EVENT e ON e.EVENT_ID=a.EVENT_ID
                         WHERE e.STATUS='OPEN' AND a.READ_AT IS NULL
                           AND a.ALERT_ID=(SELECT MAX(ALERT_ID) FROM TB_ALERT WHERE EVENT_ID=a.EVENT_ID)""")

    def add_action(self, eid, staff_id, atype, at, memo=None):
        return self.ins("INSERT INTO TB_ACTION(EVENT_ID,STAFF_ID,ACTION_TYPE,ACTION_AT,MEMO) VALUES(?,?,?,?,?)",
                        (eid, staff_id, atype, iso(at), memo))

    def actions(self, eid):
        return self.q("SELECT * FROM TB_ACTION WHERE EVENT_ID=? ORDER BY ACTION_AT, ACTION_ID", (eid,))

    def add_feedback(self, eid, false_alarm, at):
        return self.ins("INSERT INTO TB_FEEDBACK(EVENT_ID,FALSE_ALARM_YN,FEEDBACK_AT) VALUES(?,?,?)",
                        (eid, "Y" if false_alarm else "N", iso(at)))

    def zone_counts(self, since=None, until=None):
        sql = """SELECT z.ZONE_ID, z.ZONE_NAME, COUNT(e.EVENT_ID) AS EVENT_CNT,
                        SUM(CASE WHEN e.STATUS='OPEN' THEN 1 ELSE 0 END) AS OPEN_CNT
                 FROM TB_ZONE z LEFT JOIN TB_EVENT e ON e.ZONE_ID=z.ZONE_ID"""
        a = []
        if since:
            sql += " AND e.FIRST_SEEN_AT>=?"; a.append(since)
        if until:
            sql += " AND e.FIRST_SEEN_AT<=?"; a.append(until)
        sql += " WHERE z.USE_YN='Y' GROUP BY z.ZONE_ID, z.ZONE_NAME ORDER BY z.ZONE_ID"
        return self.q(sql, a)
