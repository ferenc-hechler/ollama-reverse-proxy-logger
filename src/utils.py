import time
import datetime


def pretty_seconds(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.1f}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    if seconds < 3600:
        minutes = int(seconds // 60)
        seconds = int(seconds) % 60
        return f"{minutes}:{seconds:02}m"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        seconds = int(seconds) % 60
        return f"{hours}:{minutes:02}:{seconds:02}h"

def pretty_bytes(size: int) -> str:
    if size < 1024:
        return f"{size}b"
    if size < 1024 * 1024:
        return f"{size/1024:.1f}kb"
    if size < 1024 * 1024 * 1024:
        return f"{size/1024/1024:.1f}Mb"
    return f"{size/1024/1024/1024:.1f}Gb"

class StopWatch:
    def __init__(self):
        self._start = time.time()
        self._last_stop = self._start

    def seconds(self) -> float:
        self._last_stop = time.time()
        return self._last_stop - self._start
    
    def duration(self) -> str:
        return pretty_seconds(self.seconds())

def padl(text:str, length:int) -> str:
    return text.rjust(length)
   
def padr(text:str, length:int) -> str:
    return text.ljust(length)
   
def fmtTimestamp(timestamp:float) -> str:
    return datetime.datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M:%S.%f")[:-3]

def fmtTime(timestamp:float) -> str:
    # return time.strftime("%H:%M:%S", time.localtime(timestamp))
    return datetime.datetime.fromtimestamp(timestamp).strftime("%H:%M:%S.%f")[:-3]

def fmtDate(timestamp:float) -> str:
    return time.strftime("%d.%m.%Y", time.localtime(timestamp))

def fmtSortableTimestamp(timestamp:float) -> str:
    return time.strftime("%Y%m%d_%H%M%S", time.localtime(timestamp))

def shorten(text:str, max_len:int=70) -> str:
    if len(text) <= max_len:
        return text
    if len(text) <= 6:
        return text[:max_len]
    return text[:(max_len-3)//2] + "..." + text[-(max_len-3)//2:]
    

if __name__ == "__main__":    sw = StopWatch()
    time.sleep(0.5)
    print(sw.duration())
    time.sleep(5)
    print(sw.duration())
    time.sleep(5)
    sw._start = sw._start - 45
    print(sw.duration())
    time.sleep(5)
    sw._start = sw._start - 45
    print(sw.duration())
    sw._start = sw._start - 3600
    time.sleep(1)
    print(sw.duration())
    
    