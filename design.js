"use strict";
/* Full design: an automated edit opens with its finished render as the picture, and its real parts underneath.
   A shot keeps the finished picture until something in it is changed; then that shot alone shows its editable parts.
   Moved and trimmed shots keep their design, and anything new is drawn on top of it. Sound always comes from the parts. */
const design=(()=>{
const SOUNDISH=new Set(["id","start","dur","trimIn","volume","muted","fadeIn","fadeOut","duck","origin","off","src","rate","isCaption"]);
const sig=i=>{let h=5381;const s=JSON.stringify(Object.keys(i).filter(k=>!SOUNDISH.has(k)).sort().map(k=>[k,i[k]]));for(let n=0;n<s.length;n++)h=(h*33^s.charCodeAt(n))|0;return h};
let runs=[],skip=new Set(),at=0,forP=null,shots=0,changed=0;const pool={};
/* remember how the parts looked when the edit was opened */
function begin(mediaId){P.full={m:mediaId,aspect:P.aspect,dur:total(),base:Object.fromEntries(P.items.filter(i=>i.kind!=="audio").map(i=>[i.id,[+i.start.toFixed(4),+i.dur.toFixed(4),i.trimIn||0,sig(i),i.lane]]))};compute(true)}
function compute(now){if(!now&&forP===P&&performance.now()-at<150)return;at=performance.now();forP=P;runs=[];skip=new Set();shots=changed=0;
  const F=P.full,m=F&&media[F.m];if(!m){for(const k in pool)drop(k);label();return}
  const cur=new Map(P.items.map(i=>[i.id,i])),base=Object.entries(F.base),same=new Map(),good=(id,b)=>{if(!same.has(id)){const c=cur.get(id);same.set(id,!!c&&!c.off&&c.lane===b[4]&&!trk(c.lane).hide&&sig(c)===b[3])}return same.get(id)};
  const usable=P.aspect===F.aspect&&!F.off;
  const parts=[],shiftOf=c=>{const b=F.base[c.id];return c.start-b[0]-(c.kind==="video"?((c.trimIn||0)-b[2])/(c.speed||1):0)},clips=mainClips();
  for(const c of clips){const b=F.base[c.id];if(b){const shift=shiftOf(c),r0=c.start-shift;parts.push({start:c.start,dur:c.dur,shift,ok:usable&&good(c.id,b)&&r0>b[0]-.02&&r0+c.dur<b[0]+b[1]+.02})}}
  /* stretches with no main clip (grids, cards) belong to the clips beside them */
  const bm=base.filter(([,b])=>b[4]==="main").sort((x,y)=>x[1][0]-y[1][0]);let t0=0,prev=null;
  for(const [id,b] of [...bm,[null,[F.dur,0]]]){if(b[0]-t0>.05){const a=prev&&cur.get(prev),z=id&&cur.get(id),sa=a?shiftOf(a):prev?null:0,sz=z?shiftOf(z):id?null:sa,shift=sa??sz;
      if(shift!=null&&(sa==null||sz==null||Math.abs(sa-sz)<.02)){const s=t0+shift,e=b[0]+shift;if(!clips.some(c=>c.start<e-.02&&c.start+c.dur>s+.02))parts.push({start:s,dur:e-s,shift,ok:usable})}}
    if(b[0]+b[1]>=t0){t0=b[0]+b[1];prev=id}}
  parts.sort((a,b)=>a.start-b.start);
  for(const c of parts){shots++;const shift=c.shift,r0=c.start-shift,r1=r0+c.dur;let ok=c.ok;
    if(ok)for(const [id,w] of base){if(w[4]==="main"||w[0]>=r1-.02||w[0]+w[1]<=r0+.02)continue;const x=cur.get(id);
      if(!good(id,w)){ok=false;break}
      const covers=w[0]<=r0+.02&&w[0]+w[1]>=r1-.02&&x.start<=c.start+.02&&x.start+x.dur>=c.start+c.dur-.02;
      if(!covers&&(Math.abs(x.start-w[0]-shift)>.02||Math.abs(x.dur-w[1])>.02||Math.abs((x.trimIn||0)-w[2])>.02)){ok=false;break}}
    if(!ok){changed++;continue}
    const l=runs[runs.length-1];if(l&&Math.abs(l.e-c.start)<.02&&Math.abs(l.shift-shift)<.004)l.e=c.start+c.dur;else runs.push({s:c.start,e:c.start+c.dur,shift})}
  for(const i of P.items)if(i.kind==="video"&&F.base[i.id]&&(i.muted||!(i.volume>0))&&runs.some(r=>i.start>=r.s-.02&&i.start+i.dur<=r.e+.02))skip.add(i.id);
  label()}
const runAt=t=>{compute();return runs.find(r=>t>=r.s-.001&&t<r.e)};
const clock=(r,t)=>Math.min(t-r.shift+.008,media[P.full.m].duration-.02);
function drop(k){const e=pool[k];delete pool[k];e.pause();e.removeAttribute("src");e.load()}
function player(r){const k=P.full.m+r.shift.toFixed(2);let e=pool[k];if(!e){e=pool[k]=document.createElement("video");e.muted=true;e.playsInline=true;e.preload="auto";e.src=media[P.full.m].url}return e}
function sync(t){compute();const keep=new Set();
  for(const r of runs){if(t<r.s-1.5||t>=r.e)continue;const e=player(r);keep.add(e);const on=t>=r.s-.001,want=clock(r,on?t:r.s);
    if(playing&&on){if(e.paused){if(Math.abs(e.currentTime-want)>.08)e.currentTime=want;e.play().catch(()=>{})}else if(Math.abs(e.currentTime-want)>.12)e.currentTime=want}
    else{if(!e.paused)e.pause();if(!e.seeking&&Math.abs(e.currentTime-want)>.02)e.currentTime=want}}
  for(const k in pool)if(!keep.has(pool[k]))drop(k)}
/* the export and still frames need the exact picture: returns the player after asking it for time t */
function exact(t){const r=runAt(t);if(!r)return null;const e=player(r),want=clock(r,t);if(!e.paused)e.pause();if(e.readyState&&Math.abs(e.currentTime-want)>.004)e.currentTime=want;return e}
const isNew=i=>!P.full.base[i.id];
function label(){const b=$("#fullDesign");if(!b)return;const F=P.full;b.hidden=!F;if(!F)return;b.classList.toggle("on",!F.off);b.setAttribute("aria-pressed",String(!F.off));
  b.textContent="Full design"+(!F.off&&changed?` · ${changed} revised`:"");b.title=F.off?"Showing the editable parts. Click to see the finished design.":"Showing the finished design. A shot switches to its editable parts when you change something in it."}
function setup(){const b=document.createElement("button");b.className="btn sm fulld";b.id="fullDesign";b.hidden=true;b.onclick=()=>{b.blur();pushHistory();P.full.off=!P.full.off;compute(true);renderAll()};$(".tright").prepend(b);compute(true)}
return{begin,compute,runAt,sync,player,exact,isNew,setup,skips:i=>skip.has(i.id),state:()=>({runs:runs.map(r=>[+r.s.toFixed(2),+r.e.toFixed(2),+r.shift.toFixed(3)]),shots,revised:changed})}})();
