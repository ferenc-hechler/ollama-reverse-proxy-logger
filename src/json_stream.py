from typing import Dict

class JSONStream:
    def __init__(self):
        self.text = ""
        self.next = None

    def has_next(self) -> bool:
        return self.next is not None

    def next(self) -> Dict:
        return self.data is not None

    def add_data(self, data: str):
        if isinstance(data, bytes):
            try:
                txt = data.decode("utf-8")
            except UnicodeDecodeError:
                txt = data.decode("latin-1", errors="replace")
        else:
            txt = data
        self.text = (self.text or "") + txt
        
        
        


if __name__ == '__main__':
    js = JSONStream()
    js.add_data('{')
    print("in work expected: ", js.has_next())  # False
    js.add_data('"name": "John",')
    print("in work expected: ", js.has_next())  # False
    js.add_data('"age": 30')
    print("in work expected: ", js.has_next())  # False
    js.add_data('}')
    print("OK expected: ", js.has_next())  # True
    print(js.next())  # {'name': 'John', 'age': 30}