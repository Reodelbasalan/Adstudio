"use strict";
/* AI cursors: each kind of work has its own named cursor. They only move to edits that are really being made or placed. */
const crew=(()=>{
const WHO={listen:["Listener","#5ab0ff"],cut:["Cutter","#ff6b5b"],angle:["Angles","#3fd0b6"],caption:["Captions","#f7d23e"],title:["Titles","#ff9d4d"],clip:["Clips","#3fd0b6"],overlay:["Overlay","#c08bff"],sound:["Sound","#a58af0"],claude:["Claude","#f0835f"],ai:["AI Editor","#ffb43a"]};
const LANE={main:"clip",ov:"overlay",t2:"title",t1:"caption",a1:"sound",a2:"sound",fx:"sound"};
const calm=matchMedia("(prefers-reduced-motion:reduce)").matches,on={};
let layer=null,dots=null,hidden=null;
function get(who){if(on[who])return on[who];
  if(!layer){layer=document.createElement("div");layer.className="crew";layer.setAttribute("aria-hidden","true");document.body.appendChild(layer)}
  const e=document.createElement("div");e.className="cur";e.style.setProperty("--c",WHO[who][1]);
  e.innerHTML='<svg viewBox="0 0 22 24" width="22" height="24"><path d="M3 2.5l15.5 9.2-7 1.7-3.7 6.6z" fill="var(--c)" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg><b></b>';
  e.querySelector("b").textContent=WHO[who][0];
  e.style.transform=`translate(${innerWidth*(.3+.4*Math.random())}px,${innerHeight+30}px)`;layer.appendChild(e);e.getBoundingClientRect();
  on[who]=e;presence();return e}
/* who is working now, in the top bar */
function presence(){if(!dots){const s=document.getElementById("saveState");if(!s)return;dots=document.createElement("div");dots.className="who";dots.setAttribute("aria-hidden","true");s.before(dots)}
  dots.innerHTML=Object.keys(on).map(w=>`<i style="--c:${WHO[w][1]}">${WHO[w][0][0]}</i>`).join("")}
function to(who,x,y,say,press=true){const e=get(who);clearTimeout(e.bye);e.classList.remove("bye");
  e.style.transform=`translate(${Math.min(innerWidth-30,Math.max(4,x))}px,${Math.min(innerHeight-24,Math.max(4,y))}px)`;
  e.querySelector("b").textContent=say?WHO[who][0]+" · "+say:WHO[who][0];
  if(press&&!calm){const r=document.createElement("u");e.appendChild(r);setTimeout(()=>r.remove(),500)}
  e.bye=setTimeout(()=>gone(who),2600)}
function gone(who){const e=on[who];if(!e)return;clearTimeout(e.bye);delete on[who];e.classList.add("bye");setTimeout(()=>e.remove(),350);presence()}
const all=()=>Object.keys(on).forEach(gone);
const nap=ms=>new Promise(r=>setTimeout(r,ms));
/* where a clip sits on screen, kept inside the visible timeline */
function spot(id){const c=document.querySelector(`.clip[data-id="${id}"]`),v=document.getElementById("tlScroll").getBoundingClientRect();if(!c)return null;
  const b=c.getBoundingClientRect();return[Math.min(v.right-20,Math.max(v.left+4,b.left+Math.min(b.width*.5,60))),Math.min(v.bottom-14,Math.max(v.top+26,b.top+b.height*.5))]}
/* put a finished edit on the timeline piece by piece; any click or key shows everything at once */
async function build(items){if(calm||items.length<2)return;
  hidden=new Set(items.map(i=>i.id));mask();let stop=false;const skip=()=>{stop=true};
  addEventListener("pointerdown",skip,true);addEventListener("keydown",skip,true);
  const jobs={};for(const i of [...items].sort((a,b)=>a.start-b.start))(jobs[LANE[i.lane]]=jobs[LANE[i.lane]]||[]).push(i);
  try{await Promise.all(Object.entries(jobs).map(async([who,list],k)=>{await nap(k*130);
    const t0=performance.now(),span=Math.min(3000,500+list.length*150);let done=0;
    while(done<list.length&&!stop){const upto=Math.max(done+1,Math.ceil(list.length*Math.min(1,(performance.now()-t0)/span)));let last;
      while(done<upto&&done<list.length){last=list[done++];hidden.delete(last.id);const el=document.querySelector(`.clip[data-id="${last.id}"]`);if(el){el.classList.remove("wait");el.classList.add("land")}}
      const p=spot(last.id);if(p)to(who,p[0],p[1],`${done} of ${list.length}`);await nap(110)}}))}
  finally{hidden=null;mask();removeEventListener("pointerdown",skip,true);removeEventListener("keydown",skip,true);setTimeout(all,stop?0:700)}}
function mask(){for(const c of document.querySelectorAll("#lanes .clip"))c.classList.toggle("wait",!!hidden&&hidden.has(c.dataset.id))}
/* Claude Code changed the open project: show where */
const snap=()=>new Map(P.items.map(i=>[i.id,JSON.stringify(i)]));
async function point(was,say,who="claude"){const now=snap(),ids=[...now].filter(([id,s])=>was.get(id)!==s).map(([id])=>id);
  if(!ids.length){const b=document.getElementById("cv").getBoundingClientRect();return to(who,b.left+b.width/2,b.top+b.height/2,say)}
  const step=Math.max(1,Math.ceil(ids.length/6));
  for(let k=0;k<ids.length;k+=step){const c=document.querySelector(`.clip[data-id="${ids[k]}"]`);if(!c)continue;if(k===0)c.scrollIntoView({block:"nearest",inline:"nearest"});const p=spot(ids[k]);to(who,p[0],p[1],say);c.classList.add("touched");setTimeout(()=>c.classList.remove("touched"),1400);await nap(330)}}
return{to,gone,all,build,mask,point,snap}})();
