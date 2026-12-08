import argparse
import http.client
import socket
import socketserver
import sys
import time
import errno
import threading
import os
import dotenv
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse
from utils import StopWatch

dotenv.load_dotenv()  # Load environment variables from .env file

DEFAULT_PORT = int(os.getenv("DEFAULT_PORT", "11535"))           # "11434"
DEFAULT_HOST = os.getenv("DEFAULT_HOST", "localhost")
DEFAULT_TARGET = os.getenv("DEFAULT_TARGET", "localhost:11434")  # "http://192.168.2.xxx:11434",

print(f"DEFAULT_HOST: {DEFAULT_HOST}")
print(f"DEFAULT_PORT: {DEFAULT_PORT}")
print(f"DEFAULT_TARGET: {DEFAULT_TARGET}")

request_counter = 0
LOGLEVEL = 30


def xloge(message):
    xlogp(message, file=sys.stderr, flush=True)

def xlogp(message, end="\n", file=sys.stdout, flush=False):
    if LOGLEVEL >= 20:
        print(message, end=end, file=file, flush=flush)

def xlogd(message, end="\n", file=sys.stdout, flush=False):
    if LOGLEVEL >= 30:
        print(message, end=end, file=file, flush=flush)

def xlogv(message, end="\n", file=sys.stdout, flush=False):
    if LOGLEVEL >= 40:
        print(message, end=end, file=file, flush=flush)



HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}


class ThreadingHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        # Replace expected client disconnect tracebacks with a short message.
        _exc_type, exc_value, _tb = sys.exc_info()
        if isinstance(exc_value, (ConnectionResetError, BrokenPipeError)):
            xloge("connection reset")
            return
        super().handle_error(request, client_address)




class ReverseProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    target = None

    def log_message(self, format, *args):
        # Diese Methode einfach leer lassen, um die Standard-Logs zu unterdrücken
        pass
        #super().log_message(format, *args)
        #message = format % args
        #sys.stderr.write("%s - - [%s] %s\n" %
        #                 (self.address_string(),
        #                  self.log_date_time_string(),
        #                  message.translate(self._control_char_table)))
    
    def do_GET(self):
        self._proxy_request()

    def do_POST(self):
        self._proxy_request()

    def do_PUT(self):
        self._proxy_request()

    def do_PATCH(self):
        self._proxy_request()

    def do_DELETE(self):
        if self.path == "/kill_ollama_reverse_proxy":
            xloge("Received request to kill the reverse proxy.")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Reverse proxy is shutting down.")
            # Shutdown the server in a separate thread to avoid blocking
            def shutdown_and_exit():
                try:
                    self.server.shutdown()
                    self.server.server_close()
                except Exception as e:
                    xloge(f"Error during shutdown: {e}")
                finally:
                    os._exit(0)
            threading.Thread(target=shutdown_and_exit).start()
        else:
            self._proxy_request()

    def do_OPTIONS(self):
        self._proxy_request()

    def do_HEAD(self):
        self._proxy_request()

    def _proxy_request(self):
        sw = StopWatch()
        global request_counter
        request_counter = request_counter + 1
        self.rid = request_counter
        target = self.target
        if target is None:
            self.send_error(500, "Proxy target is not configured")
            return

        try:
            request_body = self._read_request_body()
            self._log_request_details(request_body)

            upstream_conn = self._create_upstream_connection(target)
            upstream_headers = self._build_upstream_headers(target)

            upstream_conn.request(
                self.command,
                self.path,
                body=request_body if request_body else None,
                headers=upstream_headers,
            )

            upstream_response = upstream_conn.getresponse()
            self._send_upstream_response(upstream_response)
            upstream_conn.close()
        except Exception as exc:
            xloge(f"[proxy-{self.rid}] error: {exc}")
            self.send_error(502, f"Bad gateway: {exc}")
            raise exc
        xlogd(f"[{self.rid}] <- {sw.duration()}", flush=True)

    def _read_request_body(self):
        content_length = self.headers.get("Content-Length")
        if content_length is None:
            return b""

        try:
            length = int(content_length)
        except ValueError:
            return b""

        if length <= 0:
            return b""

        return self.rfile.read(length)

    def _build_upstream_headers(self, target):
        upstream_headers = {}
        for name, value in self.headers.items():
            lower_name = name.lower()
            if lower_name in HOP_BY_HOP_HEADERS:
                continue
            if lower_name == "host":
                continue
            upstream_headers[name] = value

        upstream_headers["Host"] = target.netloc
        return upstream_headers

    def resolve_ipv4(self, host: str, port: int) -> str:
        infos = socket.getaddrinfo(
            host,
            port,
            family=socket.AF_INET,
            type=socket.SOCK_STREAM,
        )
        if not infos:
            raise OSError(f"Keine IPv4-Adresse für {host}:{port} gefunden")
        # infos[0][4] ist ein Tupel (ip_adresse, port)
        return infos[0][4][0]

    def _create_upstream_connection(self, target):
        hostname = self.resolve_ipv4(target.hostname, target.port or 80)
        if target.scheme == "https":
            return http.client.HTTPSConnection(hostname, target.port or 443, timeout=300)
        return http.client.HTTPConnection(hostname, target.port or 80, timeout=300)

    def _send_upstream_response(self, upstream_response):
        status = upstream_response.status
        reason = upstream_response.reason
        self.send_response(status, reason)

        response_headers = upstream_response.getheaders()
        upstream_transfer_encoding = (upstream_response.getheader("Transfer-Encoding") or "").lower()
        upstream_content_length = upstream_response.getheader("Content-Length")
        use_chunked_downstream = "chunked" in upstream_transfer_encoding or upstream_content_length is None

        for name, value in response_headers:
            lower_name = name.lower()
            if lower_name in HOP_BY_HOP_HEADERS:
                continue
            if use_chunked_downstream and lower_name == "content-length":
                continue
            self.send_header(name, value)

        if use_chunked_downstream:
            self.send_header("Transfer-Encoding", "chunked")

        self.end_headers()

        if self.command == "HEAD":
            return

        self._log_response_details(status, reason, response_headers)

        while True:
            chunk = upstream_response.read(4096)
            if not chunk:
                break

            self._log_body_chunk(chunk)

            if use_chunked_downstream:
                self.wfile.write(f"{len(chunk):X}\r\n".encode("ascii"))
                self.wfile.write(chunk)
                self.wfile.write(b"\r\n")
            else:
                self.wfile.write(chunk)

            self.wfile.flush()

        if use_chunked_downstream:
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

    def _log_request_details(self, request_body):
        xlogp(f"\n=== REQUEST {self.command} {self.path} ===", flush=True)
        for name, value in self.headers.items():
            xlogp(f"{name}: {value}", flush=True)
        xlogp("--- body ---", flush=True)
        if request_body:
            self._log_body_chunk(request_body)
        xlogp("", flush=True)

    def _log_response_details(self, status, reason, headers):
        xlogp(f"\n=== RESPONSE {status} {reason} ===", flush=True)
        for name, value in headers:
            xlogp(f"{name}: {value}", flush=True)
        xlogp("--- body ---", flush=True)

    #@staticmethod
    def _log_body_chunk(self, data):
        #return  # Disable logging of body chunks to avoid cluttering the output
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        xlogp(text, end="", flush=True)




