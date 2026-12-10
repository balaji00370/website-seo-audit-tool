import os
import tempfile
from pathlib import Path

# Tests use a throwaway SQLite database. This must be set before `app` is imported.
_db_file = Path(tempfile.gettempdir()) / f"seo_audit_test_{os.getpid()}.db"
_db_file.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_db_file.as_posix()}"
os.environ["CRAWL_DELAY_MS"] = "0"
os.environ["SMTP_HOST"] = ""  # never send real email from tests
