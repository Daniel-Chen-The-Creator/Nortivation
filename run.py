"""Start the private local site and open it once the listener is ready."""

import os
import socket
import sys
import threading
import webbrowser

import uvicorn

from desktop.launcher import HOST, PORT, existing_planner

URL = "http://127.0.0.1:8765"


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if (
            self.started
            and sys.stdout.isatty()
            and not os.getenv(
                "NORTIVATION_NO_BROWSER", os.getenv("NORTHWEEK_NO_BROWSER")
            )
        ):
            threading.Thread(target=webbrowser.open, args=(URL,), daemon=True).start()


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    print("Nortivation → " + URL, flush=True)
    print("Keep this window open for reminders. Press Ctrl+C to stop.", flush=True)
    # Reserve the listener before starting any application workers.
    with socket.socket() as sock:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, PORT))
            sock.listen(128)
        except OSError:
            kind = existing_planner()
            message = {
                "source": "Stop the running source server with Control+C or stop its login job.",
                "desktop": "Choose Quit in the running Nortivation desktop window.",
                "unknown": "Quit the previous Nortivation app or stop its source server.",
            }.get(kind, "Check which program is using port 8765.")
            raise SystemExit("Nortivation could not start. " + message) from None
        server = LocalServer(
            uvicorn.Config(
                "nortivation.app:app",
                host=HOST,
                port=PORT,
                access_log=False,
                proxy_headers=False,
            )
        )
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            # Uvicorn replays Ctrl+C after shutting down its workers and listener.
            pass
        if not server.started:
            raise SystemExit("Nortivation could not start.")
