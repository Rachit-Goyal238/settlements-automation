import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Ensure backend directory is importable when running frozen or unfrozen
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    sys.path.insert(0, str(Path(sys._MEIPASS) / "backend"))
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import app as backend_app


def _find_free_port(preferred: int = 5001) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def _open_browser(url: str):
    time.sleep(1.2)
    try:
        webbrowser.open(url)
    except Exception:
        pass


if __name__ == "__main__":
    port = _find_free_port(5001)
    url = f"http://127.0.0.1:{port}"
    print("=" * 60)
    print("  Settlements Automation — Local Desktop Engine")
    print(f"  Running on: {url}")
    print("  100% offline • Uses your PC's full CPU & RAM")
    print("  Close this window to stop the application.")
    print("=" * 60)

    threading.Thread(target=_open_browser, args=(url,), daemon=True).start()
    backend_app.app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
