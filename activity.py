"""Bounded in-memory job telemetry and process-local event forwarding."""
from collections import deque, OrderedDict
from contextlib import contextmanager
import os
import threading
import time

MAX_EVENTS=100
MAX_IMAGES=3
MAX_IMAGE_SIZE=384*1024
_context=threading.local()
_lock=threading.Lock()
_jobs=OrderedDict()


@contextmanager
def capture(sink):
    previous=getattr(_context,'sink',None)
    _context.sink=sink
    try:yield
    finally:_context.sink=previous


def emit(tool,message,kind='detail',**fields):
    sink=getattr(_context,'sink',None)
    if sink is not None:sink(dict(tool=tool,message=str(message),kind=kind,**fields))


def stage(tool,message):
    emit(tool,message,'stage')


class Monitor:
    def __init__(self):
        self.events=deque(maxlen=MAX_EVENTS)
        self.images=deque(maxlen=MAX_IMAGES)
        self.counter=0
        self.hits=0
        self.search=None
        self.regions=None
        self.started=time.monotonic()
        self.finished=None
        self.tool='Python'
        self.task='Starting'
        self.progress=0
        self.status='running'
        self.lock=threading.Lock()
        self.cleaner_eta=None
        self.is_cleaner=False
        self.cleaner_export=None

    def add(self,event):
        with self.lock:
            message=str(event['message'])
            if len(message)>8192:message=message[:8160]+'… [activity text shortened]'
            item={**event,'message':message,
                  'sequence':self.counter+1,'time':time.time()}
            self.counter+=1
            if item['kind']=='cleaner_eta':
                self.is_cleaner=True
                self.cleaner_eta=item['remaining']
                return
            if item['kind']=='cleaner_export':
                self.cleaner_export={key:item[key] for key in ('method','path')}
                return
            if item['kind']=='stage':self.tool=item['tool']
            if item['kind']=='cache':self.hits+=1
            if item['kind']=='search_counts':
                self.search=item['counts']
                return
            if item['kind']=='regions':
                self.regions=dict(regions=item['regions'],duration=item['duration'])
                return
            image=item.pop('image',None)
            if isinstance(image,str) and len(image)<=MAX_IMAGE_SIZE:
                image_item=dict(sequence=self.counter,time=item['time'],image=image)
                if 'cleaner_frame' in item:image_item['cleaner_frame']=item.pop('cleaner_frame')
                self.images.append(image_item)
            elif image:
                item['message']+=' · preview omitted at the size limit'
            self.events.append(item)

    def update(self,p,msg):
        with self.lock:
            changed=self.task!=msg
            self.task=msg
            self.progress=max(0,min(100,round(p)))
        if changed:self.add(dict(tool='Python',message=msg,kind='progress'))

    def finish(self,status,message):
        with self.lock:
            self.status=status
            self.task=message
            self.finished=time.monotonic()
            if status=='done':self.progress=100
        self.add(dict(tool='Python',message=message,kind='detail' if status=='done' else 'warning' if status=='cancelled' else 'error'))

    def snapshot(self,after):
        with self.lock:
            elapsed=(self.finished or time.monotonic())-self.started
            remaining=None
            if self.status=='running':
                if self.is_cleaner:remaining=self.cleaner_eta
                elif elapsed>=3 and 5<=self.progress<100:remaining=elapsed*(100-self.progress)/self.progress
            return dict(events=[e for e in self.events if e['sequence']>after],cursor=self.counter,
                        images=[item for item in self.images if item['sequence']>after],
                        cache_hits=self.hits,search=self.search,regions=self.regions,tool=self.tool,task=self.task,progress=self.progress,status=self.status,
                        elapsed=round(elapsed,1),remaining=round(remaining,1) if remaining is not None else None,
                        cleaner_export=self.cleaner_export)


def begin(job):
    monitor=Monitor()
    with _lock:
        _jobs[job]=monitor
        while len(_jobs)>3:_jobs.popitem(last=False)
    return monitor


def find(job):
    with _lock:return _jobs.get(job)


_resource_lock=threading.Lock()
_resource_time=0
_resources={}
_cpu_previous=None
_gpu_query=None
_gpu_checked=False


def resources():
    global _resource_time,_resources,_cpu_previous,_gpu_query,_gpu_checked
    with _resource_lock:
        now=time.monotonic()
        if now-_resource_time<1.25:return _resources
        import ai_local
        try:sample=ai_local.resources()
        except ImportError:
            sample=dict(available=None,total=None,loaded=[],gpu_used=ai_local.dedicated_gpu_usage(),ollama=False)
            try:
                sample['loaded']=ai_local.rpc('ps',timeout=1)['models']
                sample['ollama']=True
            except (ValueError,KeyError):pass
        try:
            import psutil
            now_cpu=psutil.cpu_times()._asdict()
            total=sum(v for k,v in now_cpu.items() if k not in ('guest','guest_nice'))
            idle=now_cpu.get('idle',0)+now_cpu.get('iowait',0)
            sample['cpu']=None
            if _cpu_previous and total>_cpu_previous[0]:
                sample['cpu']=round(100*max(0,min(1,1-(idle-_cpu_previous[1])/(total-_cpu_previous[0]))),1)
            _cpu_previous=(total,idle)
        except ImportError:sample['cpu']=None
        if not _gpu_checked:
            _gpu_query=windows_counter(r'\GPU Engine(*)\Utilization Percentage')
            _gpu_checked=True
        engines={}
        for name,value in _gpu_query.read() if _gpu_query else ():
            _,sep,engine=name.partition('_luid_')
            if sep:engines[engine]=engines.get(engine,0)+value
        sample['gpu_busy']=round(min(100,max(engines.values())),1) if engines else None
        _resources=sample
        _resource_time=now
        return sample


def windows_counter(path):
    if os.name!='nt':return None
    import ctypes as c
    from ctypes import wintypes as w

    class Value(c.Structure):
        _fields_=[('status',w.DWORD),('value',c.c_double)]

    class Item(c.Structure):
        _fields_=[('name',w.LPWSTR),('reading',Value)]

    try:pdh=c.WinDLL('pdh')
    except OSError:return None
    query=w.HANDLE();counter=w.HANDLE()
    if pdh.PdhOpenQueryW(None,0,c.byref(query)):return None
    if pdh.PdhAddEnglishCounterW(query,path,0,c.byref(counter)):
        pdh.PdhCloseQuery(query)
        return None

    class Counter:
        def read(self):
            if pdh.PdhCollectQueryData(query):return []
            size=w.DWORD();count=w.DWORD();fmt=0x200|0x8000
            pdh.PdhGetFormattedCounterArrayW(counter,fmt,c.byref(size),c.byref(count),None)
            if not size.value:return []
            buffer=c.create_string_buffer(size.value)
            if pdh.PdhGetFormattedCounterArrayW(counter,fmt,c.byref(size),c.byref(count),buffer):return []
            return [(i.name,i.reading.value) for i in c.cast(buffer,c.POINTER(Item))[:count.value] if i.reading.status in (0,1)]

        def close(self):
            pdh.PdhCloseQuery(query)

    return Counter()
