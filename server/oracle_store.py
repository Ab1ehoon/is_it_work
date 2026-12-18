
import os
import json
import getpass
from datetime import datetime

import oracledb

_CACHED_ORACLE_PASSWORD = None

def _to_datetime(value):
    """ISO 문자열을 Oracle TIMESTAMP에 전달할 datetime으로 변환."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_iso(value):
    """Oracle 조회 결과의 datetime을 기존 API용 ISO 문자열로 변환."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return value


    class OracleRepo:
          def __init__(self, user=None, password=None, host=None,
                 port=None, sid=None):
        global _CACHED_ORACLE_PASSWORD

        self.user = user or os.environ.get("AOD_ORACLE_USER", "C##LG_DB")
        self.password = (
            password
            or os.environ.get("AOD_ORACLE_PASSWORD")
            or _CACHED_ORACLE_PASSWORD
        )
    if not self.password:
        self.password = getpass.getpass("Oracle 비밀번호 입력: ")
        _CACHED_ORACLE_PASSWORD = self.password
            self.host = host or os.environ.get("AOD_ORACLE_HOST", "localhost")
            self.port = int(port or os.environ.get("AOD_ORACLE_PORT", "1521"))
            self.sid = sid or os.environ.get("AOD_ORACLE_SID", "xe")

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

    def init(self):
        """Oracle 테이블은 schema.sql에서 생성하므로 여기서는 확인만 한다."""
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
            cursor.execute(sql, args)
            columns = [col[0] for col in cursor.description] if cursor.description else []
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
            if id_column:
                out_id = cursor.var(oracledb.NUMBER)
                cursor.execute(
                    sql + f" RETURNING {id_column} INTO :out_id",
                    list(args) + [out_id]
                )
                result = out_id.getvalue()
                new_id = result[0] if isinstance(result, list) else result
                self.conn.commit()
                return int(new_id)

            cursor.execute(sql, args)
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
            cursor.execute(sql, args)
            count = cursor.rowcount
            self.conn.commit()
            return count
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
            "SELECT * FROM TB_CAMERA WHERE USE_YN='Y' ORDER BY CAMERA_ID"
        )

    def camera(self, cid):
        return self.one(
            "SELECT * FROM TB_CAMERA WHERE CAMERA_ID=:1",
            (cid,)
        )

    def add_camera(self, name, location, source_type, source_url):
        return self.ins(
            """INSERT INTO TB_CAMERA
               (CAMERA_NAME, LOCATION, SOURCE_TYPE, SOURCE_URL)
               VALUES (:1, :2, :3, :4)""",
            (name, location, source_type, source_url),
            "CAMERA_ID"
        )

    # -----------------------------
    # 구역
    # -----------------------------
    def zones(self, camera_id=None, with_schedules=False):
        if camera_id:
            rows = self.q(
                """SELECT * FROM TB_ZONE
                   WHERE USE_YN='Y' AND CAMERA_ID=:1
                   ORDER BY ZONE_ID""",
                (camera_id,)
            )
        else:
            rows = self.q(
                """SELECT * FROM TB_ZONE
                   WHERE USE_YN='Y'
                   ORDER BY ZONE_ID"""
            )

        for row in rows:
            polygon = row.pop("POLYGON", None)
            row["polygon"] = json.loads(polygon) if polygon else []

            if with_schedules:
                row["schedules"] = self.schedules(row["ZONE_ID"])

        return rows

    def zone(self, zid):
        row = self.one(
            """SELECT * FROM TB_ZONE
               WHERE ZONE_ID=:1 AND USE_YN='Y'""",
            (zid,)
        )

        if row:
            polygon = row.pop("POLYGON", None)
            row["polygon"] = json.loads(polygon) if polygon else []

        return row

    def add_zone(self, camera_id, name, ztype, polygon):
        return self.ins(
            """INSERT INTO TB_ZONE
               (CAMERA_ID, ZONE_NAME, ZONE_TYPE, POLYGON)
               VALUES (:1, :2, :3, :4)""",
            (camera_id, name, ztype, json.dumps(polygon, ensure_ascii=False)),
            "ZONE_ID"
        )

    def update_zone(self, zid, name, ztype, polygon):
        return self.run(
            """UPDATE TB_ZONE
               SET ZONE_NAME=:1, ZONE_TYPE=:2, POLYGON=:3
               WHERE ZONE_ID=:4""",
            (name, ztype, json.dumps(polygon, ensure_ascii=False), zid)
        )

    def delete_zone(self, zid):
        return self.run(
            "UPDATE TB_ZONE SET USE_YN='N' WHERE ZONE_ID=:1",
            (zid,)
        )

    # -----------------------------
    # 스케줄
    # -----------------------------
    def schedules(self, zid):
        return self.q(
            """SELECT * FROM TB_ZONE_SCHEDULE
               WHERE ZONE_ID=:1 AND USE_YN='Y'
               ORDER BY SCHEDULE_ID""",
            (zid,)
        )

    def replace_schedules(self, zid, items):
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                "UPDATE TB_ZONE_SCHEDULE SET USE_YN='N' WHERE ZONE_ID=:1",
                (zid,)
            )

            for item in items:
                cursor.execute(
                    """INSERT INTO TB_ZONE_SCHEDULE
                       (ZONE_ID, START_TIME, END_TIME, GRACE_SEC)
                       VALUES (:1, :2, :3, :4)""",
                    (zid, item["start_time"], item["end_time"], item["grace_sec"])
                )

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cursor.close()

    # -----------------------------
    # 클래스와 조합 규칙
    # -----------------------------
    def classes(self):
        return self.q(
            """SELECT * FROM TB_OBJ_CLASS
               WHERE USE_YN='Y' ORDER BY CLASS_ID"""
        )

    def rules(self, only_active=False):
        sql = "SELECT * FROM TB_COMBO_RULE"

        if only_active:
            sql += " WHERE USE_YN='Y'"

        sql += " ORDER BY RULE_ID"
        return self.q(sql)

    def set_rule_use(self, rid, yn):
        return self.run(
            "UPDATE TB_COMBO_RULE SET USE_YN=:1 WHERE RULE_ID=:2",
            (yn, rid)
        )

    # -----------------------------
    # 담당자
    # -----------------------------
    def staff(self):
        return self.q(
            """SELECT * FROM TB_STAFF
               WHERE USE_YN='Y'
               ORDER BY ESCALATION_ORDER, STAFF_ID"""
        )

    def add_staff(self, name, role, order):
        return self.ins(
            """INSERT INTO TB_STAFF
               (STAFF_NAME, STAFF_ROLE, ESCALATION_ORDER)
               VALUES (:1, :2, :3)""",
            (name, role, order),
            "STAFF_ID"
        )

    # -----------------------------
    # 이벤트
    # -----------------------------
    def add_event(self, zone_id, class_id, track_id, first_seen,
                  dwell, level, conf, bbox, reason):
        return self.ins(
            """INSERT INTO TB_EVENT
               (ZONE_ID, CLASS_ID, TRACK_ID, FIRST_SEEN_AT,
                DWELL_SEC, LEVEL_CD, CONFIDENCE, BBOX, REASON)
               VALUES (:1, :2, :3, :4, :5, :6, :7, :8, :9)""",
            (
                zone_id, class_id, track_id, _to_datetime(first_seen),
                dwell, level, conf,
                json.dumps(bbox, ensure_ascii=False) if bbox is not None else None,
                reason
            ),
            "EVENT_ID"
        )

    def update_event_level(self, eid, level, dwell, reason):
        return self.run(
            """UPDATE TB_EVENT
               SET LEVEL_CD=:1, DWELL_SEC=:2, REASON=:3
               WHERE EVENT_ID=:4""",
            (level, dwell, reason, eid)
        )

    def event(self, eid):
        row = self.one(
            """SELECT e.*, z.ZONE_NAME, z.ZONE_TYPE, c.CLASS_NAME
               FROM TB_EVENT e
               JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID
               JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
               WHERE e.EVENT_ID=:1""",
            (eid,)
        )

        if row and row.get("BBOX"):
            row["BBOX"] = json.loads(row["BBOX"])

        return row

    def events(self, status=None, zone_id=None, level=None,
               since=None, until=None, limit=200):
        sql = """SELECT e.*, z.ZONE_NAME, c.CLASS_NAME
                 FROM TB_EVENT e
                 JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID
                 JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
                 WHERE 1=1"""

        args = []

        for col, value, op in (
            ("e.STATUS", status, "="),
            ("e.ZONE_ID", zone_id, "="),
            ("e.LEVEL_CD", level, "="),
            ("e.FIRST_SEEN_AT", since, ">="),
            ("e.FIRST_SEEN_AT", until, "<=")
        ):
            if value not in (None, ""):
                sql += f" AND {col}{op} :{len(args) + 1}"
                args.append(_to_datetime(value) if col == "e.FIRST_SEEN_AT" else value)

        sql += f" ORDER BY e.FIRST_SEEN_AT DESC FETCH FIRST {max(1, int(limit))} ROWS ONLY"

        rows = self.q(sql, args)

        for row in rows:
            if row.get("BBOX"):
                row["BBOX"] = json.loads(row["BBOX"])

        return rows

    def set_event_status(self, eid, status, closed_at=None, close_type=None):
        return self.run(
            """UPDATE TB_EVENT
               SET STATUS=:1,
                   CLOSED_AT=COALESCE(:2, CLOSED_AT),
                   CLOSE_TYPE=COALESCE(:3, CLOSE_TYPE)
               WHERE EVENT_ID=:4""",
            (status, _to_datetime(closed_at), close_type, eid)
        )

    def set_clip(self, eid, path):
        return self.run(
            "UPDATE TB_EVENT SET CLIP_PATH=:1 WHERE EVENT_ID=:2",
            (path, eid)
        )

    # -----------------------------
    # 알림
    # -----------------------------
    def add_alert(self, eid, staff_id, priority, sent_at, step):
        return self.ins(
            """INSERT INTO TB_ALERT
               (EVENT_ID, STAFF_ID, PRIORITY, SENT_AT, ESCALATION_STEP)
               VALUES (:1, :2, :3, :4, :5)""",
            (eid, staff_id, priority, _to_datetime(sent_at), step),
            "ALERT_ID"
        )

    def alerts(self, staff_id=None, unread=False, event_id=None, limit=200):
        sql = """SELECT a.*, e.ZONE_ID, e.CLASS_ID, e.LEVEL_CD, e.STATUS,
                        z.ZONE_NAME, c.CLASS_NAME, s.STAFF_NAME
                 FROM TB_ALERT a
                 JOIN TB_EVENT e ON e.EVENT_ID=a.EVENT_ID
                 JOIN TB_ZONE z ON z.ZONE_ID=e.ZONE_ID
                 JOIN TB_OBJ_CLASS c ON c.CLASS_ID=e.CLASS_ID
                 JOIN TB_STAFF s ON s.STAFF_ID=a.STAFF_ID
                 WHERE 1=1"""

        args = []

        if staff_id:
            args.append(staff_id)
            sql += f" AND a.STAFF_ID=:{len(args)}"

        if event_id:
            args.append(event_id)
            sql += f" AND a.EVENT_ID=:{len(args)}"

        if unread:
            sql += " AND a.READ_AT IS NULL"

        sql += f" ORDER BY a.PRIORITY, a.SENT_AT DESC FETCH FIRST {max(1, int(limit))} ROWS ONLY"

        return self.q(sql, args)

    def alert(self, aid):
        return self.one(
            "SELECT * FROM TB_ALERT WHERE ALERT_ID=:1",
            (aid,)
        )

    def mark_read(self, aid, at):
        return self.run(
            """UPDATE TB_ALERT
               SET READ_AT=COALESCE(READ_AT, :1)
               WHERE ALERT_ID=:2""",
            (_to_datetime(at), aid)
        )

    def mark_event_alerts_read(self, eid, at):
        return self.run(
            """UPDATE TB_ALERT
               SET READ_AT=COALESCE(READ_AT, :1)
               WHERE EVENT_ID=:2""",
            (_to_datetime(at), eid)
        )

    def set_event_alert_priority(self, eid, priority):
        return self.run(
            "UPDATE TB_ALERT SET PRIORITY=:1 WHERE EVENT_ID=:2",
            (priority, eid)
        )

    def pending_escalations(self):
        return self.q(
            """SELECT a.* FROM TB_ALERT a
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
    # 조치 및 피드백
    # -----------------------------
    def add_action(self, eid, staff_id, atype, at, memo=None):
        return self.ins(
            """INSERT INTO TB_ACTION
               (EVENT_ID, STAFF_ID, ACTION_TYPE, ACTION_AT, MEMO)
               VALUES (:1, :2, :3, :4, :5)""",
            (eid, staff_id, atype, _to_datetime(at), memo),
            "ACTION_ID"
        )

    def actions(self, eid):
        return self.q(
            """SELECT * FROM TB_ACTION
               WHERE EVENT_ID=:1
               ORDER BY ACTION_AT, ACTION_ID""",
            (eid,)
        )

    def add_feedback(self, eid, false_alarm, at):
        return self.ins(
            """INSERT INTO TB_FEEDBACK
               (EVENT_ID, FALSE_ALARM_YN, FEEDBACK_AT)
               VALUES (:1, :2, :3)""",
            (eid, "Y" if false_alarm else "N", _to_datetime(at)),
            "FEEDBACK_ID"
        )

    # -----------------------------
    # 구역별 통계
    # -----------------------------
    def zone_counts(self, since=None, until=None):
        sql = """SELECT z.ZONE_ID, z.ZONE_NAME,
                        COUNT(e.EVENT_ID) AS EVENT_CNT,
                        SUM(CASE WHEN e.STATUS='OPEN' THEN 1 ELSE 0 END) AS OPEN_CNT
                 FROM TB_ZONE z
                 LEFT JOIN TB_EVENT e ON e.ZONE_ID=z.ZONE_ID"""

        args = []

        if since:
            args.append(_to_datetime(since))
            sql += f" AND e.FIRST_SEEN_AT >= :{len(args)}"

        if until:
            args.append(_to_datetime(until))
            sql += f" AND e.FIRST_SEEN_AT <= :{len(args)}"

        sql += """ WHERE z.USE_YN='Y'
                   GROUP BY z.ZONE_ID, z.ZONE_NAME
                   ORDER BY z.ZONE_ID"""

        return self.q(sql, args)
