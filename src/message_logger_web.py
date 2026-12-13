import json
import threading
import time
import os
import psutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MessageLoggerWebServer:
    def __init__(self, message_logger, host="127.0.0.1", port=18080):
        self._message_logger = message_logger
        self._host = host
        self._port = port
        self._server = None
        self._thread = None

    @property
    def host(self):
        return self._host

    @property
    def port(self):
        return self._port

    def start(self):
        if self._server is not None:
            return

        handler = self._create_handler()
        self._server = ThreadingHTTPServer((self._host, self._port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self):
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        self._server = None
        self._thread = None

    def _create_handler(self):
        message_logger = self._message_logger

        class WebHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/":
                    body = _html_page().encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if self.path == "/api/messages":
                    process = psutil.Process(os.getpid())
                    rss_mb = process.memory_info().rss / (1024 * 1024)
                    payload = {
                        "server_time": time.time(),
                        "count": len(message_logger.get_sorted_messages()),
                        "messages": message_logger.get_messages_for_web(),
                        "rss_memory": rss_mb,
                    }
                    body = json.dumps(payload).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                self.send_error(404, "Not found")

            def do_DELETE(self):
                if self.path.startswith("/api/messages/"):
                    try:
                        mid_str = self.path.split("/")[-1]
                        mid = int(mid_str)
                        if message_logger.delete_message(mid):
                            self.send_response(200)
                            self.end_headers()
                        else:
                            self.send_error(404, "Message not found")
                    except ValueError:
                        self.send_error(400, "Invalid message ID")
                    return

                self.send_error(404, "Not found")

            def log_message(self, fmt, *args):
                return

        return WebHandler


def _html_page():
    return """<!doctype html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>Message Logger</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 0; background: #f5f5f5; color: #222; }
    .toolbar { position: sticky; top: 0; background: #fff; padding: 12px; border-bottom: 1px solid #ddd; display: flex; gap: 12px; align-items: center; }
    .toolbar button { padding: 8px 12px; cursor: pointer; }
    .container { padding: 12px; display: grid; gap: 10px; }
    .card { background: #fff; border: 1px solid #ddd; border-radius: 6px; overflow: hidden; }
    .header { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 8px 10px; border-bottom: 1px solid #eee; }
    .title { font-weight: bold; }
    .actions { display: flex; gap: 8px; align-items: center; }
    .delete-btn { background: none; border: none; cursor: pointer; font-size: 1.2em; color: #cc0000; padding: 0; }
    .delete-btn:hover { color: #ff0000; }
    pre { margin: 0; padding: 10px; background: #fcfcfc; overflow-x: auto; white-space: pre-wrap; }
    .muted { color: #666; }
  </style>
</head>
<body>
  <div class=\"toolbar\">
    <button id=\"refreshBtn\" type=\"button\">Refresh</button>
    <span id=\"memory\" class=\"muted\">Memory: -- MB</span>
    <span id=\"status\" class=\"muted\">Loading...</span>
  </div>
  <div id=\"list\" class=\"container\"></div>

  <script>
    const viewStateByMid = new Map();

    function formatTimestamp(ts) {
      const d = new Date(ts * 1000);
      return d.toLocaleString();
    }

    function currentViewFor(mid) {
      return viewStateByMid.get(mid) || 'short';
    }

    function render(messages) {
      const list = document.getElementById('list');
      list.innerHTML = '';

      for (const msg of messages) {
        const view = currentViewFor(msg.mid);

        const card = document.createElement('div');
        card.className = 'card';

        const header = document.createElement('div');
        header.className = 'header';

        const title = document.createElement('div');
        title.className = 'title';
        title.textContent = '[' + msg.mid + '] ' + msg.typ + ' - ' + formatTimestamp(msg.timestamp);

        const actions = document.createElement('div');
        actions.className = 'actions';

        const selector = document.createElement('select');
        for (const v of ['short', 'pretty', 'full', 'pretty_response']) {
          const option = document.createElement('option');
          option.value = v;
          option.textContent = v.replace('_', '-');
          selector.appendChild(option);
        }
        selector.value = view;
        selector.addEventListener('change', () => {
          viewStateByMid.set(msg.mid, selector.value);
          content.textContent = msg[selector.value] || '';
        });

        const deleteBtn = document.createElement('button');
        deleteBtn.className = 'delete-btn';
        deleteBtn.innerHTML = '🗑️';
        deleteBtn.title = 'Delete message';
        deleteBtn.addEventListener('click', async () => {
          if (confirm('Are you sure you want to delete this message?')) {
            try {
              const response = await fetch('/api/messages/' + msg.mid, { method: 'DELETE' });
              if (response.ok) {
                refresh();
              } else {
                alert('Failed to delete message');
              }
            } catch (err) {
              console.error(err);
              alert('Error deleting message');
            }
          }
        });

        actions.appendChild(selector);
        actions.appendChild(deleteBtn);
        header.appendChild(title);
        header.appendChild(actions);

        const content = document.createElement('pre');
        content.textContent = msg[view] || '';

        card.appendChild(header);
        card.appendChild(content);
        list.appendChild(card);
      }
    }

    async function refresh() {
      const status = document.getElementById('status');
      const memory = document.getElementById('memory');
      status.textContent = 'Refreshing...';
      try {
        const response = await fetch('/api/messages', { cache: 'no-store' });
        if (!response.ok) {
          throw new Error('HTTP ' + response.status);
        }
        const data = await response.json();
        render(data.messages || []);
        if (data.rss_memory !== undefined) {
          memory.textContent = 'Memory: ' + data.rss_memory.toFixed(2) + ' MB';
        }
        status.textContent = 'Messages: ' + (data.count || 0) + ' | Updated: ' + new Date().toLocaleTimeString();
      } catch (err) {
        status.textContent = 'Refresh failed: ' + err;
      }
    }

    document.getElementById('refreshBtn').addEventListener('click', refresh);
    refresh();
  </script>
</body>
</html>
"""