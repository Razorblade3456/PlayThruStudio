"""Optional streaming benchmark (requires psutil). Supply a recording and sample frame for a real HUD check."""
import argparse
import threading
import time
import psutil
from test_references import Path, tempfile, refs, studio, screenshot, reference, subprocess, cv2, np


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--replay',type=Path)
    args=ap.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        if args.replay:
            path=args.replay
            raw=subprocess.check_output([studio.tool('ffmpeg'),'-v','error','-ss','10','-i',str(path),'-frames:v','1','-vf','scale=960:-2','-c:v','png','-f','image2pipe','-'])
            img=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
            data=reference(img,label='HUD portrait',crop=[601/640,10/360,23/640,23/360],region=[.85,0,.15,.22])
        else:
            path=root/'twenty-minutes.mkv'
            subprocess.run([studio.tool('ffmpeg'),'-v','error','-f','lavfi','-i','color=c=navy:s=640x360:r=5:d=1200','-c:v','libx264','-threads','2','-preset','ultrafast',str(path)],check=True)
            data=reference(screenshot())
        source=studio.source_for(studio.import_source(path)['id'])
        ratio=min(1,960/max(source['width'],source['height']))
        w,h=[round(source[k]*ratio) for k in ('width','height')]
        with refs.database(root) as db:
            refs.change(db,data)
            opts,templates=refs.prepare(db,'valorant',w,h)
        proc=psutil.Process(); samples=[]; stop=threading.Event()
        def measure():
            while not stop.is_set():
                total=proc.memory_info().rss
                for p in proc.children(recursive=True):
                    try: total+=p.memory_info().rss
                    except psutil.NoSuchProcess: pass
                samples.append(total/1024**2);stop.wait(.2)
        t=threading.Thread(target=measure);t.start();start=time.perf_counter()
        try:
            result=refs.scan(studio,source,(opts,templates,w,h),6,None,lambda *args:None)
        finally:
            stop.set();t.join()
        print(f"{source['width']}x{source['height']}, {source['duration']:.1f}s in {time.perf_counter()-start:.1f}s; Python + FFmpeg peak RSS {max(samples):.1f} MiB; quarter/three-quarter RSS {samples[len(samples)//4]:.1f}/{samples[3*len(samples)//4]:.1f} MiB")
        print(len(result['events']),'events; first five:',result['events'][:5])
        if not args.replay:assert not result['events']
        else:assert result['events']

if __name__=='__main__':main()

