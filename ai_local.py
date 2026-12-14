"""Local AI settings, inference transport and explicit setup actions."""
import activity
import ai_response
import base64
import contextlib
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import sqlite3
import socket
import threading
import time

CATEGORIES = ['Emotional Moments','Goated / Epic Moments','Funny Moments','Action Moments',
              'Cinematic Moments','Relaxing Moments','Powerful Dialogue','Custom']
TYPES = ['Gameplay','Movie','TV Show','Other']
HYBRID = {'Express':(10,2),'Fast':(20,3),'Balanced':(40,4)}
PRESETS = {'Express':('qwen3-vl:2b-instruct',80,2),'Fast':('qwen3-vl:2b-instruct',80,2),'Balanced':('qwen3-vl:4b-instruct',45,3),
           'Deep Analysis':('qwen3-vl:4b-instruct',25,5)}
RATINGS = ['Love It','Decent','Skip']
INFERENCE = dict(requests=0,screenshots=0)
VISION_PACKAGES={'cv2':'OpenCV','numpy':'NumPy'}
WHISPER_PACKAGES={'numpy':'NumPy','faster_whisper':'Faster Whisper','ctranslate2':'CTranslate2',
                  'av':'PyAV','onnxruntime':'ONNX Runtime','tokenizers':'Tokenizers','huggingface_hub':'Hugging Face Hub'}
AI_PACKAGES={**VISION_PACKAGES,'psutil':'psutil','scenedetect':'PySceneDetect'}
PACKAGES={**AI_PACKAGES,**WHISPER_PACKAGES}


def missing_packages(packages=PACKAGES):
    return [label for module,label in packages.items() if importlib.util.find_spec(module) is None]


def repair_message(missing):
    return ('This Python environment is missing: '+', '.join(missing)+'. Run SETUP_WINDOWS.bat in the app folder, then reopen PlayThru Studio. '
            f'Python in use: {sys.executable}')


def require_packages(packages):
    missing=missing_packages(packages)
    if missing:raise ValueError(repair_message(missing))


@contextlib.contextmanager
def database(root):
    root.mkdir(parents=True,exist_ok=True)
    with contextlib.closing(sqlite3.connect(root/'ai.sqlite3',timeout=15)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY,title TEXT,category TEXT,rating TEXT)")
        yield db


def preferences(root):
    with database(root) as db:
        cfg=dict(db.execute("SELECT k,v FROM kv"))
        rows=[dict(id=i,title=t,category=c,rating=r) for i,t,c,r in db.execute("SELECT * FROM feedback ORDER BY rowid DESC")]
    return dict(storage=cfg.get('storage',str(root/'ai')),model=cfg.get('model',''),feedback=rows)


def configure(root,d):
    action=d.get('action')
    with database(root) as db:
        if action=='settings':
            model=str(d.get('model','')).strip()
            if model: validate_name(model)
            storage=Path(d.get('storage') or root/'ai').expanduser()
            if not storage.is_absolute() or str(storage).startswith(('\\\\','//')):
                raise ValueError('Choose an absolute local storage folder.')
            storage.mkdir(parents=True,exist_ok=True)
            db.executemany("INSERT OR REPLACE INTO kv VALUES (?,?)",[('storage',str(storage)),('model',model)])
        elif action=='feedback':
            if d.get('rating') not in RATINGS or d.get('category') not in CATEGORIES or not re.fullmatch('[0-9a-f]{32}',str(d.get('id',''))):
                raise ValueError('Invalid clip feedback.')
            db.execute("INSERT OR REPLACE INTO feedback VALUES (?,?,?,?)",(d['id'],str(d.get('title',''))[:100],d['category'],d['rating']))
        elif action=='reset':db.execute("DELETE FROM feedback")
        else:raise ValueError('Unknown AI preference.')
    return preferences(root)


def validate_name(name):
    if not re.fullmatch(r'[\w./:-]{1,130}',name) or 'cloud' in name.lower():
        raise ValueError('Choose an installed local vision model.')


