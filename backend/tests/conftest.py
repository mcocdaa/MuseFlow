import os
import shutil
import tempfile

# Isolate pytest runs completely from host developer .env, live NAS mounts, and production DB.
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="museflow_pytest_data_")
os.environ["MUSEFLOW_SKIP_DOTENV"] = "1"
os.environ["MUSEFLOW_DATA_DIR"] = _TEST_DATA_DIR
os.environ["MUSEFLOW_NAS_MOUNT"] = os.path.join(_TEST_DATA_DIR, "offline_nas_mock")
os.environ["MUSEFLOW_NAS_HOST"] = ""
os.environ["MUSEFLOW_MEDIA_ROOTS"] = ""
os.environ["MUSEFLOW_USER_RULES"] = os.path.join(_TEST_DATA_DIR, "nonexistent_rules.json")

from app.core.db import init_db  # noqa: E402
import app.models.entities  # noqa: F401, E402

init_db()


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TEST_DATA_DIR, ignore_errors=True)
