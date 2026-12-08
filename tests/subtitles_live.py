"""Optional real Whisper, OCR and rendered-pixel checks."""
import json
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

import cv2
import numpy as np

from ai_fixture import create,studio
import subtitles


def ocr_fixture(path):
    args=[studio.tool('ffmpeg'),'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','640x360','-r','8','-i','pipe:0',
          '-f','lavfi','-i','sine=frequency=440:duration=7','-c:v','libx264','-pix_fmt','yuv420p','-threads','2','-c:a','aac','-shortest',str(path)]
    with subprocess.Popen(args,stdin=subprocess.PIPE) as proc:
        for i in range(7*8):
            img=np.full((360,640,3),24,np.uint8)
            text='STAY READY' if 8<=i<24 or 44<=i<55 else 'MOVE NOW' if 30<=i<38 else ''
            cv2.putText(img,text,(142,298),cv2.FONT_HERSHEY_SIMPLEX,1.7,(255,255,255),3,cv2.LINE_AA)
            proc.stdin.write(img.tobytes())
        proc.stdin.close()
    assert proc.returncode==0


def center_word(path,timecode):
    cmd=[studio.tool('ffmpeg'),'-v','error','-ss',str(timecode),'-i',str(path),'-frames:v','1','-an','-f','image2pipe','-vcodec','png','-']
    raw=subprocess.check_output(cmd)
    image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_GRAYSCALE)
    h,w=image.shape
    area=image[int(h*.34):int(h*.56),w//5:4*w//5]
    bright=cv2.compare(area,175,cv2.CMP_GT)
    if not np.any(bright):return ''
    x,y,bw,bh=cv2.boundingRect(bright)
    tile=cv2.copyMakeBorder(255-bright[y:y+bh,x:x+bw],16,16,16,16,cv2.BORDER_CONSTANT,value=255)
    return subtitles.read_text(studio,subtitles.tesseract_path(),tile,8).upper()


def run(root,dialogue,ocr):
    weights=Path(studio.ai_local.preferences(studio.DATA)['storage'])
    report={}
    if not dialogue.exists():create(dialogue)
    if not ocr.exists():ocr_fixture(ocr)
    src=studio.source_for(studio.import_source(dialogue)['id'])
    start=time.monotonic()
    with patch.object(studio.ai_local,'rpc',side_effect=AssertionError('Subtitle feature cannot use Ollama')):
        audio=subtitles.whisper(studio,src,8,15,src['audio'][0]['index'],weights,lambda *x:None)
    report['whisper_seconds']=round(time.monotonic()-start,2)
    report['whisper_words']=audio
    assert 'waited' in [w['text'].lower() for w in audio],audio
    assert .5<audio[0]['start']<2 and all(0<=x['start']<x['end']<=7 for x in audio),audio
    source=studio.source_for(studio.import_source(ocr)['id'])
    original=ocr.read_bytes()
    start=time.monotonic()
    words=subtitles.screen(studio,source,.5,6.5,[.10,.64,.80,.32],lambda *x:None)
    report['ocr_seconds']=round(time.monotonic()-start,2)
    report['ocr_words']=words
    assert [word['text'] for word in words]==['STAY','READY','MOVE','NOW','STAY','READY'],words
    assert abs(words[0]['start']-.5)<=.25 and abs(words[1]['end']-2.5)<=.25 and words[2]['start']>3,words
    words[0].update(text='GO',start=.6,end=1.24)
    words.pop(1)
    words.insert(1,dict(text='TEAM',start=1.35,end=2.35))
    appearance=dict(size=8,position=45,color='#ffffcc',animation='pop')
    report['renders']=[]
    with patch.multiple(studio,DATA=root,CACHE=root/'preview',EXPORTS=root/'exports'):
        edit=subtitles.project(root,source,.5,6.5,dict(words=words,style=appearance))
        assert subtitles.project(root,source,.5,6.5)==edit
        plain=studio.render(source,dict(start=.5,end=6.5),True)
        assert center_word(plain['path'],.9)==''
        for layout,dims in [('horizontal',(1920,1080)),('vertical',(1080,1920))]:
            start=time.monotonic()
            result=studio.render(source,dict(start=.5,end=6.5,layout=layout,subtitle_enabled=True))
            meta=studio.probe(result['path'])
            assert (meta['width'],meta['height'])==dims and meta['audio'],meta
            clean=center_word(result['path'],.1)
            go=center_word(result['path'],.95)
            team=center_word(result['path'],1.85)
            before_team=center_word(result['path'],1.25)
            assert (clean,go,before_team,team)==('','GO','','TEAM'),(layout,clean,go,before_team,team)
            raw=subprocess.check_output([studio.tool('ffmpeg'),'-v','error','-i',result['path'],'-t','1','-map','0:a:0',
                                         '-ac','1','-ar','8000','-f','s16le','-'])
            samples=np.frombuffer(raw,'<i2')
            crossings=np.count_nonzero((samples[:-1]<0)&(samples[1:]>=0))
            assert 425<crossings<455,crossings
            report['renders'].append(dict(layout=layout,seconds=round(time.monotonic()-start,2),words=[go,team],audio_hz=int(crossings)))
        assert ocr.read_bytes()==original
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--dialogue',type=Path)
    p.add_argument('--ocr',type=Path)
    a=p.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        run(root,a.dialogue or root/'dialogue.mp4',a.ocr or root/'screen.mp4')

