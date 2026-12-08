"""Controlled 24-second local video with quiet scenery, speech and racing action."""
import subprocess
import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio


def create(path):
    ff=studio.tool('ffmpeg')
    cmd=[ff,'-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s','384x216','-r','6','-i','pipe:0',
         '-f','lavfi','-i',"flite=text='I waited for you every day. I am so glad you came home.':voice=slt,volume=0.4,adelay=9000,apad",
         '-t','24','-c:v','libx264','-pix_fmt','yuv420p','-threads','2','-c:a','aac',str(path)]
    p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for i in range(144):
            if i<48:
                img=np.full((216,384,3),(170,135,86),np.uint8)
                cv2.circle(img,(283,48),18,(105,215,253),-1)
                cv2.fillPoly(img,[np.array([(0,170),(90,60),(175,150),(256,78),(384,181),(384,216),(0,216)])],(60,97,72))
            elif i<96:
                img=np.full((216,384,3),(74,128,165),np.uint8)
                for x in [154,219]:
                    cv2.circle(img,(x,85),23,(105,185,232),-1)
                    cv2.ellipse(img,(x,156),(33,46),0,0,360,(111,51,28),-1)
                    for eye in [x-7,x+7]:cv2.circle(img,(eye,80),2,(30,20,10),-1)
                    cv2.ellipse(img,(x,90),(9,5),0,0,180,(30,20,10),2)
            else:
                img=np.full((216,384,3),(55,49,43),np.uint8)
                for x in range(-60,440,64):cv2.rectangle(img,(x-i*8%64,104),(x+35-i*8%64,108),(240,245,245),-1)
                for y,k in [(52,7),(139,11)]:
                    x=i*k%340
                    cv2.rectangle(img,(x,y),(x+69,y+24),(10,40,230),-1)
                    cv2.rectangle(img,(x+16,y-11),(x+47,y),(15,63,200),-1)
                    for xx in [12,56]:cv2.circle(img,(x+xx,y+24),8,(10,10,10),-1)
            p.stdin.write(img.tobytes())
    finally:p.stdin.close()
    if p.wait():raise RuntimeError('Fixture generation failed.')


if __name__=='__main__':create(Path(sys.argv[1]))

