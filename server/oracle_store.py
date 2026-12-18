
import os
import json
import getpass
from datetime import datetime

import oracledb

_CACHED_ORACLE_PASSWORD = None


def _to_datetime(value):
    """ISO 문자열을 Oracle TIMESTAMP용 datetime으로 변환."""
    if value in (None, ""):
        return None

    if isinstance(value, datetime):
        return value

    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))

    if result.tzinfo is not None:
        result = result.replace(tzinfo=None)

    return result


def _to_iso(value):
    """Oracle 조회 결과의 datetime을 ISO 문자열로 변환."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return value


def _convert_sql(sql):
    """SQLite의 ? 바인딩을 Oracle의 :1, :2 형식으로 변환."""
    parts = sql.split("?")

    if len(parts) == 1:
        return sql

    result = parts[0]

    for index, part in enumerate(parts[1:], start=1):
        result += f":{index}" + part

    return result


class OracleRepo:

    def __init__(self, user=None, password=None, host=None,
                 port=None, sid=None):

        global _CACHED_ORACLE_PASSWORD

        self.user = user or os.environ.get(
            "AOD_ORACLE_USER", "C##LG_DB"
        )

        self.password = (
            password
            or os.environ.get("AOD_ORACLE_PASSWORD")
            or _CACHED_ORACLE_PASSWORD
        )

        if not self.password:
            self.password = getpass.getpass("Oracle 비밀번호 입력: ")
            _CACHED_ORACLE_PASSWORD = self.password

        self.host = host or os.environ.get(
            "AOD_ORACLE_HOST", "localhost"
        )

        self.port = int(
            port or os.environ.get("AOD_ORACLE_PORT", "1521")
        )

        self.sid = sid or os.environ.get(
            "AOD_ORACLE_SID", "xe"
        )

        dsn = oracledb.makedsn(
            self.host,
            self.port,
            sid=self.sid
        )

        self.conn = oracledb.connect(
            user=self.user,
            password=self.password,
            dsn=dsn
        )

    # -----------------------------
    # 초기화 및 연결 종료
    # -----------------------------

    def init(self):
        """Oracle 연결 상태 확인."""
        self.q("SELECT 1 AS OK FROM DUAL")

    def close(self):
        if self.conn:
            self.conn.close()

    # -----------------------------
    # 공통 데이터 처리
    # -----------------------------

    def q(self, sql, args=()):
        cursor = self.conn.cursor()

        try:
            cursor.execute(_convert_sql(sql), args)

            columns = (
                [col[0] for col in cursor.description]
                if cursor.description else []
            )

            rows = []

            for row in cursor.fetchall():
                item = dict(zip(columns, row))

                for key, value in item.items():
                    if hasattr(value, "read"):
                        item[key] = value.read()
                    else:
                        item[key] = _to_iso(value)

                rows.append(item)

            return rows

        finally:
            cursor.close()

    def one(self, sql, args=()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def ins(self, sql, args=(), id_column=None):
        cursor = self.conn.cursor()

        try:
            converted_sql = _convert_sql(sql)

            if id_column:
                out_id = cursor.var(oracledb.DB_TYPE_NUMBER)

                binds = list(args) + [out_id]
                out_position = len(binds)

                cursor.execute(
                    converted_sql
                    + f" RETURNING {id_column} INTO :{out_position}",
                    binds
                )

                result = out_id.getvalue()

                new_id = (
                    result[0]
                    if isinstance(result, list)
                    else result
                )

                self.conn.commit()
                return int(new_id)

            cursor.execute(converted_sql, args)
            self.conn.commit()

            return cursor.rowcount

        except Exception:
            self.conn.rollback()
            raise

        finally:
            cursor.close()

    def run(self, sql, args=()):
        cursor = self.conn.cursor()

        try:
            cursor.execute(_convert_sql(sql), args)
            self.conn.commit()
            return cursor.rowcount

        except Exception:
            self.conn.rollback()
            raise

        finally:
            cursor.close()

    # -----------------------------
    # 카메라
    # -----------------------------

    def cameras(self):
        return self.q(
            "SELECT * FROM TB_CAMERA "
            "WHERE USE_YN='Y' ORDER BY CAMERA_ID"
        )

    def camera(self, cid):
        return self.one(
            "SELECT * FROM TB_CAMERA WHERE CAMERA_ID=?",
            (cid,)
        )

    def add_camera(self, name, location, source_type, source_url):
        return self.ins(
            "INSERT INTO TB_CAMERA"
            "(CAMERA_NAME,LOCATION,SOURCE_TYPE,SOURCE_URL) "
            "VALUES(?,?,?,?)",
            (name, location, source_type, source_url),
            "CAMERA_ID"
        )

    # -----------------------------
    # 구역
    # -----------------------------

    def zones(self, camera_id=None, with_schedules=False):

        if camera_id:
            rows = self.q(
                "SELECT * FROM TB_ZONE "
                "WHERE USE_YN='Y' AND CAMERA_ID=? "
                "ORDER BY ZONE_ID",
                (camera_id,)
            )
        else:
            rows = self.q(
                "SELECT * FROM TB_ZONE "
                "WHERE USE_YN='Y' ORDER BY ZONE_ID"
            )

        for row in rows:
            polygon = row.pop("POLYGON", None)
            row["polygon"] = (
                json.loads(polygon) if polygon else []
            )

            if with_schedules:
                row["schedules"] = self.schedules(row["ZONE_ID"])

        return rows

    def zone(self, zid):
        row = self.one(
            "SELECT * FROM TB_ZONE "
            "WHERE ZONE_ID=? AND USE_YN='Y'",
            (zid,)
        )

        if row:
            polygon = row.pop("POLYGON", None)
            row["polygon"] = (
                json.loads(polygon) if polygon else []
            )

        return row

    def add_zone(self, camera_id, name, ztype, polygon):
        return self.ins(
            "INSERT INTO TB_ZONE"
            "(CAMERA_ID,ZONE_NAME,ZONE_TYPE,POLYGON) "
            "VALUES(?,?,?,?)",
            (camera_id, name, ztype, json.dumps(polygon)),
            "ZONE_ID"
        )

    def update_zone(self, zid, name, ztype, polygon):
        return self.run(
            "UPDATE TB_ZONE "
            "SET ZONE_NAME=?,ZONE_TYPE=?,POLYGON=? "
            "WHERE ZONE_ID=?",
            (name, ztype, json.dumps(polygon), zid)
        )

    def delete_zone(self, zid):
        return self.run(
            "UPDATE TB_ZONE SET USE_YN='N' WHERE ZONE_ID=?",
            (zid,)
        )

    # -----------------------------
    # 스케줄
    # -----------------------------

    def schedules(self, zid):
        return self.q(
            "SELECT * FROM TB_ZONE_SCHEDULE "
            "WHERE ZONE_ID=? AND USE_YN='Y' "
            "ORDER BY SCHEDULE_ID",
            (zid,)
        )

    def replace_schedules(self, zid, items):
        cursor = self.conn.cursor()

        try:
            cursor.execute(
                "UPDATE TB_ZONE_SCHEDULE "
                "SET USE_YN='N' WHERE ZONE_ID=:1",
                (zid,)
            )

            for item in items:
                cursor.execute(
                    "INSERT INTO TB_ZONE_SCHEDULE"
                    "(ZONE_ID,START_TIME,END_TIME,GRACE_SEC) "
                    "VALUES(:1,:2,:3,:4)",
                    (
                        zid,
                        item["start_time"],
                        item["end_time"],
                        item["grace_sec"]
                    )
                )

            self.conn.commit()

        except Exception:
            self.conn.rollback()
            raise

        finally:
            cursor.close()

    # -----------------------------
    # 객체 클래스 및 규칙
    # -----------------------------

    def classes(self):
        return self.q(
            "SELECT * FROM TB_OBJ_CLASS "
            "WHERE USE_YN='Y' ORDER BY CLASS_ID"
        )

    def rules(self, only_active=False):
        sql = "SELECT * FROM TB_COMBO_RULE"

        if only_active:
            sql += " WHERE USE_YN='Y'"

        sql += " ORDER BY RULE_ID"

        return self.q(sql)

    def set_rule_use(self, rid, yn):
        return self.run(
            "UPDATE TB_COMBO_RULE SET USE_YN=? WHERE RULE_ID=?",
            (yn, rid)
        )

    # -----------------------------
    # 담당자
    # -----------------------------

    def staff(self):
        return self.q(
            "SELECT * FROM TB_STAFF "
            "WHERE USE_YN='Y' "
            "ORDER BY ESCALATION_ORDER, STAFF_ID"
        )

    def add_staff(self, name, role, order):
        return self.ins(
            "INSERT INTO TB_STAFF"
            "(STAFF_NAME,STAFF_ROLE,ESCALATION_ORDER) "
            "VALUES(?,?,?)",
            (name, role, order),
            "STAFF_ID"
        )

    # -----------------------------
    # 이벤트
    # -----------------------------

    def add_event(
        self, zone_id, class_id, track_id,
        first_seen, dwell, level, conf, bbox, reason
    ):
        return self.ins(
            "INSERT INTO TB_EVENT"
            "(ZONE_ID,CLASS_ID,TRACK_ID,FIRST_SEEN_AT,"
            "DWELL_SEC,LEVEL_CD,CONFIDENCE,BBOX,REASON) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                zone_id,
                class_id,
                track_id,
                _to_datetime(first_seen),
                dwell,
                level,
                conf,
                json.dumps(bbox),
                reason
            ),
            "EVENT_ID"
        )

    def update_event_level(self, eid, level, dwell, reason):
        return self.run(
            "UPDATE TB_EVENT "
            "SET LEVEL_CD=?,DWELL_SEC=?,REASON=? "
            "WHERE EVENT_ID=?",
            (level, dwell, reason, eid)
        )

    def event(self, eid):
        row = self.one(
            """SELECT e.*, z.ZONE_NAME, z.ZONE_TYPE, c.CLASS_NAME
               FROM TB_EVENT e
               JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID
               JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
               WHERE e.EVENT_ID=?""",
            (eid,)
        )

        if row and row.get("BBOX"):
            row["BBOX"] = json.loads(row["BBOX"])

        return row

    def events(
        self, status=None, zone_id=None,
        level=None, since=None, until=None, limit=200
    ):
        sql = """SELECT e.*, z.ZONE_NAME, c.CLASS_NAME
                 FROM TB_EVENT e
                 JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID
                 JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
                 WHERE 1=1"""

        args = []

        filters = (
            ("e.STATUS", status, "="),
            ("e.ZONE_ID", zone_id, "="),
            ("e.LEVEL_CD", level, "="),
            ("e.FIRST_SEEN_AT", since, ">="),
            ("e.FIRST_SEEN_AT", until, "<=")
        )

        for column, value, operator in filters:
            if value not in (None, ""):
                sql += f" AND {column}{operator}?"
                if column == "e.FIRST_SEEN_AT":
                    value = _to_datetime(value)
                args.append(value)

        limit = max(1, min(int(limit), 1000))

        sql += (
            " ORDER BY e.FIRST_SEEN_AT DESC "
            f"FETCH FIRST {limit} ROWS ONLY"
        )

        rows = self.q(sql, args)

        for row in rows:
            if row.get("BBOX"):
                row["BBOX"] = json.loads(row["BBOX"])

        return rows

    def set_event_status(
        self, eid, status, closed_at=None, close_type=None
    ):
        return self.run(
            "UPDATE TB_EVENT "
            "SET STATUS=?,"
            "CLOSED_AT=COALESCE(?,CLOSED_AT),"
            "CLOSE_TYPE=COALESCE(?,CLOSE_TYPE) "
            "WHERE EVENT_ID=?",
            (
                status,
                _to_datetime(closed_at),
                close_type,
                eid
            )
        )

    def set_clip(self, eid, path):
        return self.run(
            "UPDATE TB_EVENT SET CLIP_PATH=? WHERE EVENT_ID=?",
            (path, eid)
        )

    # -----------------------------
    # 알림
    # -----------------------------

    def add_alert(self, eid, staff_id, priority, sent_at, step):
        return self.ins(
            "INSERT INTO TB_ALERT"
            "(EVENT_ID,STAFF_ID,PRIORITY,SENT_AT,ESCALATION_STEP) "
            "VALUES(?,?,?,?,?)",
            (
                eid,
                staff_id,
                priority,
                _to_datetime(sent_at),
                step
            ),
            "ALERT_ID"
        )

    def alerts(
        self, staff_id=None, unread=False,
        event_id=None, limit=200
    ):
        sql = """SELECT a.*, e.ZONE_ID, e.CLASS_ID,
                        e.LEVEL_CD, e.STATUS,
                        z.ZONE_NAME, c.CLASS_NAME, s.STAFF_NAME
                 FROM TB_ALERT a
                 JOIN TB_EVENT e ON e.EVENT_ID=a.EVENT_ID
                 JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID
                 JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
                 JOIN TB_STAFF s ON s.STAFF_ID=a.STAFF_ID
                 WHERE 1=1"""

        args = []

        if staff_id:
            sql += " AND a.STAFF_ID=?"
            args.append(staff_id)

        if event_id:
            sql += " AND a.EVENT_ID=?"
            args.append(event_id)

        if unread:
            sql += " AND a.READ_AT IS NULL"

        limit = max(1, min(int(limit), 1000))

        sql += (
            " ORDER BY a.PRIORITY, a.SENT_AT DESC "
            f"FETCH FIRST {limit} ROWS ONLY"
        )

        return self.q(sql, args)

    def alert(self, aid):
        return self.one(
            "SELECT * FROM TB_ALERT WHERE ALERT_ID=?",
            (aid,)
        )

    def mark_read(self, aid, at):
        return self.run(
            "UPDATE TB_ALERT "
            "SET READ_AT=COALESCE(READ_AT,?) "
            "WHERE ALERT_ID=?",
            (_to_datetime(at), aid)
        )

    def mark_event_alerts_read(self, eid, at):
        return self.run(
            "UPDATE TB_ALERT "
            "SET READ_AT=COALESCE(READ_AT,?) "
            "WHERE EVENT_ID=?",
            (_to_datetime(at), eid)
        )

    def set_event_alert_priority(self, eid, priority):
        return self.run(
            "UPDATE TB_ALERT SET PRIORITY=? WHERE EVENT_ID=?",
            (priority, eid)
        )

    def pending_escalations(self):
        """열린 이벤트별 가장 최근 알림 중 미확인 알림 조회."""
        return self.q(
            """SELECT a.*
               FROM TB_ALERT a
               JOIN TB_EVENT e ON e.EVENT_ID=a.EVENT_ID
               WHERE e.STATUS='OPEN'
                 AND a.READ_AT IS NULL
                 AND a.ALERT_ID=(
                     SELECT MAX(ALERT_ID)
                     FROM TB_ALERT
                     WHERE EVENT_ID=a.EVENT_ID
                 )"""
        )

    # -----------------------------
    # 조치
    # -----------------------------

    def add_action(self, eid, staff_id, atype, at, memo=None):
        return self.ins(
            "INSERT INTO TB_ACTION"
            "(EVENT_ID,STAFF_ID,ACTION_TYPE,ACTION_AT,MEMO) "
            "VALUES(?,?,?,?,?)",
            (
                eid,
                staff_id,
                atype,
                _to_datetime(at),
                memo
            ),
            "ACTION_ID"
        )

    def actions(self, eid):
        return self.q(
            "SELECT * FROM TB_ACTION "
            "WHERE EVENT_ID=? "
            "ORDER BY ACTION_AT, ACTION_ID",
            (eid,)
        )

    # -----------------------------
    # 피드백
    # -----------------------------

    def add_feedback(self, eid, false_alarm, at):
        return self.ins(
            "INSERT INTO TB_FEEDBACK"
            "(EVENT_ID,FALSE_ALARM_YN,FEEDBACK_AT) "
            "VALUES(?,?,?)",
            (
                eid,
                "Y" if false_alarm else "N",
                _to_datetime(at)
            ),
            "FEEDBACK_ID"
        )

    # -----------------------------
    # 구역별 통계
    # -----------------------------

    def zone_counts(self, since=None, until=None):
        sql = """SELECT z.ZONE_ID, z.ZONE_NAME,
                        COUNT(e.EVENT_ID) AS EVENT_CNT,
                        NVL(SUM(
                            CASE WHEN e.STATUS='OPEN'
                                 THEN 1 ELSE 0 END
                        ), 0) AS OPEN_CNT
                 FROM TB_ZONE z
                 LEFT JOIN TB_EVENT e
                    ON e.ZONE_ID=z.ZONE_ID"""

        args = []

        if since:
            sql += " AND e.FIRST_SEEN_AT>=?"
            args.append(_to_datetime(since))

        if until:
            sql += " AND e.FIRST_SEEN_AT<=?"
            args.append(_to_datetime(until))

        sql += (
            " WHERE z.USE_YN='Y' "
            "GROUP BY z.ZONE_ID, z.ZONE_NAME "
            "ORDER BY z.ZONE_ID"
        )

        return self.q(sql, args)
