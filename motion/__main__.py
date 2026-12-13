"""Launch the application on the loopback interface."""

import argparse
import socket
import webbrowser
from threading import Timer

import uvicorn

from .server import app


def main():
    parser = argparse.ArgumentParser(description="FPGA Motion Analyzer")
    parser.add_argument("--port", type=int, default=0, help="Yerel port (0 otomatik seçer)")
    parser.add_argument("--no-browser", action="store_true", help="Tarayıcı açma")
    args = parser.parse_args()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", args.port))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/"
        print(f"MotionLab  {url}    Kapatmak için Ctrl+C", flush=True)
        if not args.no_browser:
            Timer(0.5, webbrowser.open, args=[url]).start()
        try:
            uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[listener])
        except KeyboardInterrupt:
            # Uvicorn re-raises SIGINT after completing the shutdown hooks.
            # A normal Ctrl+C must not trigger the Windows installation error.
            return


if __name__ == "__main__":
    main()
