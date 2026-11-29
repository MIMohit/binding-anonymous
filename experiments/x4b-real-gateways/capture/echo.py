"""Tiny HTTP echo used only to CAPTURE the exact request body a gateway forwards upstream.
Stands in for `edge` in a throwaway capture run; writes '<<<BODY>>>' + raw body to stdout and
returns 200. Not part of the measured topology."""
import socketserver, sys

class H(socketserver.BaseRequestHandler):
    def handle(self):
        s = self.request; s.settimeout(5); buf = b""
        while b"\r\n\r\n" not in buf:
            c = s.recv(65536)
            if not c: return
            buf += c
        head, _, rest = buf.partition(b"\r\n\r\n")
        n = 0
        for l in head.decode("latin-1").split("\r\n"):
            if l.lower().startswith("content-length:"):
                n = int(l.split(":", 1)[1].strip())
        body = rest
        while len(body) < n:
            c = s.recv(65536)
            if not c: break
            body += c
        sys.stdout.write("<<<HEAD>>>\n" + head.decode("latin-1") + "\n<<<BODY>>>\n" + body.decode("utf-8", "replace") + "\n<<<END>>>\n")
        sys.stdout.flush()
        s.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")

class Srv(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
if __name__ == "__main__":
    Srv(("0.0.0.0", 8000), H).serve_forever()
