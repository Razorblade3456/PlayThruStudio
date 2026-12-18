'use strict';
(()=>{
 const actor=Object.freeze({id:'flick',name:'Flick'});
 const idles=[
  ['hover','Gentle hovering'],['blink','Sleepy blink'],['breath','Ghostly breathing'],
  ['drift','Phantom drift'],['nod','Sleepy nod'],['hat','Hat adjustment'],
  ['stretch','Ghost stretch'],['smirk','Fang smirk'],['flicker','Spectral flicker'],['glance','Side glance'],
  ['double','Double blink'],['up','Upward glance'],['puzzled','Confused']
 ];
 const reactions=[
  ['found','Easter Egg Found',1.7],['flashlight','Flashlight Reveal',2.4],['magnify','Magnifying Glass',2.2],
  ['smug','Smug Discovery',1.7],['shock','Ghostly Shock',1.25],['giggle','Silent Giggle',1.8],
  ['sleep','Sleep Mode',2.3],['vanish','Ghost Vanish',2]
 ];
 const names=new Map([...idles,...reactions]);
 const durations=new Map(reactions.map(([id,,seconds])=>[id,seconds]));
 const poses=[...idles,...reactions].map(([id])=>({id,angle:0}));
 for(let angle=1;angle<12;angle++)poses.push({id:'flashlight',angle});
 const duration=id=>durations.get(id)??({blink:.58,double:.83}[id]??1.9);
 const clamp=(n,a=0,b=1)=>Math.min(b,Math.max(a,n));
 const ink='#2b2220',cream='#f5e7c5',wine='#6f3941',darkWine='#522b32',gold='#d5b587';
 const paths=new Map();
 function path(g,d,fill,stroke=ink,width=2.1){
  let shape=paths.get(d);
  if(!shape){shape=new Path2D(d);if(paths.size<128)paths.set(d,shape);}
  if(fill){g.fillStyle=fill;g.fill(shape);}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=width;g.lineCap='round';g.lineJoin='round';g.stroke(shape);}
 }
 function dot(g,x,y,rx,ry,color){
  g.beginPath();g.ellipse(x,y,rx,ry,0,0,Math.PI*2);g.fillStyle=color;g.fill();
 }
 function sparkle(g,x,y,a){
  g.save();g.translate(x,y);g.globalAlpha*=a;
  path(g,'M0 -7 Q.8 -1 5 0 Q.7 1 0 6 Q-.9 1 -5 0 Q-1 -1 0 -7Z','#efd09b','#a67e59',.8);
  g.restore();
 }
 function eyes(g,gaze,lookUp,blink,wide){
  for(const cx of [52,77]){
   g.save();g.translate(cx,64);g.scale(1,Math.max(.07,1-blink));
   if(blink>.9){
    path(g,'M-6 0 Q0 2 6 -1',null,ink,2);
   }else{
    dot(g,0,.6,5.8,5.1+wide*2,ink);
    dot(g,gaze,-.05-lookUp,2.35,3+wide,'#161110');
    dot(g,gaze-.85,-1.35-lookUp,1.05,1.1,cream);
    path(g,'M-5.6 -1.2 Q0 -4.7 5.5 -1.5',null,ink,1.4);
   }
   g.restore();
  }
 }
 function cap(g,lift,nod){
  g.save();g.translate(65,49);g.rotate(-.14+nod*.12);g.translate(-65,-49-lift);
  path(g,'M35 43 L33 33 Q32 26 47 19 Q63 11 82 14 Q91 15 93 21 L95 37 Q93 42 86 46Z',wine);
  path(g,'M37 32 Q51 18 79 17 M87 20 L90 34',null,'#ad6663',1.4);
  path(g,'M56 20 L74 17 L79 29 L60 33Z','#e6cfa5','#45302c',1.3);
   path(g,'M63 23 L70 22 M63.8 23 L65.1 29.5 M64.5 26 L69 25.2',null,ink,1.6);
  path(g,'M34 38 Q58 28 94 32 L95 38 Q68 36 38 45Z',gold);
  path(g,'M38 46 Q62 34 94 37 Q104 40 100 50 Q98 53 95 52 Q77 40 62 44 Q48 46 43 53 Q37 53 38 46Z','#45342d');
  path(g,'M45 45 Q64 37 90 39',null,'#755248',1.2);
  dot(g,39,40,3.4,3.5,'#e9cba0');dot(g,92,35,2.4,2.6,'#e9cba0');
  g.restore();
 }
 function face(g,pose,p,towardCenter,phase){
  const blink=pose==='double'?Math.sin(phase*2*Math.PI)**4:pose==='blink'?p:pose==='nod'?p*.19:pose==='sleep'?p:0;
  const wide=['found','shock','magnify'].includes(pose)?p:0;
  const grin=['smirk','smug','giggle'].includes(pose)?p:0;
  const gaze=pose==='glance'?2.1*p:pose==='hover'?.65*p:pose==='drift'?-.65*p:.45*p;
  eyes(g,towardCenter*gaze,pose==='up'?p*1.5:0,blink,wide);
  if(pose==='puzzled'&&p>.02){g.save();g.globalAlpha*=p;path(g,'M69 56 Q75 51 81 54',null,ink,1.1);g.restore();}
  path(g,'M43 73 L47 71 L49 73 M82 71 L85 69 L88 70',null,'#a57c68',1.1);
  g.save();g.translate(65,77);g.scale(1+.48*grin,1+.22*grin);
  path(g,'M-5 -1 Q1 2 7 -2',null,ink,1.65);
  path(g,'M4 0 L7 -2 L6 3Z','#fff5dc',ink,.8);
  g.restore();
 }
 function bowTie(g){
  path(g,'M65 86 Q59 80 53 81 Q51 83 54 91 Q56 95 65 91 Q68 93 76 92 Q80 88 76 81 Q72 82 67 86Z',darkWine);
  path(g,'M55 84 L61 87 M72 88 L76 85',null,'#a16a65',1.15);
  path(g,'M63 86 Q67 84 70 86 L70 90 Q67 93 63 90Z',wine,ink,1.25);
 }
 function prop(g,id,p,angle){
  if(p<.015)return;
  g.save();g.globalAlpha*=p;
  if(id==='flashlight'){
   const a=angle*Math.PI/6,d=Math.cos(a),dy=Math.sin(a);
   g.translate(d>=0?87:40,84+5*dy);g.rotate(a);
   path(g,'M19 -6 L38 -12 L41 0 L38 12 L19 6Z','rgba(246,214,138,.31)',null);
   path(g,'M17 -6 L24 -8 M18 0 L27 0 M17 6 L24 8',null,'#caa66d',1);
   path(g,'M-7 -3 L5 -3 L11 -6 L16 -6 Q20 0 16 6 L11 6 L5 3 L-7 3 Q-10 0 -7 -3Z','#634740',ink,1.4);
   dot(g,16,0,3,5,'#e4c58e');dot(g,17,0,1.5,3.8,'#f7dfa7');
  }else{
   g.translate(88,68);g.rotate(-.3+p*.18);
   path(g,'M-4 5 L-12 15',null,darkWine,4.4);
   dot(g,0,0,9,9,ink);dot(g,0,0,7,7,gold);dot(g,0,0,5.8,5.8,'rgba(244,227,184,.75)');
   path(g,'M-4 -1 Q-4 -4 0 -4',null,'#fffae8',1.25);
  }
  g.restore();
 }
 function draw(g,row,frame,style){
  const {id,angle}=poses[row]||poses[0],u=frame/11,p=Math.sin(Math.PI*u)**2;
  const shock=id==='shock'?p:0,vanish=id==='vanish'&&style.effects?p:0;
  const stretch=(id==='stretch'?p*.10:shock*.14),breath=id==='breath'?p*.026:id==='hover'?p*.012:0;
  const drift=id==='drift'?Math.sin(u*2*Math.PI)*p*3:0;
  const rise=id==='found'?p*5:id==='giggle'?Math.sin(u*Math.PI*4)*p*2.8:0;
  const nod=id==='nod'?p:id==='puzzled'?-p*.65:id==='glance'?-style.look*p*.42:0;
  g.save();g.globalAlpha*=1-(style.effects?(id==='flicker'?p*.30:shock*.39):0)-vanish*.96;
  g.translate(64+drift,92-rise);g.rotate(nod*.075);g.scale(1+breath-stretch*.18,1+stretch+breath);
  g.translate(-64,-92);
  const shade=g.createLinearGradient(35,52,91,112);
  shade.addColorStop(0,'#fff3d8');shade.addColorStop(.62,cream);shade.addColorStop(1,'#d4ba99');
  path(g,'M40 55 Q43 47 58 43 Q75 38 88 49 Q98 57 99 72 Q98 82 102 89 Q99 94 92 92 Q89 101 85 108 Q79 114 72 110 Q66 107 61 114 Q53 121 46 114 Q42 107 35 111 Q26 114 27 103 Q19 104 22 98 L32 90 Q35 81 34 74 Q34 63 40 55Z',shade,ink,2.55);
  path(g,'M35 86 Q30 94 27 97 M92 84 Q93 88 97 90 M72 105 Q74 102 76 98 M47 104 Q49 99 50 95',null,'#b48d76',1.15);
  path(g,'M41 62 Q46 54 54 51 M32 102 Q28 106 32 108',null,'#fff5df',1.35);
  if(id==='hat'&&p>.02){
   g.save();g.globalAlpha*=p;path(g,'M87 87 Q98 75 94 59 Q93 53 93 48 Q94 45 97 46 Q102 48 101 61 Q105 76 96 87Z',cream,ink,1.55);g.restore();
  }
  if(id==='drift'||id==='breath'){
   g.save();g.globalAlpha*=p;
   path(g,'M91 84 Q97 91 102 '+(87-4*p)+' Q106 '+(84-4*p)+' 104 90 Q100 96 92 92',cream,ink,1.5);
   g.restore();
  }
  cap(g,id==='hat'?p*3:0,nod);
  face(g,id,p,style.look,u);bowTie(g);
  g.restore();
  if(id==='flashlight'||id==='magnify')prop(g,id,p,angle);
  if(style.effects&&id==='found'){sparkle(g,100,52-p*4,p);sparkle(g,107,65-p*5,p*.65);}
  if(style.effects&&id==='sleep'){
   g.save();g.globalAlpha*=p;g.translate(0,-u*7);
   path(g,'M99 51 L106 51 L100 57 L107 57 M108 44 L113 44 L109 48 L114 48',null,'#83655e',1.3);g.restore();
  }
  if(style.effects&&vanish>.05){
   g.save();g.globalAlpha*=Math.min(.75,vanish);
   const spread=u*7;
   dot(g,61-spread,97,8,4,'#d7bfaa');dot(g,65,94,8,6,'#f0dcc0');dot(g,69+spread,96,6,4,'#e3cab6');g.restore();
  }
 }
 function point(s,layer){
  const rect=s.reveal?.rect,sameTarget=rect?.length===4;
  const mode=layer?.flickAim||'highlight';
  if(mode==='center')return [.5,.5];
  if(mode==='highlight'&&sameTarget)return [rect[0]+rect[2]/2,rect[1]+rect[3]/2];
  return [layer?.x??.5,layer?.y??.5];
 }
 function direction(config,s,target){
  const w=s.layout==='vertical'?9/16:16/9,h=1,side=Math.min(w,h)*config.size;
  const x=(w-side)*config.x+side/2,y=(h-side)*config.y+side*.60;
  const angle=Math.atan2(target[1]*h-y,target[0]*w-x);
  return (Math.round(angle/(Math.PI/6))+12)%12;
 }
 function clock(t,s,elapsed=null){
  const r=s.reveal,hold=r?.freeze?Number(r.freeze_duration):0;
  if(!hold)return t;
  if(elapsed!==null&&elapsed!==undefined)return r.time+elapsed;
  return t+(t>r.time?hold:0);
 }
 function plan(c,s,transparent=false){
  if(transparent)s={...s,reveal:null,image_reveals:[]};
  const end=s.end-s.start,events=[];
  const removals=(s.manual_cuts||[]).slice().sort((a,b)=>a[0]-b[0]);
  const add=(pose,time,priority,layer)=>events.push({pose,time,priority,length:duration(pose),
    angle:pose==='flashlight'?direction(c,s,point(s,layer)):0});
  function addReveal(layer){
   const reaction=layer.flickReaction??'flashlight';
   if(!durations.has(reaction)||layer.end<=s.start||layer.start>=s.end)return;
   let start=Math.max(s.start,layer.start);
   for(const [a,b] of removals)if(a<=start&&start<b)start=b;
   if(start<Math.min(s.end,layer.end))add(reaction,clock(start-s.start,s),1,layer);
  }
  if(c.flickAutoReveal!==false){
   for(const layer of s.image_reveals||[])addReveal(layer);
   const effect=s.reveal;
   if(effect?.reaction!==false&&effect?.rect){
    const start=s.start+effect.time;
    addReveal({...effect,start,end:start+effect.duration});
   }
  }
  for(const event of c.events){
   if(event.actorId==='flick'&&durations.has(event.pose)&&event.t>=0&&event.t<end)
    add(event.pose,clock(event.t,s),2);
  }
  const intervals={low:[7,13],medium:[5,10],high:[3.5,8]}[c.flickFrequency]||[7,13];
  let seed=c.seed>>>0,time=0,previous=-1;
  const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
  while(c.flickIdle!==false&&(time+=intervals[0]+random()*(intervals[1]-intervals[0]))<end){
   const subtle=['breath','drift','glance','up','hat','smirk','glance','drift','breath'];
   const pool=c.flickFrequency==='high'
    ?idles.filter(([id],index)=>index>1&&id!=='double'&&index!==previous)
    :subtle.filter(id=>id!==idles[previous]?.[0]).map(id=>[id]);
   const [id]=pool[Math.floor(random()*pool.length)];
   const next=idles.findIndex(([name])=>name===id);
   previous=next;
   const t=clock(time,s);
   if(!events.some(e=>e.priority&&e.time<t+duration(id)&&e.time+e.length>t))add(id,t,0);
  }
  let blink=1.8+random()*2;
  while(c.flickIdle!==false&&blink<end){
   const t=clock(blink,s);
   const expression=random()<.20?'double':'blink';
   if(!events.some(e=>e.time<t+duration(expression)&&e.time+e.length>t))add(expression,t,0);
   blink+=3.6+random()*3.8;
  }
  return events.sort((a,b)=>a.time-b.time||a.priority-b.priority);
 }
 function frameAt(time,events){
  let first=0,end=events.length;
  while(first<end){
   const middle=Math.floor((first+end)/2);
   if(events[middle].time<=time)first=middle+1;
   else end=middle;
  }
  let current=null;
  for(let i=first-1;i>=0;i--){
   const e=events[i];
   if(time-e.time>2.4)break;
   if(time-e.time<e.length&&(!current||e.priority>current.priority))current=e;
  }
  if(!current)return [0,Math.floor(Math.max(0,time)*2)%11];
  const row=current.pose==='flashlight'&&current.angle?poses.length-12+current.angle:
   poses.findIndex(p=>p.id===current.pose);
  return [row,Math.min(11,Math.floor((time-current.time)*12/current.length))];
 }
 const hover=(frame,intensity)=>Math.floor(.5+Number(intensity)*5*Math.sin(frame*2*Math.PI/48));
 window.flickMascot={actor,reactions,names,poses,draw,plan,clock,frameAt,hover,duration};
})();
