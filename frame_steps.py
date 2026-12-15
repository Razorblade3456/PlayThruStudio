"""Read a bounded neighborhood of original presentation timestamps."""
from bisect import bisect_right
import json
import math
import subprocess


def steps(studio,source,data):
    at=float(data.get('time',0));direction=data.get('direction')
    lower=float(data.get('lower',0));upper=float(data.get('upper',source['duration']))
    if direction not in (-1,0,1) or not 0<=lower<=at<=upper<=source['duration']+.001:
        raise ValueError('Choose a time inside the recording.')
    start=max(0,at-2);stop=min(source['duration'],at+2)
    args=[studio.tool('ffprobe'),'-v','error','-select_streams',str(source['video_index']),
          '-read_intervals',f'{start:.6f}%{stop+.5:.6f}','-show_frames','-show_format',
          '-show_entries','frame=best_effort_timestamp_time:format=start_time','-of','json',str(source['path'])]
    try:result=json.loads(studio.run_cmd(args,check=True,capture_output=True,timeout=15).stdout)
    except (ValueError,subprocess.SubprocessError) as exc:raise ValueError('Could not read source frame timestamps.') from exc
    offset=float(result.get('format',{}).get('start_time',0))
    stamps=sorted({round(float(f['best_effort_timestamp_time'])-offset,6)
                   for f in result.get('frames',[]) if 'best_effort_timestamp_time' in f})
    frames=[t for t in stamps if math.isfinite(t) and lower-.000002<=t<upper]
    if not frames:raise ValueError('No source frames were found near the playhead.')
    current=bisect_right(frames,at+.000003)-1
    index=min(len(frames)-1,max(0,current+direction))
    return dict(time=frames[index],frames=frames,from_time=max(lower,start),until=min(stop,frames[-1]))