def rpc(endpoint,body=None,timeout=120,cancel=None):
    conn=http.client.HTTPConnection('127.0.0.1',int(os.environ.get('PLAYTHRU_OLLAMA_PORT','11434')),timeout=timeout)
    done=None
    try:
        conn.request('POST' if body is not None else 'GET','/api/'+endpoint,
                     json.dumps(body).encode() if body is not None else None,{'Content-Type':'application/json'})
        if endpoint=='generate' and body and body.get('prompt'):
            name=body['model']
            activity.stage('Ollama / Qwen',f'{name} is evaluating evidence')
            activity.emit('Ollama / Qwen',body['prompt'],'prompt',model=name)
            for pic in body.get('images',()):
                activity.emit('Ollama / Qwen','Screenshot supplied to the model','screenshot',image=pic)
        if cancel is not None and conn.sock is not None:
            done=threading.Event()
            stream_socket=conn.sock
            def stop():
                while not done.wait(.15):
                    if cancel.is_set():
                        try:stream_socket.shutdown(socket.SHUT_RDWR)
                        except OSError:pass
                        return
            threading.Thread(target=stop,daemon=True).start()
        reply=conn.getresponse()
        if reply.status!=200:
            error=f'Ollama HTTP {reply.status}: '+reply.read(4096).decode(errors='replace')[:450]
            if any(x in error.lower() for x in ('out of memory','requires more system memory','failed to allocate')):
                raise ValueError(error)
            raise ai_response.ServiceError(error)
        limit=8*1024*1024
        if body and body.get('stream') is True and endpoint=='generate':
            def records():
                total=0;parts=[];last=time.monotonic()
                try:
                    while row:=reply.readline(limit+1):
                        total+=len(row)
                        if total>limit:raise ai_response.ResponseError('Ollama stream exceeded the response limit')
                        if not row.strip():continue
                        record=ai_response.parse(row)
                        if isinstance(record,dict):
                            fragment=record.get('response')
                            if isinstance(fragment,str):parts.append(fragment)
                            now=time.monotonic()
                            if parts and (record.get('done') or now-last>=.18):
                                activity.emit('Ollama / Qwen',''.join(parts),'response')
                                parts.clear();last=now
                        yield record
                finally:
                    if parts:activity.emit('Ollama / Qwen',''.join(parts),'response')
            try:return ai_response.assemble(records())
            except (OSError,http.client.HTTPException) as exc:
                raise ai_response.ResponseError(f'Ollama stream interrupted: {exc}') from exc
        raw=reply.read(limit+1)
        if len(raw)>limit:raise ai_response.ResponseError('Ollama response exceeded the response limit')
        return ai_response.parse(raw)
    except (OSError,http.client.HTTPException) as exc:
        raise ai_response.ServiceError('Local Ollama is unavailable or timed out. Start Ollama and check AI Setup.') from exc
    finally:
        if done is not None:done.set()
        conn.close()


def local_model(name):
    validate_name(name)
    tags=rpc('tags',timeout=5)['models']
    tag=next((t for t in tags if t['name']==name),None)
    if not tag:raise ValueError(f'{name} is missing. Install it from AI Setup.')
    info=rpc('show',{'model':name},10)
    if info.get('remote_model') or info.get('remote_host') or 'vision' not in info.get('capabilities',[]):
        raise ValueError('Select a locally stored model with image input.')
    return tag['digest']


def unload_models(keep=None,required=True):
    try:
        for loaded in rpc('ps',timeout=3)['models']:
            name=loaded['name']
            if name!=keep:
                rpc('generate',dict(model=name,keep_alive=0,stream=False),15)
        remaining=[m['name'] for m in rpc('ps',timeout=3)['models'] if m['name']!=keep]
        if remaining:raise ValueError('Ollama is still using another model. Finish other Ollama requests and retry.')
    except ValueError:
        if required:raise


def resources():
    import psutil
    ram=psutil.virtual_memory()
    snapshot=dict(available=ram.available,total=ram.total,loaded=[],ollama=False,gpu_used=dedicated_gpu_usage())
    try:
        loaded=rpc('ps',timeout=1)['models']
        snapshot.update(loaded=[dict(name=m['name'],size=m.get('size'),vram=m.get('size_vram')) for m in loaded],ollama=True)
    except ValueError:pass
    return snapshot


def dedicated_gpu_usage():
    counter=activity.windows_counter(r'\GPU Adapter Memory(*)\Dedicated Usage')
    if counter is None:return None
    try:
        values=counter.read()
        return round(sum(value for _,value in values)) if values else None
    finally:counter.close()


def generate(name,prompt,images=(),schema=None,low=False,screenshots=None,budget=320):
    unload_models(keep=name)
    data=dict(model=name,prompt=prompt,stream=True,think=False,keep_alive='5m',
              options=dict(temperature=0,num_ctx=3072 if low else 4096,num_batch=64 if low else 128,num_predict=budget,seed=1))
    if images:data['images']=list(images)
    if schema:data['format']=schema
    INFERENCE['requests']+=1
    INFERENCE['screenshots']+=len(images) if screenshots is None else screenshots
    reply=rpc('generate',data,300)
    activity.emit('Ollama / Qwen',f'Finished with {reply.get("done_reason","unknown")} · {reply.get("eval_count", "?")} output tokens','detail')
    if not reply.get('response','').strip() and not schema:raise ai_response.ResponseError('Ollama returned an empty answer.')
    return reply


