"""Local HTTP transport for the same SimHub session as GitHub Pages."""
import argparse
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from web_sim import Demo

WEB = Path(__file__).resolve().parent / "web"
MIME = {".json": "application/json", ".bin": "application/octet-stream",
        ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
        ".txt": "text/plain; charset=utf-8"}
FILES = {"/" + p.relative_to(WEB).as_posix(): p for p in WEB.rglob("*") if p.suffix in MIME}
FILES["/"] = WEB / "index.html"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, data, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in FILES:
            file = FILES[path]
            self.respond(file.read_bytes(), MIME[file.suffix])
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get("X-ORCA") != "demo" or not self.path.startswith("/api/"):
            self.send_error(403)
            return
        try:
            _, _, action, value = self.path.split("/")
            with self.server.lock:
                data = self.server.demo.dispatch(action, int(value))
        except ValueError:
            self.send_error(400)
            return
        self.respond(data.encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="HTTP port (default: choose a free port)")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.demo = Demo()
        server.lock = threading.Lock()
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"ORCA SimHub demo  {url}  (Ctrl+C to stop)", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
