"""Render source-timed text on the finished clip composition."""
import base64
import math
from pathlib import Path
import subprocess
import tempfile
import re

from subtitles import ass_time

FONTS = ('Arial', 'Arial Black', 'Verdana', 'Georgia', 'Trebuchet MS')


def number(item,key,default,low,high):
    value=float(item.get(key,default))
    if not math.isfinite(value) or not low<=value<=high:
        raise ValueError(f'Invalid text overlay {key}.')
    return value


def color(item,key,default,opacity=1):
    rgb=item.get(key,default)
    if not isinstance(rgb,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',rgb):
        raise ValueError('Choose a valid text overlay color.')
    return f'{round(255*(1-opacity)):02X}'+rgb[5:7]+rgb[3:5]+rgb[1:3]


def formatted_text(text, marks, bold, italic):
    """Return ASS lines with optional bold and italic character ranges."""
    if not isinstance(marks,list) or len(marks)>120:
        raise ValueError('Use up to 120 text style ranges.')
    styles=[{'bold':bold,'italic':italic} for _ in text]
    for mark in marks:
        if not isinstance(mark,dict):raise ValueError('Choose a valid text style range.')
        a,b=mark.get('start'),mark.get('end')
        if type(a) is not int or type(b) is not int or not 0<=a<b<=len(text):
            raise ValueError('Select a valid range to format.')
        for style in styles[a:b]:
            for key in ('bold','italic'):
                if key in mark:style[key]=int(mark[key] is True)
    lines=['']
    previous=None
    for char,style in zip(text,styles):
        if char=='\r':continue
        if char=='\n':lines.append('');previous=None;continue
        if style!=previous:
            lines[-1]+=r'{\b'+str(style['bold'])+r'\i'+str(style['italic'])+'}'
            previous=style
        lines[-1]+=char.replace('\\','\\\u200b').replace('{','\\{').replace('}','\\}').replace('\t','    ')
    return lines


def script(data,width,height,start,end,hold=0):
    items=data.get('text_overlays',[])
    if not isinstance(items,list) or len(items)>24:
        raise ValueError('Use up to 24 text overlays per recording.')
    styles=[];events=[]
    split=float((data.get('reveal') or {}).get('time',0))
    for index,item in enumerate(items):
        if not isinstance(item,dict) or not isinstance(item.get('text'),str) or len(item['text'])>600:
            raise ValueError('Use up to 600 characters per text overlay.')
        a,b=(start,end) if item.get('whole') else (max(start,number(item,'start',start,0,1e8)),min(end,number(item,'end',end,0,1e8)))
        if b<=a or not item['text'].strip():continue
        a-=start;b-=start
        a+=hold if a>split else 0
        b+=hold if b>split else 0
        font=item.get('font','Arial')
        if font not in FONTS:raise ValueError('Choose a supported overlay font.')
        size=(number(item,'pointSize',24,6,144)/320*min(width,height) if item.get('pointSize') is not None
              else number(item,'size',.075,.02,.24)*height)
        x=number(item,'x',.5,0,1)*width;y=number(item,'y',.22,0,1)*height
        alignment={'left':4,'center':5,'right':6}.get(item.get('align'),5)
        spacing=number(item,'spacing',1.15,.8,2)
        tracking=number(item,'tracking',0,-.05,.2)*size
        outline=number(item,'outline',.045,0,.16)*size
        shadow=size*.055 if item.get('shadow') else 0
        fadein=number(item,'fadeIn',0,0,3);fadeout=number(item,'fadeOut',0,0,3)
        fade_scale=min(1,(b-a)/(fadein+fadeout)) if fadein+fadeout else 1
        foreground=color(item,'color','#ffffff')
        edge=color(item,'outlineColor','#000000')
        background=color(item,'background','#000000',number(item,'opacity',0,0,1))
        bold=-int(bool(item.get('bold')));italic=-int(bool(item.get('italic')))
        lines=formatted_text(item['text'],item.get('marks',[]),bool(bold),bool(italic))
        for is_background in (True,False):
            if is_background and background.startswith('FF'):continue
            name=f'Text{index}'+('Background' if is_background else '')
            primary='FF000000' if is_background else foreground
            border,stroke,depth=(3,size*.10,0) if is_background else (1,outline,shadow)
            styles.append(f'Style: {name},{font},{size:.3f},&H{primary},&H{primary},&H{background if is_background else edge},&H80000000,{bold},{italic},0,0,100,100,{tracking:.3f},0,{border},{stroke:.3f},{depth:.3f},{alignment},0,0,0,1')
            for line_no,line in enumerate(lines):
                if not line:continue
                center=y+(line_no-(len(lines)-1)/2)*spacing*size
                tags=r'{\pos('+f'{x:.3f},{center:.3f})'+r'\fad('+f'{round(fadein*fade_scale*1000)},{round(fadeout*fade_scale*1000)})'+'}'
                events.append(f'Dialogue: {2*index+int(not is_background)},{ass_time(a)},{ass_time(b)},{name},,0,0,0,,{tags}{line}')
    if not events:return None
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{chr(10).join(styles)}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
{chr(10).join(events)}
"""


def preview(studio,data):
    """Draw a transparent still with the same libass renderer as export."""
    item=data.get('overlay')
    if not isinstance(item,dict):raise ValueError('Choose a text layer to preview.')
    layout=data.get('layout')
    if layout not in ('horizontal','vertical'):raise ValueError('Invalid text preview layout.')
    width,height=(1080,1920) if layout=='vertical' else (1920,1080)
    payload=dict(text_overlays=[{**item,'whole':True,'fadeIn':0,'fadeOut':0}])
    document=script(payload,width,height,0,1)
    if not document:return {'image':None}
    with tempfile.TemporaryDirectory(prefix='playthru-text-') as scratch:
        (Path(scratch)/'overlay.ass').write_text(document,encoding='utf-8-sig')
        args=[studio.tool('ffmpeg'),'-v','error','-f','lavfi','-i',
              f'color=black@0.0:s={width}x{height},format=yuva420p',
              '-vf','ass=overlay.ass:alpha=1','-frames:v','1','-c:v','png','-threads','1','-f','image2pipe','pipe:1']
        try:raw=studio.run_cmd(args,cwd=scratch,capture_output=True,check=True,timeout=8).stdout
        except subprocess.SubprocessError as exc:raise ValueError('Could not render the text preview.') from exc
    return {'image':base64.b64encode(raw).decode('ascii')}
