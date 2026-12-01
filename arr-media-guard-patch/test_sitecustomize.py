"""Self-check for sitecustomize.py: `python3 test_sitecustomize.py` prints ok."""
import importlib.util
import os
import signal
import subprocess
import sys

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sitecustomize.py")
spec = importlib.util.spec_from_file_location("amg_patch", path)
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)


def denied(*_):
    raise PermissionError(13, "Permission denied")


assert patch.swallow_eperm(denied)(1, signal.SIGKILL) is None

# The signal-0 existence check must still report the error.
original_kill = patch._kill
patch._kill = denied
try:
    try:
        os.kill(1, 0)
    except PermissionError:
        pass
    else:
        raise AssertionError("signal 0 must surface PermissionError")
finally:
    patch._kill = original_kill

gone = subprocess.Popen([sys.executable, "-c", "pass"])
gone.wait()
gone.kill()

live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
live.kill()
live.wait()

group = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True
)
os.killpg(group.pid, signal.SIGKILL)
group.wait()

print("ok")
