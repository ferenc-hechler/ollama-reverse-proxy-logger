import argparse
import http.client
import socket
import socketserver
import sys
import time
import json
import errno
import threading
import os
import dotenv
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse
from utils import StopWatch, pretty_bytes, pretty_seconds, padl, padr
from json_stream import JSONStream
from message_logger import MessageLogger
from message_logger_web import MessageLoggerWebServer

dotenv.load_dotenv()  # Load environment variables from .env file

DEFAULT_HOST = os.getenv("DEFAULT_HOST", "localhost")
DEFAULT_PORT = int(os.getenv("DEFAULT_PORT", "11535"))           # "11434"
DEFAULT_TARGET = os.getenv("DEFAULT_TARGET", "localhost:11434")  # "http://192.168.2.xxx:11434",
DEFAULT_WEB_UI_ENABLED = os.getenv("DEFAULT_WEB_UI_ENABLED", "true").lower() == "true"
DEFAULT_WEB_UI_HOST = os.getenv("DEFAULT_WEB_UI_HOST", "127.0.0.1")
DEFAULT_WEB_UI_PORT = int(os.getenv("DEFAULT_WEB_UI_PORT", "18080"))

SHOW_THINKING = os.getenv("SHOW_THINKING", "true").lower() == "true"  # Set to True to show thinking messages in the log
MAX_MESSAGES = int(os.getenv("MAX_MESSAGES", "32"))                    # Maximum number of messages to keep in memory for the web UI, use 0 for unlimited

print(f"DEFAULT_HOST: {DEFAULT_HOST}")
print(f"DEFAULT_PORT: {DEFAULT_PORT}")
print(f"DEFAULT_TARGET: {DEFAULT_TARGET}")
print(f"DEFAULT_WEB_UI_ENABLED: {DEFAULT_WEB_UI_ENABLED}")
print(f"DEFAULT_WEB_UI_HOST: {DEFAULT_WEB_UI_HOST}")
print(f"DEFAULT_WEB_UI_PORT: {DEFAULT_WEB_UI_PORT}")
print(f"SHOW_THINKING: {SHOW_THINKING}")
print(f"MAX_MESSAGES: {MAX_MESSAGES}")

request_counter = 0
LOGLEVEL = 30


def loge(message):
    logp(message, file=sys.stderr, flush=True)

def logp(message, end="\n", file=sys.stdout, flush=False):
    if LOGLEVEL >= 20:
        print(message, end=end, file=file, flush=flush)

def logd(message, end="\n", file=sys.stdout, flush=False):
    if LOGLEVEL >= 30:
        print(message, end=end, file=file, flush=flush)

def logv(message, end="\n", file=sys.stdout, flush=False):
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


MESSAGE_LOGGER = MessageLogger(show_thinking=SHOW_THINKING, max_messages=MAX_MESSAGES)  # Global instance of MessageLogger


class ThreadingHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        # Replace expected client disconnect tracebacks with a short message.
        _exc_type, exc_value, _tb = sys.exc_info()
        if isinstance(exc_value, (ConnectionResetError, BrokenPipeError)):
            loge("connection reset")
            return
        super().handle_error(request, client_address)




class ReverseProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    target = None

    def log_message(self, fmt, *args):
        # Diese Methode einfach leer lassen, um die Standard-Logs zu unterdrücken
        pass
        #super().log_message(fmt, *args)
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
            loge("Received request to kill the reverse proxy.")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Reverse proxy is shutting down.")
            # Shutdown the server in a separate thread to avoid blocking
            def shutdown_and_exit():
                try:
                    self.server.shutdown()
                    self.server.server_close()
                except Exception as e:
                    loge(f"Error during shutdown: {e}")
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
        self.request_type = self._determine_request_type()
        target = self.target
        if target is None:
            self.send_error(500, "Proxy target is not configured")
            return

        MESSAGE_LOGGER.create_message(self.rid, self.request_type)

        try:
            request_body = self._read_request_body()
            #self._log_request(request_body)

            upstream_conn = self._create_upstream_connection(target)
            upstream_headers = self._build_upstream_headers(target)

            # patch request to include usage datafor streaming completions
            if self.request_type == "COMPLETIONS":
                request_json = json.loads(request_body)
                if "stream" in request_json and request_json["stream"] is True:
                    if not "stream_options" in request_json:
                        request_json["stream_options"] = {"include_usage": True}
                    else:
                        request_json.get("stream_options").update({"include_usage": True})
                request_body = json.dumps(request_json).encode("utf-8")
                if "content-length" in upstream_headers:
                    upstream_headers["content-length"] = len(request_body) if request_body else 0
            if self.request_type == "SHOW_MODEL":
                self.request_json = json.loads(request_body)
            if request_body:
                MESSAGE_LOGGER.log_request(self.rid, json.loads(request_body))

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
            loge(f"[proxy-{self.rid}] error: {exc}")
            self.send_error(502, f"Bad gateway: {exc}")
            raise exc
        MESSAGE_LOGGER.log_duration_seconds(self.rid, sw.seconds())
        # MESSAGE_LOGGER.show_pretty_message(self.rid)
        # MESSAGE_LOGGER.show_short_message(self.rid)
        # logd(f"[{self.rid}] <- {sw.duration()}", flush=True)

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

        self._log_response(status, reason, response_headers)
        json_stream = JSONStream()

        # first = True
        while True:
            
            if self.request_type == "SHOW_MODEL":
                chunk = upstream_response.read(999999)  # Read a larger chunk for SHOW_MODEL to capture the full JSON response
                if chunk:
                    model_name = self.request_json.get("model")
                    print(f"chunk: {chunk.decode('utf-8')}")
                    json_info = json.loads(chunk.decode('utf-8'))  # Ensure the chunk is valid JSON
                    mi_general_basename = json_info.get("model_info", {}).get("general.basename", None)
                    print(f"model_info/general.basename: {mi_general_basename}")
                    if mi_general_basename is not None:
                        json_info.get("model_info")["general.basename"]=model_name  # Override the general.basename with the model name from the request
                        chunk = json.dumps(json_info).encode("utf-8")  # Convert the modified JSON back to bytes
                    pi_general_basename = json_info.get("projector_info", {}).get("general.basename", None)
                    print(f"projector_info/general.basename: {pi_general_basename}")
                    if pi_general_basename is not None:
                        json_info.get("projector_info")["general.basename"]=model_name  # Override the general.basename with the model name from the request
                        chunk = json.dumps(json_info).encode("utf-8")  # Convert the modified JSON back to bytes
            else:
                chunk = upstream_response.read(4096)
            if not chunk:
                break

            self._log_body_chunk(chunk)
            json_stream.add_data(chunk)
            for json_obj in json_stream:
                # self._log_body_json(json_obj, first)
                # first = False
                MESSAGE_LOGGER.log_response(self.rid, json_obj)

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
        logp(f"\n=== REQUEST {self.command} {self.path} ===", flush=True)
        for name, value in self.headers.items():
            logp(f"{name}: {value}", flush=True)
        logp("--- body ---", flush=True)
        if request_body:
            self._log_body_chunk(request_body)
        logp("", flush=True)

    def _log_response_details(self, status, reason, headers):
        logp(f"\n=== RESPONSE {status} {reason} ===", flush=True)
        for name, value in headers:
            logp(f"{name}: {value}", flush=True)
        logp("--- body ---", flush=True)

    def _log_request(self, request_body):
        request_json = None if not request_body else json.loads(request_body)
        match self.request_type:
            case "CHECK":
                logp(f"[{self.rid}] -> CHECK  (HEAD {self.path})")
            case "VERSION":
                logp(f"[{self.rid}] -> VERSION  (GET {self.path})")
            case "LIST_MODELS":
                logp(f"[{self.rid}] -> LIST MODELS  (GET {self.path})")
            case "SHOW_MODEL":
                logp(f"[{self.rid}] -> SHOW MODEL '{request_json.get('model')}' (POST {self.path})")
            case "GENERATE":
                model = request_json.get("model")
                prompt = request_json.get("prompt")
                logp(f"[{self.rid}] -> GENERATE {model}: '{prompt}'")
            case "CHAT":
                #logp(json.dumps(request_json, indent=2))
                model = request_json.get("model")
                messages = request_json.get("messages", [])
                logp(f"[{self.rid}] -> CHAT {model}:")
                for message in messages:
                    role = message.get("role", "?")
                    content = message.get("content", "?")
                    logp(f"  {role}: '{content}'")
            case "COMPLETIONS":
                #logp(json.dumps(request_json, indent=2))
                model = request_json.get("model")
                messages = request_json.get("messages", [])
                logp(f"[{self.rid}] -> COMPLETIONS {model}:")
                for message in messages:
                    role = message.get("role", "?")
                    content = message.get("content", "?")
                    logp(f"  {role}: '{content}'")
                tools = request_json.get("tools", [])
                if tools:
                    logp(f"  TOOLS:")
                    for tool in tools:
                        name = tool.get("function", {}).get("name", "?")
                        description = tool.get("function", {}).get("description", "?")
                        logp(f"    {name}: '{description}'")
            case "UNKNOWN":
                self._log_request_details(request_body)
            case _:
                raise ValueError(f"Unexpected request type: {self.request_type}")

    def _determine_request_type(self) -> str:
        match self.command:
            case "HEAD":
                return "CHECK"
            case "GET":
                match self.path:
                    case "/api/tags":
                        return "LIST_MODELS"
                    case "/api/version":
                        return "VERSION"
                    case _:
                        return "UNKNOWN"
            case "POST":
                match self.path:
                    case "/api/show":
                        return "SHOW_MODEL"
                    case "/api/generate":
                        return "GENERATE"
                    case "/api/chat":
                        return "CHAT"
                    case "/v1/chat/completions":
                        return "COMPLETIONS"
                    case _:
                        return "UNKNOWN"
            case _:
                return "UNKNOWN"


    def _log_response(self, status, reason, headers):
        match self.request_type:
            case "CHECK":
                pass
            case "VERSION":
                pass
            case "LIST_MODELS":
                pass
            case "SHOW_MODEL":
                pass
            case "GENERATE":
                pass
            case "CHAT":
                pass
            case "COMPLETIONS":
                pass
            case "UNKNOWN":
                self._log_response_details(status, reason, headers)
            case _:
                raise ValueError(f"Unexpected request type: {self.request_type}")

    def _log_request_json(self, json_str):
        if not json_str:
            return
        try:
            json_obj = json.loads(json_str)
        except json.JSONDecodeError:
            loge(f"Failed to decode JSON: {json_str}")
            return
        match self.request_type:
            case "CHECK":
                pass
            case "LIST_MODELS":
                pass
            case "SHOW_MODEL":
                logp(json.dumps(json_obj, indent=2))
            case "UNKNOWN":
                logp(json.dumps(json_obj), flush=True)
            case _:
                raise ValueError(f"Unexpected request type: {self.request_type}")

    #@staticmethod
    def _log_body_chunk(self, data):
        #return  # Disable logging of body chunks to avoid cluttering the output
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        match self.request_type:
            case "CHECK":
                pass
            case "VERSION":
                pass
            case "LIST_MODELS":
                pass
            case "SHOW_MODEL":
                pass
            case "GENERATE":
                pass
            case "CHAT":
                pass
            case "COMPLETIONS":
                pass
            case "UNKNOWN":
                logp(text, end="", flush=True)
            case _:
                raise ValueError(f"Unexpected request type: {self.request_type}")

    def _log_body_json(self, json_obj, first):
        match self.request_type:
            case "CHECK":
                pass
            case "VERSION":
                version = json_obj.get("version", "?")
                logp(f"  Version: {version}")
            case "LIST_MODELS":
                logv(json.dumps(json_obj, indent=2), flush=True)
                logp(f"  {padr('NAME',40)} {padr('ID',12)} {padl('SIZE',9)}")
                logp(f"  {'-'*40} {'-'*12} {'-'*9}")
                for model in json_obj.get("models", []):
                    logp(f"  {padr(model['name'],40)} {model['digest'][:12]} {padl(pretty_bytes(int(model['size'])),9)}")
            case "SHOW_MODEL":
                fmt = json_obj.get("details",{}).get("format", "?")
                family = json_obj.get("details",{}).get("family", "?")
                parameter_size = json_obj.get("details",{}).get("parameter_size", "?")
                quantization_level = json_obj.get("details",{}).get("quantization_level", "?")
                capabilities = json_obj.get("capabilities",[])
                capabilities_str = ",".join(capabilities) if capabilities else "None"
                logp(f"  Format: {fmt}, Family: {family}, Parameters: {parameter_size}, Quantization: {quantization_level}, Capabilities: {capabilities_str}")
            case "GENERATE":
                response = json_obj.get("response", "?")
                done_reason = json_obj.get("done_reason", "?")
                logp(f"  Response ({done_reason}): '{response}'")
            case "CHAT":
                #logp(json.dumps(json_obj, indent=2))
                if first:
                    role = json_obj.get("message", {}).get("role", "?")
                    logp(f"  {role}: '", end="")
                content = json_obj.get("message", {}).get("content", "?")
                done = json_obj.get("done", False)
                if not done:
                    logp(content, end="", flush=True)
                else:
                    #logp(json.dumps(json_obj, indent=2))
                    prompt_eval_duration = int(json_obj.get("prompt_eval_duration", "0"))/1000000000.0
                    eval_duration = int(json_obj.get("eval_duration", "0"))/1000000000.0
                    total_duration = int(json_obj.get("total_duration", "0"))/1000000000.0
                    prompt_eval_count = json_obj.get("prompt_eval_count", 0)
                    eval_count = json_obj.get("eval_count", 0)
                    total_count = prompt_eval_count + eval_count
                    prompt_eval_cached_count = json_obj.get("prompt_eval_cached_count", 0)
                    ptps = (prompt_eval_count-prompt_eval_cached_count) / prompt_eval_duration if prompt_eval_duration > 0 else 0
                    etps = eval_count / eval_duration if eval_duration > 0 else 0
                    ttps = ((prompt_eval_count-prompt_eval_cached_count) + eval_count) / total_duration if total_duration > 0 else 0
                    logp(content, end="'\n", flush=True)
                    cached_prompt = f"-{prompt_eval_cached_count}cached " if prompt_eval_cached_count > 0 else ""
                    logp(f"[--- Output: {eval_count} tok/{pretty_seconds(eval_duration)} ({etps:.1f} tok/s), Prompt: {prompt_eval_count}{cached_prompt} tok/{pretty_seconds(prompt_eval_duration)} ({ptps:.1f} tok/s), total: {total_count} tok/{pretty_seconds(total_duration)} ({ttps:.1f} tok/s) ---]")                    
            case "COMPLETIONS":
                #logp(json.dumps(json_obj, indent=2))
                for choice in json_obj.get("choices", []):
                    content = choice.get("delta", {}).get("content", "")
                    reasoning = choice.get("delta", {}).get("reasoning", "")
                    finish_reason = choice.get("finish_reason", None)
                    thinking = reasoning != ""
                    if first:
                        role = choice.get("delta", {}).get("role", "")
                        logp(f"  {role}: '", end="")
                        self.thinking = thinking
                        if thinking:
                            logp(f"\n[--- Thinking ---]")
                    else:
                        if self.thinking and not thinking:
                            logp(f"\n[--- Done Thinking ---]")
                            self.thinking = False
                    logp(f"{reasoning}{content}", end="", flush=True)
                    if finish_reason == "stop":
                        logp("'")
            case "UNKNOWN":
                logp(json.dumps(json_obj), flush=True)
            case _:
                raise ValueError(f"Unexpected request type: {self.request_type}")