def kill_running_ollama_reverse_proxy(host, port):
    # send HTTP DELETE request to /kill_ollama_reverse_proxy
    # If host is 0.0.0.0, we should use 127.0.0.1 to connect to the local service
    target_host = host
    if host == "0.0.0.0":
        target_host = "127.0.0.1"
    xloge(f"killing {target_host}:{port}")

    try:
        conn = http.client.HTTPConnection(target_host, port, timeout=5)
        conn.request("DELETE", "/kill_ollama_reverse_proxy")
        conn.getresponse()
        conn.close()
    except Exception as e:
        xloge(f"Failed to kill running proxy: {e}")


def main():
    parser = argparse.ArgumentParser(description="Simple reverse proxy with stdout logging")
    parser.add_argument(
        "--listen-host",
        default=DEFAULT_HOST,  # "127.0.0.1",  # "0.0.0.0",
        help="Host address to bind to (default: env var $DEFAULT_HOST or '127.0.0.1')",
    )
    parser.add_argument(
        "--listen-port",
        type=int,
        default=DEFAULT_PORT,  # 11535,
        help="Port to bind to (default: $DEFAULT_PORT or 11535)",
    )
    parser.add_argument(
        "--target-url",
        help="Target base URL, e.g. http://localhost:11434 (default: $DEFAULT_TARGET or 'localhost:11434')",
        default=DEFAULT_TARGET,
    )
    args = parser.parse_args()

    target = urlparse(args.target_url)
    if target.scheme not in {"http", "https"} or not target.netloc:
        raise ValueError("--target-url must be a full URL like http://localhost:11434")

    handler_class = type("ConfiguredReverseProxyHandler", (ReverseProxyHandler,), {"target": target})

    for _ in range(2):
        try:
            with ThreadingHTTPServer((args.listen_host, args.listen_port), handler_class) as server:
                xloge(f"[proxy] listening on {args.listen_host}:{args.listen_port} -> {args.target_url}")
                server.serve_forever()
                break  # Exit the loop if the server starts successfully
        except OSError as e:
            if e.errno == errno.EADDRINUSE:
                xloge(f"Error: Port {args.listen_port} is already in use.")
                kill_running_ollama_reverse_proxy(args.listen_host, args.listen_port)
                time.sleep(2)  # Wait a moment for the port to be released
                continue  # Try again in the next iteration
            else:
                xloge(f"Error: Could not start server {args.listen_host}:{args.listen_port}: {e}")
                sys.exit(1)


if __name__ == "__main__":
    main()