"""Desktop application launcher using PyWebView."""

import sys
import threading
import time

import webview

from living_storyworld.server import HOST, Server, listen
from living_storyworld.settings import CONFIG_PATH


def start_server(port: int = 8001) -> tuple[Server, str]:
    """Run the web app in a thread. Returns the server and its address."""
    try:
        listener = listen(port)
    except OSError:
        listener = listen(0)  # Any free port
    started = threading.Event()
    server = Server(started.set, log_level="warning")
    threading.Thread(target=server.run, args=([listener],), daemon=True).start()
    if not started.wait(30):
        raise RuntimeError("The server did not start within 30 seconds")
    return server, f"http://{HOST}:{listener.getsockname()[1]}"


def is_writing() -> bool:
    """Whether a chapter would be lost if the app closed now. Its picture can still be drawn later."""
    from living_storyworld.api.chapters import active_jobs

    return any(job.finished_at is None and job.latest["stage"] != "image" for job in list(active_jobs.values()))


def launch_desktop(port: int = 8001):
    """Launch the desktop application with PyWebView."""
    print("Starting Living Storyworld desktop app...")
    print(f"Platform: {sys.platform}")

    # Start FastAPI server in background
    try:
        server, url = start_server(port)
        print(f"Server started on {url}")
    except Exception as e:
        print(f"ERROR: Failed to start server: {e}")
        if sys.platform == "win32":
            input("Press Enter to exit...")
        sys.exit(1)

    # Create and start the webview window
    try:
        print("Initializing window...")
        # Shows a save dialog for exported books.
        webview.settings["ALLOW_DOWNLOADS"] = True
        window = webview.create_window(
            "Living Storyworld",
            url,
            width=1280,
            height=1000,
            resizable=True,
            min_size=(800, 600),
            localization={"global.quitConfirmation": "A chapter is still being written. Close the app and lose it?"},
        )

        def closing():
            # The window asks after this if confirm_close is set.
            window.confirm_close = is_writing()

        window.events.closing += closing
        print("Starting webview...")

        # Without a folder of its own, the window forgets the reader's choices when it closes.
        webview.start(
            gui="edgechromium" if sys.platform == "win32" else None,
            private_mode=False,
            storage_path=str(CONFIG_PATH.parent / "window"),
        )

    except Exception as e:
        print(f"ERROR: Failed to start webview: {e}")
        print(f"Error type: {type(e).__name__}")

        if sys.platform == "win32":
            # On Windows, show full traceback for debugging
            import traceback

            traceback.print_exc()

        print("\n" + "=" * 50)
        print("Fallback: Opening in browser instead...")
        if sys.platform == "linux":
            print("(Linux desktop mode requires GTK - using browser)")
        print("=" * 50)

        import webbrowser

        time.sleep(1)
        webbrowser.open(url)
        print(f"Browser opened to {url}")
        print("\nServer is running. Press Ctrl+C to stop.")

        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nShutting down...")
    finally:
        # Cleanup
        if hasattr(server, "should_exit"):
            server.should_exit = True

    sys.exit(0)


if __name__ == "__main__":
    launch_desktop()