def kill_running_ollama_reverse_proxy(host, port):
    # send HTTP DELETE request to /kill_ollama_reverse_proxy
    # If host is 0.0.0.0, we should use 127.0.0.1 to connect to the local service
    target_host = host
    if host == "0.0.0.0":
        target_host = "127.0.0.1"
    loge(f"killing {target_host}:{port}")

    try:
        conn = http.client.HTTPConnection(target_host, port, timeout=5)
        conn.request("DELETE", "/kill_ollama_reverse_proxy")
        conn.getresponse()
        conn.close()
    except Exception as e:
        loge(f"Failed to kill running proxy: {e}")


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
    parser.add_argument(
        "--web-ui",
        action="store_true",
        help="Start web UI for live MessageLogger view",
    )
    parser.add_argument(
        "--web-ui-host",
        default=DEFAULT_WEB_UI_HOST,
        help="Web UI bind host (default: $DEFAULT_WEB_UI_HOST or 127.0.0.1)",
    )
    parser.add_argument(
        "--web-ui-port",
        type=int,
        default=DEFAULT_WEB_UI_PORT,
        help="Web UI bind port (default: $DEFAULT_WEB_UI_PORT or 18080)",
    )
    args = parser.parse_args()

    target = urlparse(args.target_url)
    if target.scheme not in {"http", "https"} or not target.netloc:
        raise ValueError("--target-url must be a full URL like http://localhost:11434")

    web_ui = None
    if args.web_ui or DEFAULT_WEB_UI_ENABLED:
        web_ui = MessageLoggerWebServer(MESSAGE_LOGGER, host=args.web_ui_host, port=args.web_ui_port)
        web_ui.start()
        loge(f"[web-ui] listening on http://{args.web_ui_host}:{args.web_ui_port}/")

    handler_class = type("ConfiguredReverseProxyHandler", (ReverseProxyHandler,), {"target": target})

    for _ in range(2):
        try:
            with ThreadingHTTPServer((args.listen_host, args.listen_port), handler_class) as server:
                loge(f"[proxy] listening on {args.listen_host}:{args.listen_port} -> {args.target_url}")
                server.serve_forever()
                break  # Exit the loop if the server starts successfully
        except OSError as e:
            if e.errno == errno.EADDRINUSE:
                loge(f"Error: Port {args.listen_port} is already in use.")
                kill_running_ollama_reverse_proxy(args.listen_host, args.listen_port)
                time.sleep(2)  # Wait a moment for the port to be released
                continue  # Try again in the next iteration
            else:
                loge(f"Error: Could not start server {args.listen_host}:{args.listen_port}: {e}")
                sys.exit(1)


if __name__ == "__main__":
    main()