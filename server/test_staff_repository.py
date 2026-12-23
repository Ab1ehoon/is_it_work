
"""Oracle 연결 전 로그인 테스트용 직원 저장소."""

from werkzeug.security import generate_password_hash


class TestStaffRepository:
    def __init__(self):
        self.staff = {
            "test01": {
                "STAFF_ID": 1,
                "STAFF_NAME": "테스트 직원",
                "STAFF_ROLE": "NURSE",
                "USE_YN": "Y",
                "PASSWORD_HASH": generate_password_hash("Test1234!"),
            }
        }

    def find_by_login_id(self, login_id):
        return self.staff.get(login_id)
