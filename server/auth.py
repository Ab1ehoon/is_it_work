
"""직원 인증 기능. DB 저장소와 인증 로직을 분리한다."""

from werkzeug.security import check_password_hash


class AuthService:
    """직원 저장소를 전달받아 로그인 인증을 처리한다."""

    def __init__(self, staff_repository):
        self.staff_repository = staff_repository

    def authenticate(self, login_id, password):
        if not login_id or not password:
            return None

        staff = self.staff_repository.find_by_login_id(
            login_id.strip()
        )

        if not staff:
            return None

        if staff.get("USE_YN") != "Y":
            return None

        password_hash = staff.get("PASSWORD_HASH")

        if not password_hash:
            return None

        if not check_password_hash(password_hash, password):
            return None

        return {
            "STAFF_ID": staff["STAFF_ID"],
            "STAFF_NAME": staff["STAFF_NAME"],
            "STAFF_ROLE": staff["STAFF_ROLE"],
        }
