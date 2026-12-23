import os

from app import create_app
from oracle_store import OracleRepo

app = create_app(
    repo_factory=lambda: OracleRepo()
)

if __name__ == "__main__":
    app.run(
        host=os.environ.get("AOD_HOST", "127.0.0.1"),
        port=int(os.environ.get("AOD_PORT", "5000")),
        debug=False
    )