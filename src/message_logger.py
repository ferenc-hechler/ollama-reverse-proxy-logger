import time
import json
import threading
from utils import fmtTime, shorten, pretty_seconds, padr, padl, pretty_bytes

class Message:
    def __init__(self, mid, typ, timestamp=None):
        self._mid = mid
        self._typ = typ
        self._timestamp = timestamp if timestamp else time.time()
        self._request_json_data = None
        self._response_json_data_list = []
        self._duration_seconds = None
        self._status = "init"

    def add_request_json(self, json_data):
        if self._request_json_data is not None:
            raise ValueError("Request JSON data already exists for this message.")
        self._request_json_data = json_data

    def get_status(self):
        return self._status

    def set_status(self, status):
        self._status = status

    def add_response_json(self, json_data):
        self._response_json_data_list.append(json_data)

    def get_question(self):
        return "?"

    def get_answer_thinking(self):
        return "?"
    
    def get_answer(self):
        return "?"
    
    def get_chat(self):
        return {}

    def get_mid(self):
        return self._mid
    
    def get_timestamp(self):
        return self._timestamp

    def get_typ(self):
        return self._typ

    def set_duration_seconds(self, duration_seconds:float):
        self._duration_seconds = duration_seconds

    def get_duration_seconds(self) -> float:
        return self._duration_seconds

    def pretty_request(self) -> str:
        result = ""
        if self._request_json_data:
            match self._typ:
                case "CHECK":
                    pass
                case "VERSION":
                    pass
                case "LIST_MODELS":
                    pass
                case "SHOW_MODEL":
                    result = f"'{self._request_json_data.get('model')}'"
                case "GENERATE":
                    model = self._request_json_data.get("model")
                    prompt = self._request_json_data.get("prompt")
                    result = f"{model}: '{prompt}'"
                case "CHAT":
                    model = self._request_json_data.get("model")
                    messages = self._request_json_data.get("messages", [])
                    result = f"{model}:"
                    for message in messages:
                        role = message.get("role", "?")
                        content = message.get("content", "?")
                        result += f"\n  {role}: '{content}'"
                case "COMPLETIONS":
                    model = self._request_json_data.get("model")
                    messages = self._request_json_data.get("messages", [])
                    result = f"{model}:"
                    for message in messages:
                        role = message.get("role", "?")
                        content = message.get("content", "?")
                        result += f"\n  {role}: '{content}'"
                    tools = self._request_json_data.get("tools", [])
                    if tools:
                        result += f"\n  TOOLS:"
                        for tool in tools:
                            name = tool.get("function", {}).get("name", "?")
                            description = tool.get("function", {}).get("description", "?")
                            result += f"\n    {name}: '{description}'"
                case _:
                    raise ValueError(f"Unexpected request type: {self._typ}")
        return result
    

    def pretty_response(self) -> str:
        result = ""
        first = True
        for json_obj in self._response_json_data_list:
            match self._typ:
                case "CHECK":
                    pass
                case "VERSION":
                    version = json_obj.get("version", "?")
                    result = f"  Version: {version}"
                case "LIST_MODELS":
                    result = f"\n  {padr('NAME',40)} {padr('ID',12)} {padl('SIZE',9)}"
                    result += f"\n  {'-'*40} {'-'*12} {'-'*9}"
                    for model in json_obj.get("models", []):
                        result += f"\n  {padr(model['name'],40)} {model['digest'][:12]} {padl(pretty_bytes(int(model['size'])),9)}"
                case "SHOW_MODEL":
                    fmt = json_obj.get("details",{}).get("format", "?")
                    family = json_obj.get("details",{}).get("family", "?")
                    parameter_size = json_obj.get("details",{}).get("parameter_size", "?")
                    quantization_level = json_obj.get("details",{}).get("quantization_level", "?")
                    capabilities = json_obj.get("capabilities",[])
                    capabilities_str = ",".join(capabilities) if capabilities else "None"
                    result = f"  Format: {fmt}, Family: {family}, Parameters: {parameter_size}, Quantization: {quantization_level}, Capabilities: {capabilities_str}"
                case "GENERATE":
                    response = json_obj.get("response", "?")
                    done_reason = json_obj.get("done_reason", "?")
                    result = f"  Response ({done_reason}): '{response}'"
                case "CHAT":
                    if first:
                        role = json_obj.get("message", {}).get("role", "?")
                        result += f"  {role}: '"
                    content = json_obj.get("message", {}).get("content", "?")
                    done = json_obj.get("done", False)
                    if not done:
                        result += content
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
                        result += f"{content}'\n"
                        cached_prompt = f"({prompt_eval_cached_count}cached)" if prompt_eval_cached_count > 0 else ""
                        result += f"  [--- Output: {eval_count} tok/{pretty_seconds(eval_duration)} ({etps:.1f} tok/s) / Prompt: {prompt_eval_count}{cached_prompt} tok/{pretty_seconds(prompt_eval_duration)} ({ptps:.1f} tok/s) / Total: {total_count} tok/{pretty_seconds(total_duration)} ({ttps:.1f} tok/s) ---]"                    
                case "COMPLETIONS":
                    #logp(json.dumps(json_obj, indent=2))
                    for choice in json_obj.get("choices", []):
                        content = choice.get("delta", {}).get("content", "")
                        reasoning = choice.get("delta", {}).get("reasoning", "")
                        tool_calls = choice.get("delta", {}).get("tool_calls", [])
                        finish_reason = choice.get("finish_reason", None)
                        thinking = reasoning != ""
                        if first:
                            role = choice.get("delta", {}).get("role", "")
                            result += f"  {role}: '"
                            self.thinking = thinking
                            if thinking:
                                result += f"\n[--- Thinking ---]\n"
                        else:
                            if self.thinking and not thinking:
                                result += f"\n[--- Done Thinking ---]\n"
                                self.thinking = False
                        result += f"{reasoning}{content}"
                        if tool_calls:
                            for tool_call in tool_calls:
                                tool_name = tool_call.get("function", {}).get("name", "?")
                                tool_arguments = tool_call.get("function", {}).get("arguments", "?")
                                result += f"\n[--- Tool Call: {tool_name}({tool_arguments}') ---]"
                        if finish_reason == "stop":
                            result += "'"
                    if "timings" in json_obj:
                        timings = json_obj.get("timings", {})
                        prompt_n = int(timings.get("prompt_n", "0"))
                        prompt_per_second = int(timings.get("prompt_per_second", "0"))
                        predicted_n = int(timings.get("predicted_n", "0"))
                        predicted_per_second = int(timings.get("predicted_per_second", "0"))
                        result += f"\n[--- Output: {predicted_n} tok ({predicted_per_second:.1f} tok/s) / Input: {prompt_n} tok ({prompt_per_second:.1f} tok/s) ---]"
                    elif "usage" in json_obj:
                        usage = json_obj.get("usage", {})
                        prompt_tokens = usage.get("prompt_tokens", 0)
                        completion_tokens = usage.get("completion_tokens", 0)
                        total_tokens = usage.get("total_tokens", 0)
                        result += f"\n[--- Output: {completion_tokens} tok / Input: {prompt_tokens} tok / Total: {total_tokens} tok ---]"

            first = False
        return result
    

    def get_full(self):
        result = f"[{self._mid}] -> {fmtTime(self.get_timestamp())} {self.get_typ()}"
        if self._request_json_data:
            result += f"\n  Request: {json.dumps(self._request_json_data)}"
        if self._response_json_data_list:
            result += f"\n  Responses:"
            for response_json_data in self._response_json_data_list:
                result += f"\n  - {json.dumps(response_json_data)}"
        duration_str = f"{pretty_seconds(self.get_duration_seconds())} " if self.get_duration_seconds() is not None else ""
        result += f"\n[{self._mid}] <- {duration_str}"
        return result

    def get_pretty(self):
        result = f"[{self._mid}] -> {fmtTime(self.get_timestamp())} {self.get_typ()}"
        if self._request_json_data:
            result += f"\n  Request: {self.pretty_request()}"
        if self._response_json_data_list:
            result += f"\n  Responses: {self.pretty_response()}"
        duration_str = f"{pretty_seconds(self.get_duration_seconds())} " if self.get_duration_seconds() is not None else ""
        result += f"\n[{self._mid}] <- {duration_str}"
        return result

    def get_pretty_response(self):
        result = f"[{self._mid}] -> {fmtTime(self.get_timestamp())} {self.get_typ()}"
        if self._request_json_data:
            result += f"\n  Request: {shorten(json.dumps(self._request_json_data))}"
        if self._response_json_data_list:
            result += f"\n  Responses: {self.pretty_response()}"
        duration_str = f"{pretty_seconds(self.get_duration_seconds())} " if self.get_duration_seconds() is not None else ""
        result += f"\n[{self._mid}] <- {duration_str}"
        return result

    def get_short(self):
        result = f"[{self._mid}] -> {fmtTime(self.get_timestamp())} {self.get_typ()}"
        if self._request_json_data:
            result += f"\n  Request: {shorten(json.dumps(self._request_json_data))}"
        if self._response_json_data_list:
            result += f"\n  Responses:"
            cnt = 0
            for response_json_data in self._response_json_data_list:
                if cnt >= 3:
                    result += f"\n  - ...and {len(self._response_json_data_list) - cnt} more responses."
                    break
                cnt += 1
                result += f"\n  - {shorten(json.dumps(response_json_data))}"
        duration_str = f"{pretty_seconds(self.get_duration_seconds())} " if self.get_duration_seconds() is not None else ""
        result += f"\n[{self._mid}] <- {duration_str}"
        return result




