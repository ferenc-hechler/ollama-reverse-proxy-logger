from typing import Dict
import json

class JSONStream:
    def __init__(self):
        self._text = ""
        self._next = None
        self._parsed = True
        self._leftover_data = None

    def has_next(self) -> bool:
        self._parse_next()
        return self._next is not None

    def next(self) -> Dict:
        self._parse_next()
        if self._next is None:
            raise StopIteration("No more JSON objects in the stream.")
        result = self._next
        self._next = None
        self._parsed = False
        return result

    def add_data(self, data):
        if isinstance(data, bytes):
            if self._leftover_data is not None:
                data = self._leftover_data + data
                self._leftover_data = None
            txt = None
            try:
                txt = data.decode("utf-8")
            except UnicodeDecodeError as e:
                if e.reason == 'unexpected end of data':
                    pos = e.start
                    if (pos >= len(data)-3):
                        self._leftover_data = data[pos:]
                        data = data[:pos]
                        txt = data.decode("utf-8")
                if txt is None:
                    txt = data.decode("latin-1", errors="replace")
        else:
            txt = str(data)
        self._text = self._text + txt
        self._parsed = False
        
    def _parse_next(self):
        if self._next is not None:
            return
        if self._parsed:
            return
        self._parsed = True
        try:
            json_text = self._text
            if json_text.lstrip().startswith('data:'):
                json_text = json_text.lstrip()[5:]
            valid_json = json.loads(json_text)
            self._next = valid_json
            self._text = ""
        except json.JSONDecodeError as e:
            #print(f"---\nJSONDecodeError: '{e.msg}' at position {e.pos}. '{json_text[:e.pos].replace(chr(10), '⏎').replace(chr(13), '␍')}' is valid JSON. Remaining text: '{json_text[e.pos:999].replace(chr(10), '⏎').replace(chr(13), '␍')}'\n")
            if e.msg == "Extra data":
                valid_json = json.loads(json_text[:e.pos])
                self._text = json_text[e.pos:]
                self._parsed = False
                self._next = valid_json
                #print(f"A: '{json.dumps(self._next)}', '{self._text[:999].replace(chr(10), '⏎').replace(chr(13), '␍')}'")
                return
            if e.msg == "Expecting value":
                ok_json = json_text[:e.pos]
                fail_json = json_text[e.pos:]
                if ok_json.strip() == "[" and fail_json.strip().startswith("DONE]"):
                    # remove [DONE] message from the stream and continue parsing
                    end_pos = json_text.find("]")
                    self._text = json_text[end_pos+1:]
                    self.parsed = False
                    #print(f"B: '{json.dumps(self._next)}', '{self._text[:999].replace(chr(10), '⏎').replace(chr(13), '␍')}'")
                    self._parse_next()
                    return
            # maybe incomplete JSON, do nothing and wait for more data
            #print(f"C: {self._next}, '{self._text[:999].replace(chr(10), '⏎').replace(chr(13), '␍')}'")
        
    def __iter__(self):
        """Macht das Objekt selbst zu einem Iterator."""
        return self

    def __next__(self):
        """Implementiert das Iterator-Protokoll durch Weiterleitung an next()."""
        return self.next()
    

if __name__ == '__main__':
    js = JSONStream()
    js.add_data('  \r\n  \t {')
    print("in work expected: ", js.has_next())  # False
    js.add_data('"name": "John",  \r\n  ')
    print("in work expected: ", js.has_next())  # False
    js.add_data('"age":   30')
    print("in work expected: ", js.has_next())  # False
    js.add_data('}{}')
    print("OK expected: ", js.has_next())  # True
    print(js.next())  # {'name': 'John', 'age': 30}
    print(js.next())  # {}
    try:
        print(js.next())  # StopIteration
    except StopIteration as e:
        print("StopIteration raised as expected:", e)
        
    js.add_data('{"name": "Alice"}\n{"name": \n')
    js.add_data('"Bob"}\n{"name": "Charly"}\n')
    for d in js:
        print(d)
    print("Finished iterating over JSONStream.")
    for d in js:
        print(d)
    bs = '123🚀56'.encode('utf-8')
    print("Encoded bytes:", bs)
    txt = bs.decode('utf-8')
    print("Decoded text:", txt)
    txt = bs[:8].decode('utf-8')
    print("Decoded text:", txt)
    try:
        txt = bs[:6].decode('utf-8')
    except UnicodeDecodeError as e:
        if e.reason == 'unexpected end of data':
            pos = e.start
            print(f"Caught expected UnicodeDecodeError due to incomplete byte sequence at position {pos}.")
            txt = bs[:e.start].decode('utf-8')
            print("partial text:", txt)
        else:
            print("UnicodeDecodeError:", e)
    text = '{"a": "123🚀56"}'
    data = text.encode('utf-8')
    for i in range(len(data)+1):
        js = JSONStream()
        js.add_data(data[:i])
        print(f"Added first {i} bytes, has_next: {js.has_next()}")
        js.add_data(data[i:])
        print(f"Added remaining bytes, has_next: {js.has_next()}")
        if js.has_next():
            print(js.next())
    
    