def hardware():
    import platform
    result=dict(cpu=platform.processor(),threads=os.cpu_count(),gpus=[])
    if importlib.util.find_spec('psutil'):
        import psutil
        result.update(ram=psutil.virtual_memory().total,available=psutil.virtual_memory().available,cores=psutil.cpu_count(logical=False))
    if os.name=='nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
                result['cpu']=winreg.QueryValueEx(key,'ProcessorNameString')[0].strip()
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}') as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    sub=winreg.EnumKey(key,i)
                    if not sub.isdigit():continue
                    with winreg.OpenKey(key,sub) as adapter:
                        try:
                            size=winreg.QueryValueEx(adapter,'HardwareInformation.qwMemorySize')[0]
                            result['gpus'].append(dict(name=winreg.QueryValueEx(adapter,'DriverDesc')[0],vram=size))
                        except OSError:pass
        except OSError:pass
    return result


def status(root):
    cfg=preferences(root)
    result=dict(**cfg,hardware=hardware(),missing=missing_packages(),python=sys.executable,
                whisper=all((Path(cfg['storage'])/'whisper-small'/f).is_file() for f in ('model.bin','tokenizer.json','config.json')),
                installed=bool(shutil.which('ollama') or (Path.home()/'AppData/Local/Programs/Ollama/ollama.exe').is_file()),
                models=[],running=False,loaded=[])
    try:
        result.update(version=rpc('version',timeout=2)['version'],running=True,installed=True)
        result['models']=[m['name'] for m in rpc('tags')['models'] if 'cloud' not in m['name']]
        result['loaded']=rpc('ps')['models']
    except ValueError as exc:result['error']=str(exc)
    return result


def probe_model(name):
    require_packages(VISION_PACKAGES)
    import cv2
    import numpy as np
    local_model(name)
    pic=np.zeros((128,128,3),np.uint8)
    pic[:,:,2]=255
    img=base64.b64encode(cv2.imencode('.png',pic)[1]).decode()
    start=time.monotonic()
    try:
        return _probe(name,img,start)
    finally:unload_models(required=False)


def _probe(name,img,start):
    first=generate(name,'Reply with just the result of 13 plus 8.')
    second=generate(name,'What single color fills this image? Answer in one word.',[img])
    text_ok=bool(re.search(r'\b21\b',first['response']))
    vision_ok='red' in second['response'].lower()
    loaded=next((m for m in rpc('ps')['models'] if m['name']==name),{})
    return dict(model=name,text_ok=text_ok,image_ok=vision_ok,text=first['response'][:120],
                image=second['response'][:120],seconds=round(time.monotonic()-start,2),
                size=loaded.get('size'),vram=loaded.get('size_vram'),
                tokens_per_second=round(second.get('eval_count',0)*1e9/max(1,second.get('eval_duration',1)),1))


def install_model(root,name):
    if name=='whisper-small':
        from huggingface_hub import snapshot_download
        dest=Path(preferences(root)['storage'])/'whisper-small'
        snapshot_download('Systran/faster-whisper-small',local_dir=str(dest),
                          allow_patterns=['config.json','model.bin','tokenizer.json','vocabulary.txt','preprocessor_config.json'])
    elif name in {x[0] for x in PRESETS.values()}:
        rpc('pull',{'model':name,'stream':False},3600)
    else:raise ValueError('Unknown setup model.')
    return {'installed':name}


def options(d):
    cats=d.get('categories',[])
    if not isinstance(cats,list) or not cats or any(c not in CATEGORIES for c in cats):
        raise ValueError('Select at least one detection category.')
    content=d.get('content');preset=d.get('preset')
    if content not in TYPES or preset not in PRESETS:raise ValueError('Invalid content type or preset.')
    seconds=float(d.get('duration',30));count=int(d.get('count',3))
    if not 1<=seconds<=300 or not 1<=count<=12:raise ValueError('Choose 1–12 clips and 1–300 seconds.')
    instructions=str(d.get('instructions','')).strip()
    if len(instructions)>2000 or ('Custom' in cats and not instructions):
        raise ValueError('Enter custom instructions of up to 2,000 characters.')
    result=dict(categories=list(dict.fromkeys(cats)),content=content,preset=preset,duration=seconds,count=count,instructions=instructions)
    if 'natural_ending' in d:result['natural_ending']=d['natural_ending'] is True
    if preset in HYBRID:
        default_count,default_frames=HYBRID[preset]
        candidates=int(d.get('candidate_count',default_count));frames=int(d.get('frame_count',default_frames))
        if not 1<=candidates<=60 or not 1<=frames<=6:raise ValueError('Choose 1–60 candidates and 1–6 screenshots per candidate.')
        speech=d.get('speech_mode','auto')
        if speech not in ('auto','first','off'):raise ValueError('Invalid dialogue screening setting.')
        result.update(candidate_count=candidates,frame_count=frames,speech_mode=speech,reference=str(d.get('reference') or ''))
    return result

