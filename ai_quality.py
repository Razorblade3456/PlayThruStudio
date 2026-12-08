"""Conservative, local screen triage for AI highlight inputs."""
import base64
import math
import re

import activity
import studio

FPS=2
NEGATIVE={
    'loading':'Loading screen','loading screen':'Loading screen',
    'main menu':'Main menu','pause menu':'Pause menu','paused':'Pause menu',
    'transition':'Repeated transition','transition screen':'Repeated transition',
    'black screen':'Black screen',
}
OCR_MARKERS={
    'loading':'Loading screen','loading screen':'Loading screen','loading level':'Loading screen',
    'now loading':'Loading screen','loading resources':'Loading screen','loading please wait':'Loading screen',
    'main menu':'Main menu','return to main menu':'Main menu','back to main menu':'Main menu',
    'pause menu':'Pause menu','game paused':'Pause menu','resume game':'Pause menu',
}


class Meter:
    def __init__(self,fps):
        import cv2
        import numpy as np
        self.cv2,self.np=cv2,np
        self.fps=fps
        self.frames=[]
        self.previous=None

    def feed(self,frame):
        cv2,np=self.cv2,self.np
        mean=float(frame.mean())
        black=mean<18 and np.count_nonzero(frame>=24)<frame.size*.02
        delta=float(cv2.absdiff(self.previous,frame).mean()) if self.previous is not None else 0
        small=cv2.resize(frame,(8,8),interpolation=cv2.INTER_AREA)
        marker=np.round(small/12).astype(np.uint8).tobytes().hex()
        self.frames.append([bool(black),round(delta,2),marker,0])
        self.previous=frame

    def finish(self):
        start=0
        for end in range(1,len(self.frames)+1):
            if end<len(self.frames) and self.frames[end][1]<=.32 and self.frames[end][2]==self.frames[start][2]:continue
            for frame in self.frames[start:end]:frame[3]=(end-start)/self.fps
            start=end
        return dict(fps=self.fps,frames=self.frames)


def scan(source,progress):
    # Older signal caches lack visual quality samples. Fill only that gap.
    import numpy as np
    w,h=128,72
    meter=Meter(FPS)
    def read(pipe):
        while len(raw:=studio.exact_read(pipe,w*h))==w*h:
            meter.feed(np.frombuffer(raw,np.uint8).reshape(h,w))
            if len(meter.frames)%60==0:
                t=(len(meter.frames)-1)/FPS
                progress(min(39,22+17*t/source['duration']),'Checking black frames, holds and transitions')
    progress(22,'Checking black frames, holds and transitions')
    studio.ff_stream(['-threads','2','-i',str(source['path']),'-map',f"0:{source['video_index']}",'-an',
                      '-vf',f'fps={FPS},scale={w}:{h}:flags=area,format=gray','-threads','1','-f','rawvideo','pipe:1'],read)
    return meter.finish()


def negative_label(label):
    return NEGATIVE.get(' '.join(re.findall(r'[a-z]+',label.casefold())))


class Filter:
    def __init__(self,source,frames,lines,power,events,cache,picture,low):
        self.source,self.frames,self.lines,self.power=source,frames["frames"],lines,power
        self.fps=frames["fps"]
        self.events,self.cache,self.picture,self.low=events,cache,picture,low
        from subtitles import tesseract_path
        try:self.ocr=tesseract_path()
        except ValueError:self.ocr=None

    def _screen(self,t):
        import cv2
        import numpy as np
        from subtitles import read_text
        raw=self.picture(self.source,t,self.cache,self.low)
        image=cv2.imdecode(np.frombuffer(base64.b64decode(raw),np.uint8),cv2.IMREAD_GRAYSCALE)
        if image is None:return ''
        activity.stage('Tesseract OCR','Checking a static frame for loading/menu text')
        # Two uniform corroborating frames required. Match whole phrases to
        # avoid inferring a menu from incidental words in the scene.
        return ' '.join(re.findall(r'[a-z]+',read_text(studio,self.ocr,image).casefold()))

    def check(self,a,b,allow_ocr=True):
        local=self.frames[math.ceil(a*self.fps):max(math.ceil(a*self.fps)+1,math.ceil(b*self.fps))]
        if not local:return None
        n=len(local)
        dialogue=any(x[0]<b and a<x[1] and x[2].strip() for x in self.lines)
        audible=max(self.power[int(a):math.ceil(b)],default=0)>=.004
        protected=any(not negative_label(e['label']) and a<=e['t']<b for e in self.events)
        if dialogue or protected:return None
        for event in self.events:
            label=negative_label(event['label'])
            if label and event['score']>=.87 and min(b,event.get('end',event['t']))-max(a,event['t']) >= .55*(b-a):
                return label+' (reference matched)'
        if not audible and sum(f[0] for f in local)/n>=.9:return 'Black screen with no meaningful audio'
        if not audible and sum(f[3]>=12 for f in local)/n>=.85:return 'Prolonged unchanged image with no meaningful audio'
        # Require repeated dark/visible transitions and the same returning image.
        switches=sum(x[0]!=y[0] for x,y in zip(local,local[1:]))
        visible=[f[2] for f in local if not f[0]]
        if not audible and switches>=4 and .25<=sum(f[0] for f in local)/n<=.80 and visible:
            from collections import Counter
            if Counter(visible).most_common(1)[0][1]/len(visible)>=.80:
                return 'Repeated dark transition with no meaningful audio'
        static=sum(f[1]<=.9 for f in local[1:])>=.85*max(1,n-1)
        if allow_ocr and self.ocr and b-a>=2 and static:
            try:
                labels=[]
                for t in (a+(b-a)*.3,a+(b-a)*.7):
                    text=self.cache.get(f'quality/ocr/v1/{self.low}/{t:.3f}',lambda:self._screen(t))
                    label=OCR_MARKERS.get(text)
                    if not label:
                        label=next((reason for phrase,reason in OCR_MARKERS.items() if len(phrase.split())>=2
                                    and ' '+phrase+' ' in ' '+text+' '),None)
                    if not label:break
                    labels.append(label)
                if len(labels)==2 and labels[0]==labels[1]:return labels[0]+' (confirmed on two static frames)'
            except (ValueError,OSError) as exc:
                self.ocr=None
                activity.emit('Tesseract OCR',f'Screen text check unavailable: {exc}','warning')
        return None

