"""VOX desktop shell — a normal Windows app window.

Starts the backend in a thread, opens a native pywebview (WebView2)
window on the UI, and shuts the whole stack down (llama-server,
capturer, clients) when the window closes or the user clicks «Вийти».

Launch:  VOX.bat   (or .venv\\Scripts\\python.exe scripts\\desktop.py)
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "8")


def main() -> None:
    import uvicorn
    from vox.config import load_config
    from vox.server import create_app

    cfg = load_config()
    app = create_app(cfg)
    server = uvicorn.Server(uvicorn.Config(
        app, host=cfg["server"]["host"], port=cfg["server"]["port"],
        log_level="warning"))
    app.state.server = server  # enables POST /api/shutdown
    threading.Thread(target=server.run, daemon=True).start()

    url = f"http://{cfg['server']['host']}:{cfg['server']['port']}/"
    for _ in range(90):  # backend boots llama-server + warms TTS (~30 s)
        try:
            import urllib.request
            urllib.request.urlopen(url + "api/status", timeout=2)
            break
        except Exception:
            time.sleep(1)

    try:
        import webview
        window = webview.create_window(
            "VOX", url, width=1280, height=860, min_size=(920, 600))
        webview.start()
    except Exception as exc:
        print(f"pywebview unavailable ({exc!r}) — opening browser instead")
        import webbrowser
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
        print("VOX closing…")


if __name__ == "__main__":
    main()
