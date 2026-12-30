"""Windowed entry point for the bundled local planner. No shell or pip at runtime."""

import http.client
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

VERSION = "0.17.1"
HOST, PORT = "127.0.0.1", 8765
URL = f"http://{HOST}:{PORT}"


def existing_planner():
    """Recognize the app without sending any browser cookies or reading a profile."""
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        conn = http.client.HTTPConnection(HOST, PORT, timeout=0.5)
        try:
            conn.request("GET", "/")
            reply = conn.getresponse()
            html = reply.read(8192)
            if not (
                reply.status == 200
                and b"<title>Nortivation" in html
                and b'src="/app.js"' in html
            ):
                return False
            kind = reply.getheader("X-Nortivation-Launch")
            return kind if kind in ("desktop", "source") else "unknown"
        except (OSError, http.client.HTTPException):
            time.sleep(0.15)
        finally:
            conn.close()
    return False


def show_error(message):
    from tkinter import Tk, messagebox

    root = Tk()
    root.withdraw()
    messagebox.showerror("Nortivation", message, parent=root)
    root.destroy()


def reopen_planner(kind):
    if kind != "desktop":
        from tkinter import Tk, messagebox

        root = Tk()
        root.withdraw()
        messagebox.showinfo(
            "Nortivation is already running",
            (
                "The source server is using port 8765. Stop it with Control+C in its terminal, or stop its login job."
                if kind == "source"
                else "An earlier Nortivation is using port 8765. Choose Quit in its window or stop the source server with Control+C."
            )
            + "\n\nThis opens that session. To use the installed settings, exit the previous server and reopen Nortivation.",
            parent=root,
        )
        root.destroy()
    webbrowser.open(URL)


def serve(sock, probe):
    # store loads the per-user .env before choosing a database. A frozen
    # build never reads configuration from the bundle or working directory.
    import uvicorn

    from nortivation import connections as conn
    from nortivation import floating
    from nortivation.app import app
    from nortivation.store import db

    # A ZIP user may have configured a special campus or a feed in the project.
    # Do not let a first desktop launch silently clear their cached assignments.
    with db() as state:
        saved_feed = state.get("calendarUrl")
        saved_host = state["auth"].get("canvas", {}).get("host", conn.CANVAS)
        if (
            (state["baseline"] and state["baseline"] != conn.source_id(state))
            or saved_host != conn.CANVAS
            or state.get("calendarLink", {}).get("host", conn.CANVAS) != conn.CANVAS
            or (saved_feed and not saved_feed.startswith(conn.CANVAS + "/"))
        ):
            raise ValueError(
                "Your previous planner used a different school or feed. "
                "Check the school or feed setting in ~/.nortivation/.env "
                "and reopen Nortivation. Do not copy tokens. Your saved work is unchanged."
            )
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=HOST,
            port=PORT,
            log_config=None,
            access_log=False,
            proxy_headers=False,
            workers=1,
            loop="asyncio",
            http="h11",
            ws="none",
            lifespan="on",
            timeout_graceful_shutdown=8,
        )
    )
    worker = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    worker.start()
    try:
        deadline = time.monotonic() + 40
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("The local planner did not start.")
        if (
            probe
            and sys.platform not in ("darwin", "win32")
            and not os.getenv("DISPLAY")
        ):
            # Headless Linux is only a local check of the frozen server.
            (probe / "ready").write_text("v" + VERSION, encoding="ascii")
            while worker.is_alive() and not (probe / "stop").exists():
                time.sleep(0.1)
        else:
            controller(worker, probe)
    finally:
        floating.shutdown()
        server.should_exit = True
        worker.join(15)


