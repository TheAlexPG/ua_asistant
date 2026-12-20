"""VOX desktop shell: starts the backend in a thread and opens a
native window (pywebview / WebView2) on the UI. Fallback: browser."""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.setdefault("PYTHONUTF8", "1")


def main() -> None:
    import uvicorn
    from vox.config import load_config
    from vox.server import create_app

    cfg = load_config()
    app = create_app(cfg)
    server = uvicorn.Server(uvicorn.Config(
        app, host=cfg["server"]["host"], port=cfg["server"]["port"],
        log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()

    import time
    for _ in range(60):  # wait for first boot (llama-server load)
        try:
            import urllib.request
            urllib.request.urlopen(f"http://{cfg['server']['host']}:{cfg['server']['port']}/api/status", timeout=2)
            break
        except Exception:
            time.sleep(1)

    try:
        import webview
        webview.create_window("VOX", f"http://{cfg['server']['host']}:{cfg['server']['port']}/",
                              width=1280, height=860, min_size=(900, 600))
        webview.start()
    except Exception as exc:
        print(f"pywebview unavailable ({exc!r}) — opening browser instead")
        import webbrowser
        webbrowser.open(f"http://{cfg['server']['host']}:{cfg['server']['port']}/")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    server.should_exit = True


if __name__ == "__main__":
    main()
