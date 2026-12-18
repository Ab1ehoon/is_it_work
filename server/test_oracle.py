
import oracledb
import getpass

# Oracle 접속 정보
USER = "C##LG_DB"
PASSWORD = getpass.getpass("Oracle 비밀번호 입력: ")

HOST = "localhost"
PORT = 1521
SID = "xe"

connection = None
cursor = None

try:
    # Oracle 데이터베이스 연결
    connection = oracledb.connect(
        user=USER,
        password=PASSWORD,
        dsn=oracledb.makedsn(HOST, PORT, sid=SID)
    )

    print("Oracle 데이터베이스 연결 성공!")

    # Oracle 연결 테스트
    cursor = connection.cursor()
    cursor.execute("SELECT SYSDATE FROM DUAL")

    result = cursor.fetchone()
    print("현재 Oracle 시간:", result[0])

except Exception as e:
    print("Oracle 연결 실패:", e)

finally:
    if cursor:
        cursor.close()

    if connection:
        connection.close()
