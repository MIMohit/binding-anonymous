#!/usr/bin/env python3
"""X5 byte-echo upstream.

A tiny raw-socket HTTP/1.1 server that, for any request, reads the exact request
body it receives and replies with JSON reporting:
  - entity_sha256 / entity_len: sha256 + length of the ENTITY body (dechunked if
    Transfer-Encoding: chunked, otherwise exactly Content-Length bytes). This is
    what a body digest (g4) would be computed over.
  - transfer_encoding / content_length / content_encoding: the framing/encoding
    headers as received, so transfer-level vs entity-level changes are visible.
  - headers: every request header received (lower-cased name -> value), so added
    or rewritten fields show up.

Deliberately NOT built on http.server: BaseHTTPRequestHandler hides the raw body
framing. We parse the request line, headers, and body off the socket ourselves so
the bytes we hash are exactly what crossed the wire into this process.

Listens on 0.0.0.0:8080. Stdlib only.
"""
import hashlib
import json
import socket
import threading


def recv_until(sock, marker, buf):
    while marker not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buf += chunk
    return buf


def read_exact(sock, n, buf):
    while len(buf) < n:
        chunk = sock.recv(min(65536, n - len(buf)))
        if not chunk:
            break
        buf += chunk
    return buf[:n], buf[n:]


def read_chunked(sock, buf):
    """Decode a chunked body off the socket; return (entity_bytes, leftover)."""
    body = b""
    while True:
        buf = recv_until(sock, b"\r\n", buf)
        line, _, buf = buf.partition(b"\r\n")
        size = int(line.split(b";", 1)[0].strip() or b"0", 16)
        if size == 0:
            # consume trailing CRLF (and any trailers up to blank line)
            buf = recv_until(sock, b"\r\n", buf)
            _, _, buf = buf.partition(b"\r\n")
            break
        data, buf = read_exact(sock, size + 2, buf)  # +2 for CRLF after chunk
        body += data[:size]
    return body, buf


def handle(conn):
    try:
        conn.settimeout(10)
        buf = recv_until(conn, b"\r\n\r\n", b"")
        head, _, buf = buf.partition(b"\r\n\r\n")
        lines = head.split(b"\r\n")
        request_line = lines[0].decode("latin1", "replace")
        headers = {}
        for ln in lines[1:]:
            if b":" in ln:
                k, _, v = ln.partition(b":")
                headers[k.decode("latin1").strip().lower()] = v.decode("latin1").strip()

        te = headers.get("transfer-encoding", "")
        if "chunked" in te.lower():
            body, buf = read_chunked(conn, buf)
        elif "content-length" in headers:
            body, buf = read_exact(conn, int(headers["content-length"]), buf)
        else:
            body = b""

        out = {
            "request_line": request_line,
            "entity_len": len(body),
            "entity_sha256": hashlib.sha256(body).hexdigest(),
            "transfer_encoding": te,
            "content_length": headers.get("content-length", ""),
            "content_encoding": headers.get("content-encoding", ""),
            "content_type": headers.get("content-type", ""),
            "host": headers.get("host", ""),
            "headers": headers,
        }
        payload = json.dumps(out).encode()
        resp = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(payload)).encode() + b"\r\n"
            b"Connection: close\r\n\r\n" + payload
        )
        conn.sendall(resp)
    except Exception as exc:  # noqa: BLE001
        msg = json.dumps({"error": str(exc)}).encode()
        try:
            conn.sendall(
                b"HTTP/1.1 500 Internal Server Error\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: " + str(len(msg)).encode() + b"\r\n"
                b"Connection: close\r\n\r\n" + msg
            )
        except Exception:
            pass
    finally:
        conn.close()


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 8080))
    srv.listen(64)
    print("echo upstream listening on :8080", flush=True)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()
