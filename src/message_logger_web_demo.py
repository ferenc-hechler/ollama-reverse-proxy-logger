import time

from message_logger import MessageLogger
from message_logger_web import MessageLoggerWebServer


if __name__ == "__main__":
    logger = MessageLogger()

    m1 = logger.create_message(1, "CHAT")
    m1.add_request_json({"model": "demo", "messages": [{"role": "user", "content": "Hello"}]})
    m1.add_response_json({"message": {"role": "assistant", "content": "Hi there"}, "done": True})
    m1.set_duration_seconds(0.42)

    m2 = logger.create_message(2, "GENERATE")
    m2.add_request_json({"model": "demo", "prompt": "Write a haiku"})
    m2.add_response_json({"response": "Soft rain on the glass", "done_reason": "stop"})
    m2.set_duration_seconds(1.13)

    web = MessageLoggerWebServer(logger, host="127.0.0.1", port=18080)
    web.start()
    print("Message logger web UI: http://127.0.0.1:18080/")

    try:
        while True:
            time.sleep(2)
            mid = int(time.time())
            msg = logger.create_message(mid, "CHECK")
            msg.set_duration_seconds(0.01)
    except KeyboardInterrupt:
        web.stop()
