"""Single cancellable worker process. SQLite commits only completed cache entries."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

import activity
import ai_local


class Cancelled(Exception):pass


class MemoryPressure(Exception):pass


MIB=1024**2
FALLBACK='qwen3-vl:2b-instruct'


def available_ram():
    import psutil
    return psutil.virtual_memory().available


def run(source,data,audio,folder,progress,cancel):
    cfg=ai_local.preferences(folder)
    data.setdefault('_feedback_snapshot',cfg['feedback'][:40])
    opts={**data}
    target=cfg['model'] or ai_local.PRESETS[data['preset']][0]
    if cancel.is_set():raise Cancelled('Analysis cancelled.')
    try:
        try:
            ai_local.local_model(target)
            ai_local.unload_models()
        except (ValueError,KeyError,TypeError) as exc:
            if any(word in str(exc).lower() for word in ('out of memory','requires more system memory','failed to allocate')):raise
            opts['ai_unavailable']='Ollama could not load the selected vision model. Check AI Setup and retry.'
            opts['diagnostic']=str(exc)
            return run_worker(source,opts,audio,folder,progress,cancel)
        fallback=''
        available=available_ram()
        if target.startswith('qwen3-vl:4b') and available<4608*MIB:
            fallback='Available RAM is below 4.5 GiB. Switched to Qwen3-VL 2B.'
            target=FALLBACK
        retries=0
        while True:
            if available_ram()<1536*MIB:
                progress(1,'Waiting for at least 1.5 GiB of free RAM before analysis.')
                wait_for_memory(cancel)
            if cancel.is_set():raise Cancelled('Analysis cancelled. Completed cache entries were saved.')
            if fallback:
                ai_local.local_model(target)
                progress(1,fallback+' Resuming from cache.')
            opts.update(resolved_model=target,low_memory=bool(data.get('low_memory') or fallback))
            try:
                def report(value,message):
                    progress(value,f'{fallback} {message}' if fallback else message)
                result=run_worker(source,opts,audio,folder,report,cancel)
                if fallback:result['fallback']=fallback
                return result
            except (ValueError,MemoryPressure) as exc:
                if isinstance(exc,ValueError) and not (target!=FALLBACK and any(word in str(exc).lower() for word in ('out of memory','requires more system memory','failed to allocate'))):
                    raise
                retries+=1
                ai_local.unload_models()
                if retries>2:raise ValueError('Memory pressure persists. Completed analysis can resume from cache after freeing RAM.')
                if target!=FALLBACK:
                    fallback='Memory pressure interrupted the larger model. Switched to Qwen3-VL 2B.'
                    target=FALLBACK
                progress(1,(fallback+' ' if fallback else '')+'Waiting for at least 1.5 GiB of free RAM.')
                wait_for_memory(cancel)
    finally:
        ai_local.unload_models(required=False)


def wait_for_memory(cancel):
    deadline=time.monotonic()+60
    while available_ram()<1536*MIB:
        if cancel.wait(.5):raise Cancelled('Analysis cancelled. Completed cache entries were saved.')
        if time.monotonic()>=deadline:raise ValueError('Memory did not recover. Free RAM and Analyze again to resume from cache.')


def run_worker(source,data,audio,folder,progress,cancel):
    import psutil
    import studio
    msg=dict(source={**source,'path':str(source['path'])},options=data,audio=audio,folder=str(folder),ffmpeg=studio.tool('ffmpeg'))
    proc=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve())],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,text=True,encoding='utf-8',creationflags=studio.CREATE_FLAGS,
                          env={**os.environ,'PYTHONIOENCODING':'utf-8','HF_HUB_OFFLINE':'1','HF_HUB_DISABLE_TELEMETRY':'1'})
    responses=queue.Queue()
    def read():
        try:
            for line in proc.stdout:responses.put(line)
        finally:responses.put(None)
    reader=threading.Thread(target=read,daemon=True)
    reader.start()
    try:
        proc.stdin.write(json.dumps(msg));proc.stdin.close()
        pressure=None
        early_pressure=None
        stage='Starting'
        while not cancel.is_set():
            available=available_ram()
            now=time.monotonic()
            pressure=(pressure if pressure is not None else now) if available<250*MIB else None
            early_pressure=(early_pressure if early_pressure is not None else now) if available<896*MIB else None
            if pressure is not None and now-pressure>=1.75:
                raise ValueError('AI analysis stopped because available system RAM fell below 250 MiB. Close other apps or choose Fast. Completed cache entries are safe.')
            if early_pressure is not None and now-early_pressure>=.75 and available>=250*MIB:
                raise MemoryPressure(stage)
            try:line=responses.get(timeout=.25)
            except queue.Empty:continue
            if line is None:raise ValueError('AI worker exited unexpectedly. Check available RAM and try Fast.')
            event=json.loads(line)
            if 'activity' in event:
                activity.emit(**event['activity'])
                continue
            if 'error' in event:raise ValueError(event['error'])
            if 'result' in event:return event['result']
            stage=event['message']
            progress(event['progress'],stage)
        raise Cancelled('Analysis cancelled. Completed cache entries were saved.')
    finally:
        if proc.poll() is None:
            try:
                parent=psutil.Process(proc.pid)
                children=parent.children(recursive=True)
                parent.kill()
                for child in children:
                    try:child.kill()
                    except psutil.NoSuchProcess:pass
            except psutil.NoSuchProcess:pass
        proc.wait();reader.join();proc.stdout.close()
        if not proc.stdin.closed:proc.stdin.close()


if __name__=='__main__':
    try:
        import ai_analysis
        import studio
        request=json.load(sys.stdin)
        if sys.argv[1:]!=['speech']:
            import ai_response
            ai_response.setup(Path(request['folder'])/'cache')
            if request['options'].get('diagnostic'):ai_response.log.warning('stage=model setup error=%s',request['options']['diagnostic'])
        studio.TOOLS['ffmpeg']=request['ffmpeg']
        def report(p,msg):print(json.dumps(dict(progress=p,message=msg)),flush=True)
        with activity.capture(lambda event:print(json.dumps({'activity':event}),flush=True)):
            if sys.argv[1:]==['speech']:
                import contextlib
                folder=Path(request['storage'])
                with contextlib.closing(ai_analysis.Cache(folder,request['source'])) as cache:
                    speech=ai_analysis.speech(request['source'],request['audio'],folder,cache,report,request['low'],request.get('spans'))
                    print(json.dumps(dict(speech=speech,hits=cache.hits)))
            else:
                started=time.monotonic()
                value=ai_analysis.analyze(Path(request['folder']),request['source'],request['options'],request['audio'],report)
                value['inference']={**ai_local.INFERENCE,'seconds':round(time.monotonic()-started,2)}
                print(json.dumps(dict(result=value)))
    except Exception as exc:
        if sys.argv[1:]!=['speech']:
            import ai_response
            ai_response.log.exception('stage=worker uncaught failure')
        if isinstance(exc,json.JSONDecodeError):
            message='An analysis component returned incomplete data. See the local AI diagnostics log.'
        else:message=str(exc) or 'Insufficient memory. Try Fast or close other applications.'
        print(json.dumps(dict(error=message)))

