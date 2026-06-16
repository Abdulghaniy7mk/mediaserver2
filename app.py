"""
app.py - Entry point for the media server.
Starts the HTTP server, initialises the database, ensures an admin account.
Pure stdlib only.
"""

import http.server
import socketserver
import urllib.parse
import threading
import sys
import os

import database as db
import auth
import routes
import security

PORT    = int(os.environ.get("PORT", 8080))
HOST    = os.environ.get("HOST", "0.0.0.0")


class MediaHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_response(self, code, message=None):
        self._status_code = code
        super().send_response(code, message)

    # ------------------------------------------------------------------ #
    def _parse_path(self):
        parsed = urllib.parse.urlparse(self.path)
        path   = urllib.parse.unquote(parsed.path)
        qs     = urllib.parse.parse_qs(parsed.query)
        qs     = {k: v[0] for k, v in qs.items()}
        return path, qs

    def do_GET(self):
        self._status_code = 200
        path, qs = self._parse_path()
        user     = auth.get_user_from_request(self)
        try:
            routes.dispatch_get(self, path, qs, user)
        except BrokenPipeError:
            pass
        except Exception as exc:
            security.log_error(f"GET {path}: {exc}")
            self._status_code = 500
            try:
                self.send_response(500)
                self.end_headers()
            except Exception:
                pass
        finally:
            security.log_request(self.command, self.path, self._status_code, self.client_address[0])

    def do_POST(self):
        self._status_code = 200
        path, qs = self._parse_path()
        user     = auth.get_user_from_request(self)
        try:
            routes.dispatch_post(self, path, qs, user)
        except BrokenPipeError:
            pass
        except Exception as exc:
            security.log_error(f"POST {path}: {exc}")
            self._status_code = 500
            try:
                self.send_response(500)
                self.end_headers()
            except Exception:
                pass
        finally:
            security.log_request(self.command, self.path, self._status_code, self.client_address[0])

    def do_HEAD(self):
        self.do_GET()


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    print("=" * 56)
    print("  🎬  Media Server  —  pure Python stdlib")
    print("=" * 56)

    # Init DB
    db.init_db()

    # Ensure at least one admin account exists
    if db.user_count() == 0:
        print("\n  No users found.")
        print("  Open http://localhost:{PORT}/setup to create your account.\n")
    else:
        auth.ensure_admin_exists()

    server = ThreadedHTTPServer((HOST, PORT), MediaHandler)
    print(f"  Listening on  http://{HOST}:{PORT}")
    print(f"  Local access: http://localhost:{PORT}")
    print("  Press Ctrl+C to stop.\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Shutting down…")
        server.shutdown()


if __name__ == "__main__":
    main()