def controller(worker, probe):
    import tkinter as tk
    from tkinter import ttk

    from desktop.floating_window import FloatingTimer
    from nortivation import floating, mail_picker, releases, store

    root = tk.Tk()
    root.title("Nortivation")
    root.resizable(False, False)
    if probe:
        root.withdraw()
    root.configure(background="#f6f8fc")
    logo = tk.PhotoImage(file=str(Path(__file__).with_name("desktop-icon.png")))
    if sys.platform != "darwin":
        root.iconphoto(True, logo)
    header = tk.Frame(root, bg="#142845", padx=24, pady=19)
    header.pack(fill="x")
    tk.Label(header, image=logo, bg="#142845").pack(side="left")
    tk.Label(
        header,
        text="Nortivation",
        fg="white",
        bg="#142845",
        font=("Helvetica", 18, "bold"),
        padx=12,
    ).pack(side="left")
    tk.Label(header, text=f"v{VERSION}", fg="#c2d5ef", bg="#142845").pack(side="right")
    body = tk.Frame(root, bg="#f6f8fc", padx=24, pady=20)
    body.pack(fill="both")
    tk.Label(
        body,
        text="Your planner is running",
        bg="#f6f8fc",
        fg="#152844",
        font=("Helvetica", 15, "bold"),
    ).pack(anchor="w")
    field = tk.Entry(
        body,
        width=36,
        relief="flat",
        bd=0,
        highlightthickness=0,
        fg="#2354be",
        readonlybackground="#f6f8fc",
        font=("Helvetica", 12),
    )
    field.insert(0, URL)
    field.configure(state="readonly")
    field.pack(fill="x", pady=(5, 12))
    tk.Label(
        body,
        text="Minimize this window to keep reminders on.\nQuit to stop syncing and reminders.",
        fg="#475974",
        bg="#f6f8fc",
        justify="left",
        font=("Helvetica", 11),
    ).pack(anchor="w", pady=(0, 18))

    def open_planner():
        if not probe:
            webbrowser.open(URL)

    timer = FloatingTimer(root, floating, store.HOME, open_planner)
    floating.enable_native()

    controls = tk.Frame(body, bg="#f6f8fc")
    controls.pack(fill="x")
    ttk.Button(
        controls, text="Open planner", command=open_planner, default="active"
    ).pack(side="left")

    def quit_planner():
        if releases.public()["status"] not in ("downloading", "installing"):
            timer.close()
            root.destroy()
        else:
            root.title("Nortivation · Please wait for the update")

    ttk.Button(controls, text="Quit", command=quit_planner).pack(side="right")
    root.protocol("WM_DELETE_WINDOW", quit_planner)
    root.bind("<Return>", lambda _: open_planner())
    if sys.platform == "darwin":
        root.createcommand("tk::mac::Quit", quit_planner)
        root.createcommand("tk::mac::ReopenApplication", root.deiconify)

    def poll():
        if (
            releases.shutdown.is_set()
            or not worker.is_alive()
            or (probe and (probe / "stop").exists())
        ):
            timer.close()
            root.destroy()
        else:
            timer.poll()
            if probe and timer.window and timer.window.winfo_viewable():
                # A probe runs only in the marked, temporary installer test profile.
                # Report readiness from Tk itself, without any user data.
                mode = "compact" if timer.snapshot["prefs"]["compact"] else "full"
                (probe / f"timer-{mode}").touch(exist_ok=True)
            if not probe:
                mail_picker.poll(root)
            root.after(200, poll)

    if probe:
        root.after_idle(
            lambda: (probe / "ready").write_text("v" + VERSION, encoding="ascii")
        )
    else:
        releases.configure()
        root.after(100, open_planner)
    root.after(200, poll)
    root.mainloop()
    if not worker.is_alive():
        raise RuntimeError("The local server stopped unexpectedly.")


def check_mail_runtime(probe):
    """Only in a marked disposable installation. No sign-in or Keychain access."""
    import ssl
    from tkinter import filedialog

    import certifi
    import msal

    from nortivation import calendar_assist, flow_assist

    flow_assist.check_runtime()
    calendar_assist.check_runtime()

    if not callable(filedialog.askdirectory):
        raise RuntimeError("The native folder dialog is missing")
    if not ssl.create_default_context(cafile=certifi.where()).get_ca_certs():
        raise RuntimeError("Missing certificate authorities")
    if not callable(msal.PublicClientApplication.acquire_token_interactive):
        raise RuntimeError("MSAL desktop sign-in is missing")
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        if not callable(Keyring.set_password):
            raise RuntimeError("Missing Mac secure storage")
    elif sys.platform == "win32":
        from nortivation.mail_vault import dpapi

        file = probe / "synthetic.dpapi"
        cache = dpapi(file)
        cache.save("synthetic test payload")
        if (
            cache.load() != "synthetic test payload"
            or b"synthetic" in file.read_bytes()
        ):
            raise RuntimeError("Secure storage check failed")
        file.unlink()


def main():
    if os.name == "posix":
        os.umask(0o077)
    # PyInstaller's windowed bootloader can leave these unset.
    for stream in ("stdout", "stderr"):
        if getattr(sys, stream) is None:
            setattr(sys, stream, open(os.devnull, "w", encoding="utf-8"))
    probe = None
    if sys.argv[1:] == ["--smoke-test"]:
        probe = Path(os.environ["NORTIVATION_HOME"]).resolve()
        if not (probe / "isolated-test").is_file():
            return 2
    try:
        from nortivation import releases

        if sys.argv[1:2] == ["--finish-update"]:
            releases.finish(*sys.argv[2:])
            return 0
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((HOST, PORT))
                sock.listen(128)
            except OSError:
                previous = existing_planner()
                if previous:
                    if not probe:
                        reopen_planner(previous)
                    return 0
                raise RuntimeError(
                    f"Another program is using port {PORT}. Close it and reopen Nortivation."
                ) from None
            if probe:
                check_mail_runtime(probe)
            serve(sock, probe)
        if releases.shutdown.is_set():
            from nortivation.store import HOME

            releases.handoff(HOME)
    except Exception as exc:
        if probe:
            (probe / "error").write_text(
                f"{type(exc).__name__}: {exc}", encoding="utf-8"
            )
        else:
            message = "Check your local data folder and reopen Nortivation."
            if isinstance(exc, RuntimeError) or str(exc).startswith(
                "Your previous planner"
            ):
                message = str(exc)
            show_error(f"{message}\n\nDetails: {type(exc).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
