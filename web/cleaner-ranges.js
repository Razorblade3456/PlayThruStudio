'use strict';
const CleanerRanges=(()=>{
 const palette={Loading:'#d43b40',Intro:'#ef8826',Outro:'#9251c5',Manual:'#e55196',Other:'#56738c'};
 function type(r){
  if(r.manual)return 'Manual';
  const label=r.label||'';
  const tags=[/\bloading\b/i,/\bintro\b/i,/\b(?:outro|credits)\b/i]
   .map((pattern,i)=>pattern.test(label.replace(/_/g,' '))?['Loading','Intro','Outro'][i]:null).filter(Boolean);
  return tags.length===1?tags[0]:'Other';
 }
 // Half-open intervals. Even a tiny positive gap is wanted footage.
 function merge(rows){
  const out=[];
  for(const row of [...rows].sort((a,b)=>a.start-b.start)){
   if(!(row.end>row.start))continue;
   const last=out.at(-1);
   if(!last||last.end<=row.start){out.push({...row});continue;}
   last.end=Math.max(last.end,row.end);
   last.label=[...new Set([...last.label.split(' + '),row.label])].join(' + ');
   if(row.possible){last.possible=true;last.confidence='possible';}
  }
  return out;
 }
 // Rescans must never expand a confirmed cut or change a manual draft.
 function reconcile(detected,fixed){
  const out=[...fixed],protectedRows=[...fixed].sort((a,b)=>a.start-b.start);
  let i=0;
  for(const row of merge(detected)){
   let start=row.start;
   while(i<protectedRows.length&&protectedRows[i].end<=start)i++;
   for(let j=i;j<protectedRows.length&&protectedRows[j].start<row.end;j++){
    const p=protectedRows[j];
    if(p.start>start)out.push({...row,start,end:p.start});
    start=Math.max(start,p.end);
   }
   if(start<row.end)out.push({...row,start});
  }
  return out.sort((a,b)=>a.start-b.start);
 }
 return {merge,reconcile,type,palette};
})();
