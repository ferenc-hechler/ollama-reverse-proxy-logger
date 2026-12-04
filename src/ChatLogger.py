import time
from typing import List
from utils import fmtTime



class Message:
    def __init__(self, content, sender=None, timestamp=None):
        self._sender = sender
        self._content = content
        self._timestamp = timestamp if timestamp else time.time()


class Chat:
    def __init__(self, id, timestamp=None):
        self._id = id
        self._messages:List[Message] = []
        self._timestamp = timestamp if timestamp else time.time()
    
    def add_message(self, message:Message):
        self._messages.append(message)
    
    def show_chat(self):
        print(f"Chat ID: {self._id}, Timestamp: {self._timestamp}")
        for message in self._messages:
            sender = f" {message._sender}" if message._sender else ""
            print(f"[{fmtTime(message._timestamp)}]{sender}: {message._content}")
    


class ChatLogger:
    def __init__(self):
        self._chats = {}
    
    def log_message(self, id, content, sender=None, timestamp=None):
        chat = self._chats.get(id, None)
        if chat is None:
            chat = Chat(id, timestamp)
            self._chats[id] = chat
        chat.add_message(Message(content, sender, timestamp))
        
    def show_chats(self):
        for chat_id, chat in self._chats.items():
            chat.show_chat()



if __name__ == "__main__":    cl = ChatLogger()
    cl.log_message(1, "Hello, how are you?")
    cl.log_message(1, "Thanks, I am fine.")
    cl.log_message(2, "What is 1+1?")
    cl.log_message(1, "Can you help me with my homework?")
    cl.log_message(2, "The answer is 2.")
    cl.show_chats()