class MessageLogger:
    def __init__(self, show_thinking:bool=False, max_messages:int=0):
        self._show_thinking = show_thinking
        self._max_messages = max_messages
        self._messages = {}
        self._lock = threading.RLock()

    def create_message(self, mid, typ, timestamp=None):
        self.cleanup_old_messages()
        message = Message(mid, typ, timestamp)
        with self._lock:
            self._messages[mid] = message
        return message

    def _get_message(self, mid):
        with self._lock:
            return self._messages.get(mid, None)

    def cleanup_old_messages(self):
        if self._max_messages == 0 or len(self._messages) <= self._max_messages:
            return
        with self._lock:
            if len(self._messages) <= self._max_messages:
                return
            sorted_mids = sorted(self._messages.keys())
            num_to_delete = len(self._messages) - self._max_messages
            for mid in sorted_mids[:num_to_delete]:
                del self._messages[mid]

    def delete_message(self, mid):
        with self._lock:
            if mid in self._messages:
                del self._messages[mid]
                return True
            return False

    def get_sorted_messages(self):
        with self._lock:
            return [self._messages[mid] for mid in sorted(self._messages.keys())]
    
    def log_request(self, mid, json_data):
        message = self._get_message(mid)
        if message is None:
            return
        message.add_request_json(json_data)
        
    def log_response(self, mid, json_data):
        message = self._get_message(mid)
        if message is None:
            return
        if self._show_thinking:
            if message.get_typ() == "COMPLETIONS":
                for choice in json_data.get("choices", []):
                    content = choice.get("delta", {}).get("content", "")
                    reasoning = choice.get("delta", {}).get("reasoning", "")
                    tool_calls = choice.get("delta", {}).get("tool_calls", [])
                    if reasoning:
                        if message.get_status() != "thinking":
                            print(f"\n[--- Thinking ---]")
                            message.set_status("thinking")
                        print(reasoning, end="", flush=True)
                    else:
                        if message.get_status() == "thinking":
                            print(f"\n[--- Done Thinking ---]")
                            message.set_status("content")
                    if content:
                        print(content, end="", flush=True)
                    if tool_calls:
                        for tool_call in tool_calls:
                            tool_name = tool_call.get("function", {}).get("name", "?")
                            tool_arguments = tool_call.get("function", {}).get("arguments", "?")
                            print(f"\n[--- Tool Call: {tool_name}({tool_arguments}') ---]")
        message.add_response_json(json_data)
        
    def log_duration_seconds(self, mid, duration_seconds):
        message = self._get_message(mid)
        if message is None:
            return
        message.set_duration_seconds(duration_seconds)

    @staticmethod
    def _limit_lines(text: str, max_lines: int = 10) -> str:
        lines = text.splitlines()
        if len(lines) <= max_lines:
            return text
        remaining = len(lines) - max_lines
        return "\n".join(lines[:max_lines]) + f"\n... ({remaining} more lines)"

    def get_messages_for_web(self):
        records = []
        for message in self.get_sorted_messages():
            short_text = self._limit_lines(message.get_short(), 10)
            records.append({
                "mid": message.get_mid(),
                "typ": message.get_typ(),
                "timestamp": message.get_timestamp(),
                "short": short_text,
                "pretty": message.get_pretty(),
                "pretty_response": message.get_pretty_response(),
                "full": message.get_full(),
            })
        return records
        
    def show_messages(self):
        for message in self.get_sorted_messages():
            print(message.get_full())

    def show_short_messages(self):
        for message in self.get_sorted_messages():
            print(message.get_short())

    def show_pretty_messages(self):
        for message in self.get_sorted_messages():
            print(message.get_pretty())

    def show_message(self, mid):
        message = self._get_message(mid)
        if message:
            print(message.get_full())

    def show_pretty_message(self, mid):
        message = self._get_message(mid)
        if message:
            print(message.get_pretty())

    def show_short_message(self, mid):
        message = self._get_message(mid)
        if message:
            print(message.get_short())


if __name__ == "__main__":    ml = MessageLogger()
    ml.create_message(1, "QnA")
    ml.log_request(1, {"content": "Hello, how are you?"})
    ml.log_response(1, {"content": "Thanks, I am fine."})
    ml.create_message(2, "QnA")
    ml.log_request(2, {"content": "What is 1+1?"})
    ml.log_response(1, {"content": "Can you help me with my homework? I have a question about math."})
    ml.log_response(2, {"content": "The answer is 2."})
    ml.log_response(1, {"content": "let's have a look at the math problem together."})
    ml.log_response(1, {"content": "thanks for your help!"})
    print("----- Short Messages -----")
    ml.show_short_messages()
    print("----- Full Messages -----")
    ml.show_messages()