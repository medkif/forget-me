"""
Streaming forwarder that sits in front of the app container. Standard library only.

It forwards each request to the app and streams the bytes both ways. A request
body is never buffered in memory or on disk, and this file contains no file
writing, so an upload cannot be copied to a temp file here. Nothing is logged.

Run as a script (the proxy container does this, with no other project code):
    python3 proxy.py --listen 0.0.0.0:8080 --upstream app:8080
"""

import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHUNK = 64 * 1024
HOP_BY_HOP = {"connection", "keep-alive", "proxy-connection", "te", "trailer", "upgrade",
              "transfer-encoding", "proxy-authorization", "proxy-authenticate"}


class ClientGone(Exception):
    """The browser closed the connection before sending the whole body."""


class ProxyHandler(BaseHTTPRequestHandler):
    server_version = "forget-me-proxy"
    sys_version = ""
    protocol_version = "HTTP/1.0"   # one request per connection: nothing to keep alive

    def log_message(self, fmt, *args):
        pass  # no logging: paths and headers are personal

    def do_GET(self):
        self._forward()

    def do_PUT(self):
        self._forward()

    def do_POST(self):
        self._forward()

    def _fail(self, status, message):
        data = message.encode("utf-8")
        self.send_response_only(status, message)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _forward(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            return self._fail(411, "Content-Length is required")
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._fail(400, "Bad Content-Length")
        if remaining < 0:
            return self._fail(400, "Bad Content-Length")

        upstream = http.client.HTTPConnection(self.server.upstream_host, self.server.upstream_port,
                                              timeout=self.server.upstream_timeout)
        try:
            upstream.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
            for name, value in self.headers.items():
                if name.lower() in HOP_BY_HOP or name.lower() == "host":
                    continue
                upstream.putheader(name, value)
            # Host is passed on unchanged: the app checks it, and it must be the address the browser used.
            upstream.putheader("Host", self.headers.get("Host", ""))
            upstream.putheader("Connection", "close")
            upstream.endheaders()
            self._copy_body(upstream, remaining)
            response = upstream.getresponse()
        except ClientGone:
            # Nobody is left to answer. Closing upstream tells the app the upload is incomplete.
            upstream.close()
            return
        except (OSError, http.client.HTTPException):
            upstream.close()
            return self._fail(502, "The app is not reachable")

        try:
            self.send_response_only(response.status, response.reason)
            for name, value in response.getheaders():
                if name.lower() not in HOP_BY_HOP:
                    self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                data = response.read(CHUNK)
                if not data:
                    break
                self.wfile.write(data)
        except OSError:
            pass                # the browser went away mid-download
        finally:
            upstream.close()

    def _copy_body(self, upstream, remaining):
        while remaining > 0:
            chunk = self.rfile.read(min(CHUNK, remaining))
            if not chunk:
                upstream.close()
                raise ClientGone()
            try:
                upstream.send(chunk)
            except OSError:
                break           # the app answered early (for example, refused the Host); read its reply below
            remaining -= len(chunk)


class ProxyServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, listen, upstream, upstream_timeout=300):
        host, port = upstream.rsplit(":", 1)
        self.upstream_host = host
        self.upstream_port = int(port)
        self.upstream_timeout = upstream_timeout
        super().__init__(listen, ProxyHandler)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Streaming proxy in front of the Forget Me app.")
    ap.add_argument("--listen", default="0.0.0.0:8080", help="host:port to accept browser connections on")
    ap.add_argument("--upstream", default="app:8080", help="host:port of the app")
    args = ap.parse_args(argv)
    host, port = args.listen.rsplit(":", 1)
    server = ProxyServer((host, int(port)), args.upstream)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
