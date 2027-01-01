"""Start the app on this computer and open it in the browser."""
import argparse
import threading
import time
import urllib.request
import webbrowser

import uvicorn


def open_when_ready(url: str) -> None:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"{url}/healthz", timeout=1)
            webbrowser.open(url)
            return
        except OSError:
            time.sleep(0.2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--reload", action="store_true", help="restart when the code changes")
    args = parser.parse_args()
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(f"http://localhost:{args.port}",), daemon=True).start()
    uvicorn.run("app.main:app", app_dir="backend", host="127.0.0.1", port=args.port, reload=args.reload,
                ws_per_message_deflate=False)
