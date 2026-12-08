"""Common result accounting and bounded continuation for AI highlights."""
from collections import Counter

import activity


class Search:
    def __init__(self,count,discovered,available,previous=None):
        prior=previous or {}
        state=prior.get('search') or {}
        self.requested=count
        self.discovered=discovered
        self.available=available
        self.cursor=min(available,state.get('cursor',0))
        self.analyzed=state.get('analyzed',0)
        self.rejected=Counter(state.get('reasons',{}))
        self.clips=[c for c in prior.get('clips',[]) if c.get('ai')][:count]
        self.failed=list(prior.get('failed',[]))
        self.extra=state.get('additional',0)

    def emit(self):
        activity.emit('Python','Highlight search totals','search_counts',counts=self.summary())

    def reject(self,reason,a,b):
        self.rejected[reason]+=1
        activity.emit('Python',f'{a:.2f}–{b:.2f}s · {reason}','warning')

    def merge(self,choices):
        for clip in sorted(choices,key=lambda c:-c['rank']):
            if any(clip['start']<v['end']-.001 and v['start']<clip['end']-.001 for v in self.clips):
                self.reject('Overlaps an accepted highlight',clip['start'],clip['end'])
                continue
            if len(self.clips)>=self.requested:break
            self.clips.append(clip)

    def summary(self):
        return dict(requested=self.requested,discovered=self.discovered,analyzed=self.analyzed,
                    rejected=sum(self.rejected.values()),reasons=dict(self.rejected),accepted=len(self.clips),
                    additional=self.extra,failed=len(self.failed),remaining=max(0,self.available-self.cursor),cursor=self.cursor,
                    can_continue=len(self.clips)<self.requested and self.cursor<self.available)

    def finish(self,result):
        result['clips']=self.clips
        result['search']=self.summary()
        self.emit()
        if len(self.clips)<self.requested:
            result['shortfall']=(f'Found {len(self.clips)} of {self.requested} requested. '+
                 ('More candidates remain. Use Find more highlights to continue.' if self.cursor<self.available else
                  'No more suitable non-overlapping candidates in this search.')+
                 (' Some evaluations could be retried.' if self.failed else ''))
        return result

