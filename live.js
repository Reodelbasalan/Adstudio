"use strict";
/* AdStudio + AI: talks to adstudio.py on this computer.
   1. drop a raw clip, watch the AI edit it live   2. the edit lands on the timeline as normal clips
   3. every cut can be put back                    4. Claude Code can edit the open timeline (/api/live) */
(()=>{
const H={"X-AdStudio":"1"};
const KIND={pause:["Pause","--danger"],retake:["Retake","--accent"],filler:["Filler","#e58ac0"],split:["Angle","#e9ecf2"],caption:["Caption","#f7d23e"],sfx:["Sound","#a58af0"]};
const color=k=>{const c=KIND[k][1];return c.startsWith("--")?getComputedStyle(document.documentElement).getPropertyValue(c).trim():c};

/* ---------- cuts you can undo one by one ---------- */
window.cutIsBack=c=>!!(P.ai&&hostOf(P.ai.media,(c.start+c.end)/2));
function restoreCut(c){const clips=mainClips().filter(i=>i.mediaId===P.ai.media&&i.kind==="video");
  const a=clips.find(i=>Math.abs(srcEnd(i)-c.start)<.06),b=clips.find(i=>Math.abs(i.trimIn-c.end)<.06);
  if(a)a.dur=(c.end-a.trimIn)/a.speed;
  else if(b){b.dur+=(b.trimIn-c.start)/b.speed;b.trimIn=c.start}
  else return false;
  packMain();return true}
function cutAgain(c){let did=false;
  for(let n=0;n<40;n++){const it=mainClips().find(i=>i.kind==="video"&&i.mediaId===P.ai.media&&i.trimIn<c.end-.02&&srcEnd(i)>c.start+.02);if(!it)break;
    const end=srcEnd(it),left=c.start-it.trimIn>.05,right=end-c.end>.05;did=true;
    if(left&&right){const b=JSON.parse(JSON.stringify(it));b.id=uid();b.trimIn=c.end;b.dur=(end-c.end)/it.speed;b.transIn="none";it.dur=(c.start-it.trimIn)/it.speed;it.transOut="none";b.start=it.start+it.dur+.0001;P.items.splice(P.items.indexOf(it)+1,0,b)}
    else if(left)it.dur=(c.start-it.trimIn)/it.speed;
    else if(right){it.trimIn=c.end;it.dur=(end-c.end)/it.speed}
    else P.items=P.items.filter(i=>i!==it)}
  packMain();return did}
function toggleCut(i){const c=P.ai&&P.ai.cuts[i];if(!c)throw new Error("no such cut");pushHistory();
  const ok=cutIsBack(c)?cutAgain(c):restoreCut(c);
  if(!ok){undoSt.pop();updateUndoBtns();toast("The clips next to this cut were moved or deleted, so it can't go back in place");return{ok:false}}
  cleanupEls();sel=null;renderAll();const h=hostOf(P.ai.media,Math.max(0,c.start-.4));if(h)seek(h.start+(c.start-.4-h.trimIn)/h.speed);
  return{ok:true,restored:cutIsBack(c)}}
function renderCuts(){const box=$("#cutBox");if(!box)return;const cuts=P.ai?P.ai.cuts:[];box.hidden=!cuts.length;if(!cuts.length)return;
  $("#cutCount").textContent=cuts.filter(c=>!cutIsBack(c)).length+" of "+cuts.length+" cut";
  const pos=$("#cutList").scrollTop;
  $("#cutList").innerHTML=cuts.map((c,i)=>{const back=cutIsBack(c);return`<div class="cutrow${back?" back":""}"><time>${fmtS(c.start)}</time><span class="what" title="${esc(c.text)}">${KIND[c.kind][0]} ${(c.end-c.start).toFixed(1)}s${c.text?": “"+esc(c.text)+"”":""}</span><button class="btn sm" data-cut="${i}">${back?"Cut":"Restore"}</button></div>`}).join("");
  $("#cutList").scrollTop=pos}
const baseRender=renderTimeline;renderTimeline=function(){baseRender();design.compute(true);crew.mask();renderCuts()};

/* ---------- card in the AI tab ---------- */
function addCard(){const card=document.createElement("div");card.className="aicard";card.id="aiCard";
  card.innerHTML=`<h3>AI edit</h3>
  <label class="aidrop"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1.5 1.5 0 001.5 1.5h13A1.5 1.5 0 0020 19v-3"/></svg><b>Drop your raw video</b><span>or click to choose. You get a full edit on the timeline.</span><input type="file" id="aiFile" accept="video/*" hidden></label>
  <div class="opts">${[["retakes","Cut retakes"],["fillers","Cut “ahm”"],["zooms","New angles"],["captions","Captions"],["sfx","Sound effects"],["hookOn","Hook title"]].map(([k,l])=>`<label class="tog"><input type="checkbox" data-o="${k}" checked>${l}</label>`).join("")}</div>
  <input type="text" id="aiHook" placeholder="Hook text (blank = your first line)">
  <div class="pair"><select id="aiLang" aria-label="Language"><option value="auto">Taglish / auto</option><option value="tl">Tagalog</option><option value="en">English</option></select>
  <select id="aiMusic" aria-label="Music"><option value="">No music</option>${Object.entries(BEATS).map(([k,b])=>`<option value="${k}">${b.n}</option>`).join("")}</select></div>`;
  const cuts=document.createElement("div");cuts.id="cutBox";cuts.hidden=true;cuts.innerHTML=`<div class="h" style="margin-bottom:8px">What the AI cut <span class="kbd" id="cutCount"></span></div><div class="cutlist" id="cutList"></div>`;
  $("#tab-ai").prepend(card,cuts);
  $("#aiFile").addEventListener("change",e=>{const f=e.target.files[0];e.target.value="";if(f)start(f)});
  $("#cutList").addEventListener("click",e=>{const b=e.target.closest("[data-cut]");if(b)toggleCut(+b.dataset.cut)});
  card.addEventListener("dragover",()=>card.classList.add("over"));card.addEventListener("dragleave",()=>card.classList.remove("over"));
  card.addEventListener("drop",e=>{e.preventDefault();e.stopPropagation();card.classList.remove("over");const f=[...e.dataTransfer.files].find(f=>guessType(f,f.name)==="video");f?start(f):toast("Drop a video file here")});
  $("#aiChips").previousElementSibling.textContent="Ask for changes";
  $("#aiOff").hidden=true}
function options(){const o={};$$("#aiCard [data-o]").forEach(x=>o[x.dataset.o]=x.checked);o.hook=$("#aiHook").value.trim();o.lang=$("#aiLang").value;o.music=$("#aiMusic").value;return o}

/* ---------- live screen ---------- */
let S=null;
async function start(file){if(S)return;pause();const opts=options();
  const root=document.createElement("section");root.className="live hear";root.setAttribute("aria-label","AI is editing");
  root.innerHTML=`<header><b>AI is editing</b><span class="nm">${esc(file.name)}</span><span class="pc" id="lvPc">0%</span></header>
  <div class="lv-view"><video id="lvVid" muted playsinline preload="auto"></video></div>
  <div class="lv-main"><div class="lv-stats">${[["pause","Pauses cut"],["retake","Retakes cut"],["filler","Fillers cut"],["split","New angles"],["caption","Captions"],["sfx","Sound effects"]].map(([k,l])=>`<div class="lv-stat" style="--k:${color(k)}"><strong id="lv_${k}">0</strong><span>${l}</span></div>`).join("")}</div>
  <div class="lv-now"><canvas id="lvA" width="170" height="300" hidden></canvas><div class="big" id="lvBig"></div><canvas id="lvB" width="170" height="300" hidden></canvas><div class="cap" id="lvCap">Sending the clip to the AI on this computer</div></div>
  <div class="lv-log" id="lvLog"></div></div>
  <canvas id="lvTl"></canvas>
  <footer><span class="st" id="lvSt">Starting</span><div class="bar"><i id="lvBar"></i></div><button class="btn" id="lvSkip" hidden>Skip to timeline</button><button class="btn" id="lvStop">Cancel</button></footer>`;
  document.body.appendChild(root);
  S={file,opts,root,n:{pause:0,retake:0,filler:0,split:0,caption:0,sfx:0},saved:0,scan:0,applied:{cuts:[],caps:[],sfx:[],splits:[]},src:null,sheet:null,es:null,id:null,skip:false,over:false};
  const me=S;$("#lvStop").onclick=()=>close(true);$("#lvSkip").onclick=()=>{me.skip=true};
  try{const r=await fetch("/api/jobs?name="+encodeURIComponent(file.name)+"&opts="+encodeURIComponent(JSON.stringify(opts)),{method:"POST",headers:H,body:file});
    const d=await r.json();if(!r.ok)throw new Error(d.error);me.id=d.id;
    if(me.over){fetch(`/api/jobs/${d.id}/cancel`,{method:"POST",headers:H});return}
    me.es=new EventSource(`/api/jobs/${d.id}/events`);
    me.es.onmessage=e=>onEvent(me,JSON.parse(e.data)).catch(err=>fail(me,err.message));
    me.es.onerror=()=>{if(!me.over&&!me.plan){me.es.close();fail(me,"Lost the connection to AdStudio. Is the adstudio.py window still open?")}}
  }catch(e){fail(me,e.message)}}
function close(cancel){const me=S;if(!me)return;me.over=true;me.es&&me.es.close();if(cancel&&me.id&&!me.plan)fetch(`/api/jobs/${me.id}/cancel`,{method:"POST",headers:H}).catch(()=>{});me.root.remove();S=null;crew.all()}
function fail(me,msg){if(me.over)return;me.over=true;me.es&&me.es.close();me.root.classList.add("err");$("#lvSt").textContent=msg||"Something went wrong";$("#lvCap").textContent="Your timeline was not changed";$("#lvStop").textContent="Close";$("#lvSkip").hidden=true}
function prog(p,label){$("#lvPc").textContent=Math.round(p*100)+"%";$("#lvBar").style.width=p*100+"%";if(label)$("#lvSt").textContent=label}
function log(k,t,text){const d=document.createElement("div");d.style.setProperty("--k",color(k));d.innerHTML=`<time>${fmtS(t)}</time><i>${KIND[k][0]}</i><span>${esc(text)}</span>`;const l=$("#lvLog");l.prepend(d);while(l.children.length>6)l.lastChild.remove()}
async function onEvent(me,ev){if(me.over)return;
  if(ev.type==="step"){prog({read:.03,listen:.12,plan:.5}[ev.step]||0,ev.label);$("#lvCap").textContent=ev.label}
  else if(ev.type==="source"){me.src=ev;$("#lvVid").src=`/api/jobs/${me.id}/proxy.mp4`;const im=new Image();im.src=`/api/jobs/${me.id}/thumbs.jpg`;im.decode().then(()=>{me.sheet=im;drawTl(me)}).catch(()=>{});drawTl(me)}
  else if(ev.type==="heard"){me.scan=ev.end;prog(.12+.36*ev.progress);$("#lvCap").textContent="“"+ev.text+"”";drawTl(me);cursorAt(me,"listen",ev.end,.5,"hearing "+fmtS(ev.end))}
  else if(ev.type==="error")fail(me,ev.message);
  else if(ev.type==="plan"){me.plan=ev.plan;me.es.close();me.scan=me.src.duration;me.root.classList.remove("hear");crew.gone("listen");$("#lvSkip").hidden=false;$("#lvStop").hidden=true;
    const kit=load(me);kit.catch(()=>{});await replay(me);if(me.over)return;prog(1,"Placing everything on your timeline");await place(me,await kit)}}

/* show the real edit list, one edit at a time */
const CREW={pause:"cut",retake:"cut",filler:"cut",split:"angle",caption:"caption",sfx:"sound"},ROW={cut:.5,angle:.4,caption:.2,sound:.83,listen:.5};
function cursorAt(me,who,t,row,say){const c=$("#lvTl");if(!c||me.over)return;const b=c.getBoundingClientRect();crew.to(who,b.left+t/me.src.duration*b.width,b.top+b.height*row,say)}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function frame(cv2,me,t){const im=me.sheet,th=me.src.thumbs;if(!im)return;const w=im.width/th.cols,h=im.height/th.rows,i=clamp(Math.floor(t/th.step),0,th.count-1);cv2.hidden=false;cv2.width=w;cv2.height=h;cv2.getContext("2d").drawImage(im,(i%th.cols)*w,Math.floor(i/th.cols)*h,w,h,0,0,w,h)}
async function replay(me){const p=me.plan,seq=[];
  p.cuts.forEach(c=>seq.push({k:c.kind,t:c.start,w:1,c}));p.shots.filter(s=>s.split).forEach(s=>seq.push({k:"split",t:s.start,w:.6,s}));
  p.captions.filter(c=>!p.cuts.some(x=>c.start>=x.start-.002&&c.start<x.end-.002)).forEach(c=>seq.push({k:"caption",t:c.start,w:.15,c}));p.sfx.forEach(s=>seq.push({k:"sfx",t:s.at,w:.4,s}));
  const sum=seq.reduce((a,e)=>a+e.w,0)||1,unit=Math.min(480,14000/sum),vid=$("#lvVid");let lastSeek=0;
  for(let i=0;i<seq.length;i++){if(me.over)return;const e=seq[i],c=e.c;$("#lv_"+e.k).textContent=++me.n[e.k];
    if(e.k==="split"){me.applied.splits.push(e.t);log("split",e.t,"New angle on the same take");if(!me.skip){frame($("#lvA"),me,e.t);$("#lvB").hidden=true;$("#lvBig").textContent="";$("#lvCap").textContent="Split here for a fresh angle"}}
    else if(e.k==="caption"){me.applied.caps.push(c);if(!me.skip){$("#lvA").hidden=$("#lvB").hidden=true;$("#lvBig").textContent="";$("#lvCap").textContent="“"+c.text+"”"}if(i%4===0)log("caption",e.t,c.text)}
    else if(e.k==="sfx"){me.applied.sfx.push(e.t);log("sfx",e.t,e.s.file.replace(/_\d+\.wav$|\.wav$/,"").replace(/_/g," "));if(!me.skip)$("#lvCap").textContent="Sound on the punch-in"}
    else{const d=c.end-c.start;me.applied.cuts.push(c);me.saved+=d;log(e.k,e.t,KIND[e.k][0]+" "+d.toFixed(1)+"s"+(c.text?": “"+c.text+"”":""));
      if(!me.skip){frame($("#lvA"),me,c.start-.1);frame($("#lvB"),me,c.end+.1);$("#lvBig").textContent="✂ −"+d.toFixed(1)+"s";$("#lvCap").textContent=e.k==="pause"?"Cut a "+d.toFixed(1)+"s pause":"Cut a "+KIND[e.k][0].toLowerCase()+": “"+c.text+"”"}}
    prog(.5+.48*(i+1)/seq.length,`Applying edit ${i+1} of ${seq.length} · ${me.saved.toFixed(1)}s removed`);
    if(!me.skip){if(performance.now()-lastSeek>220){vid.currentTime=e.t;lastSeek=performance.now()}drawTl(me,e.t);const who=CREW[e.k];cursorAt(me,who,e.t,ROW[who],e.k==="caption"?"":KIND[e.k][0].toLowerCase()+(c&&e.k!=="split"?" −"+(c.end-c.start).toFixed(1)+"s":""));await wait(unit*e.w)}}
  drawTl(me)}
function drawTl(me,at){const c=$("#lvTl");if(!c||!me.src)return;const d=devicePixelRatio||1,W=c.clientWidth*d,Hh=c.clientHeight*d;if(c.width!==W||c.height!==Hh){c.width=W;c.height=Hh}
  const x=c.getContext("2d"),X=t=>t/me.src.duration*W,u=Hh/10;x.clearRect(0,0,W,Hh);
  const y=u*3.2,h=u*3.8,th=me.src.thumbs;
  if(me.sheet){const fw=me.sheet.width/th.cols,fh=me.sheet.height/th.rows,dw=h*fw/fh;for(let px=0;px<W;px+=dw){const i=clamp(Math.floor(px/W*me.src.duration/th.step),0,th.count-1);x.drawImage(me.sheet,(i%th.cols)*fw,Math.floor(i/th.cols)*fh,fw,fh,px,y,dw,h)}}
  else{x.fillStyle="#1c2028";x.fillRect(0,y,W,h)}
  if(!me.plan){x.fillStyle="rgba(14,16,20,.65)";x.fillRect(X(me.scan),y,W,h);x.fillStyle=color("retake");x.fillRect(X(me.scan)-d,0,2*d,Hh)}
  for(const k of me.applied.cuts){x.fillStyle="rgba(14,16,20,.86)";x.fillRect(X(k.start),y,Math.max(1,X(k.end)-X(k.start)),h);x.fillStyle=color(k.kind);x.fillRect(X(k.start),y,Math.max(2*d,X(k.end)-X(k.start)),3*d)}
  x.fillStyle="#fff";for(const t of me.applied.splits)x.fillRect(X(t),y,1.5*d,h);
  x.fillStyle=color("caption");for(const k of me.applied.caps)x.fillRect(X(k.start),u*1.2,Math.max(d,X(k.end)-X(k.start)-d),u*1.4);
  x.fillStyle=color("sfx");for(const t of me.applied.sfx)x.fillRect(X(t),u*7.6,6*d,u*1.4);
  if(at!=null){x.fillStyle="#fff";x.fillRect(X(at),0,1.5*d,Hh)}}

/* ---------- land on the timeline ---------- */
async function load(me){const get=async f=>{const r=await fetch(`/api/jobs/${me.id}/${f}`);if(!r.ok)throw new Error("Could not load "+f);return r.blob()};
  const base=me.file.name.replace(/\.\w+$/,""),vid=await addMediaFromBlob(await get("proxy.mp4"),base+".mp4");
  const sounds={};for(const f of new Set(me.plan.sfx.map(s=>s.file)))sounds[f]=await addMediaFromBlob(await get("sfx/"+f),f,"sfx_"+f.replace(/\W/g,"_"));
  return{vid,sounds,base}}
async function place(me,kit){const p=me.plan,m=kit.vid,o=me.opts,had=P.items.length&&!P.sample;
  pushHistory();const items=[];let t=0;
  for(const s of p.shots){const it=newMediaItem(m,"main",t);it.trimIn=s.start;it.dur=s.end-s.start;it.fit="cover";it.scale=s.zoom;if(s.zoom>1)it.y=.53;items.push(it);t+=it.dur}
  for(const c of p.captions)items.push(newTextItem(0,"caption",{text:c.text,dur:c.end-c.start,isCaption:true,animDur:.12,animOut:"none",words:c.words,src:{m:m.id,t:c.start,d:c.end-c.start}}));
  for(const s of p.sfx){const it=newMediaItem(kit.sounds[s.file],"fx",0);it.dur=s.dur;it.volume=s.volume;it.src={m:m.id,t:s.at,d:s.dur};items.push(it)}
  if(o.hookOn&&p.hook)items.push(newTextItem(0,"title",{text:p.hook,dur:Math.min(2.6,t),y:.17,size:84,lane:"t2",stroke:"#000000",strokeW:6}));
  P={name:kit.base,aspect:m.w>m.h*1.2?"16:9":m.h>m.w*1.2?"9:16":"1:1",bgMode:"blur",bgColor:"#000000",items,sample:false,ai:{media:m.id,cuts:p.cuts}};
  if(o.music){const mb=await addMediaFromBlob(await genBeat(o.music,Math.max(8,Math.min(300,t))),BEATS[o.music].n+".wav");const it=newMediaItem(mb,"a1",0);it.dur=Math.min(mb.duration,t);it.volume=.12;it.fadeOut=Math.min(2,t/4);P.items.push(it)}
  sel=null;T=0;cleanupEls();$("#projName").value=P.name;$("#sampleBadge").hidden=true;applyAspect();
  const z=clamp(($("#tlScroll").clientWidth-40)/t,12,320);pps=z;$("#zoom").value=z;$("#tlScroll").scrollLeft=0;
  close(false);renderAll();renderMedia();$('#tabs [data-tab="ai"]').click();crew.build(P.items.filter(i=>!i.off));
  toast(`${fmtS(p.duration)} raw is now ${fmtS(t)}.`+(had?" Ctrl+Z brings back your old project.":" Fix anything on the timeline."))}

/* ---------- finished automated edits (editor-skills engines) open as timelines ---------- */
let list=[],shown=0;
const ago=s=>{const d=(Date.now()/1000-s)/86400;return !s?"":d<1?"today":d<2?"yesterday":d<31?Math.floor(d)+" days ago":new Date(s*1000).toLocaleDateString("en",{month:"short",day:"numeric"})};
async function loadList(){const box=$("#tab-edits");$('#tabs [data-tab="edits"]').hidden=false;
  let d;try{d=await (await fetch("/api/edits")).json()}catch(e){return}
  if(!d.studio){box.innerHTML=`<div class="h">My edits</div><p class="note">Paste the path of your editing folder (the one that has <b>projects</b> and <b>reels</b> inside). Your finished automated edits will show here.</p><input type="text" id="stPath" placeholder="C:\\...\\my editing folder"><button class="btn primary" id="stGo">Connect folder</button><p class="note" id="stErr"></p>`;
    $("#stGo").onclick=async()=>{const r=await fetch("/api/studio",{method:"POST",headers:{...H,"Content-Type":"application/json"},body:JSON.stringify({root:$("#stPath").value.trim()})});r.ok?loadList():$("#stErr").textContent=(await r.json()).error};return}
  list=d.edits;box.innerHTML=`<div class="h">My edits <span class="kbd">${list.length}</span></div><input type="search" id="edFind" placeholder="Search hook, brand or ID" aria-label="Search edits"><div class="edlist" id="edList"></div><button class="btn" id="edMore">Show more</button>`;
  $("#edFind").oninput=()=>drawList(true);$("#edMore").onclick=()=>drawList();$("#edList").onclick=e=>{const b=e.target.closest("[data-key]");if(b)openEdit(b.dataset.key).catch(err=>toast(err.message))};drawList(true)}
function drawList(fresh){const q=$("#edFind").value.toLowerCase().trim(),hit=list.filter(x=>!q||(x.id+" "+x.name+" "+x.brand).toLowerCase().includes(q));shown=fresh?24:shown+24;
  $("#edList").innerHTML=hit.slice(0,shown).map(x=>`<button class="edrow${P.edit&&P.edit.key===x.key?" on":""}" title="${esc(x.id)} · ${esc(x.brand)}" data-key="${esc(x.key)}"><img loading="lazy" alt="" src="/api/edits/${esc(x.key)}/thumb.jpg"><span><b>${esc(x.name)}</b><small>${fmtS(x.dur)} · ${ago(x.when)}</small></span></button>`).join("")||'<p class="note">Nothing matches that search.</p>';
  $("#edMore").hidden=hit.length<=shown}
let opening=false;
async function openEdit(key){if(opening||S||exporting)throw new Error("AdStudio is busy");opening=true;pause();
  const ov=document.createElement("div");ov.className="edopen";ov.innerHTML='<div><b>Opening the edit</b><div class="bar"><i></i></div><p class="note">Reading the plan</p></div>';document.body.appendChild(ov);
  const say=(p,t)=>{ov.querySelector("i").style.width=p*100+"%";ov.querySelector("p").textContent=t};
  try{const r=await fetch("/api/edits/"+key),d=await r.json();if(!r.ok)throw new Error(d.error);
    const keys=Object.keys(d.media).filter(k=>!media[k]);let done=0;const q=[...keys],lost=[];
    await Promise.all(Array.from({length:5},async()=>{for(let k;(k=q.shift());){try{const b=await fetch("/api/src/"+k);if(!b.ok)throw 0;await addMediaFromBlob(await b.blob(),d.media[k],k)}catch(e){lost.push(d.media[k])}say(.1+.9*++done/keys.length,`Loading clips and sounds, ${done} of ${keys.length}`)}}));
    pushHistory();const items=[],had=P.items.length&&!P.sample;
    for(const x of d.items){const {media:mk,box,align,clampDur,...o}=x;let it;
      if("text" in x)it=newTextItem(x.start,"none",o);
      else{const m=media[mk];if(!m)continue;it=Object.assign(newMediaItem(m,x.lane,x.start),{x:.5,y:.5,scale:1},o);it.adj={b:0,c:0,s:0,h:0,blur:0,vig:0,...o.adj};if(!it.cam)delete it.cam;
        if(m.duration)it.dur=Math.min(it.dur,Math.max(.05,(m.duration-it.trimIn)/it.speed+(m.type==="video"?.12:0)));
        if(box){const [X,Y,w,h]=box,s=Math.min(w/m.w,h/m.h);it.fit="contain";it.scale=s/Math.min(1080/m.w,1920/m.h);it.x=(align==="left"?X+m.w*s/2:X+w/2)/1080;it.y=(Y+h/2)/1920}}
      items.push(it)}
    P={name:d.name,aspect:d.aspect,bgMode:"blur",bgColor:"#000000",items,sample:false,free:true,edit:{key,notes:d.notes,base:items.map(brief)}};
    say(1,"Loading the finished design");let full=null;try{const f=await (await fetch(`/api/edits/${key}/full`)).json();if(f.key){if(!media[f.key]){const b=await fetch("/api/src/"+f.key);if(!b.ok)throw 0;await addMediaFromBlob(await b.blob(),"Finished design.mp4",f.key)}full=f.key}}catch(e){}
    if(full)design.begin(full);
    readMagnet();sel=null;T=0;cleanupEls();$("#projName").value=P.name;$("#sampleBadge").hidden=true;applyAspect();design.compute(true);
    const z=clamp(($("#tlScroll").clientWidth-40)/total(),12,320);pps=z;$("#zoom").value=z;$("#tlScroll").scrollLeft=0;$("#tlScroll").scrollTop=0;
    renderAll();renderMedia();list.length&&$("#edList")&&drawList(true);
    const mt=$('.lane[data-lane="main"]');if(mt)$("#tlScroll").scrollTop=Math.max(0,mt.offsetTop+mt.offsetHeight-$("#tlScroll").clientHeight+110);
    ov.remove();crew.build(P.items);
    toast(lost.length?`Opened, but ${lost.length} files could not load: ${lost[0]}`:"Opened. Your original edit files stay untouched."+(had?" Ctrl+Z brings back your last project.":""));
    return{ok:true,name:d.name,duration:+total().toFixed(2),items:items.length,full_design:!!full,simplified:d.notes,not_loaded:lost}}
  finally{opening=false;ov.remove()}}
const brief=i=>({id:i.id,origin:i.origin,lane:i.lane,start:+i.start.toFixed(3),dur:+i.dur.toFixed(3),text:i.text,mediaId:i.mediaId,trimIn:i.trimIn,speed:i.speed,volume:i.volume,muted:i.muted,x:i.x,y:i.y,scale:i.scale,size:i.size,color:i.color,font:i.font});
/* what the editor changed, in the words of the original plan, so Claude can put it in the plan and render it again */
function changes(){if(!P.edit)throw new Error("Open an edit from My edits first");
  const was=new Map(P.edit.base.map(b=>[b.id,b])),now=new Map(P.items.map(i=>[i.id,brief(i)])),out={edit:P.edit.key,changed:[],added:[],removed:[]},nm=b=>b.text||(media[b.mediaId]||{}).name;
  for(const [id,b] of was){const n=now.get(id);if(!n){out.removed.push({origin:b.origin,what:nm(b),start:b.start});continue}
    const d={};for(const k in n)if(JSON.stringify(n[k])!==JSON.stringify(b[k]))d[k]=k==="mediaId"?[nm({mediaId:b[k]}),nm({mediaId:n[k]})]:[b[k],n[k]];if(Object.keys(d).length)out.changed.push({origin:b.origin,what:nm(b),change:d})}
  for(const [id,n] of now)if(!was.has(id))out.added.push({copied_from:n.origin,what:nm(n),lane:n.lane,start:n.start,dur:n.dur,trimIn:n.trimIn});
  return out}

/* ---------- Claude Code edits the open timeline ---------- */
const EXTRA={open_edit:a=>openEdit(String(a.key)),changes,get_project:()=>projectSummary(),toggle_cut:a=>toggleCut(+a.index),undo:()=>{undo();return{ok:true}},
  export:async a=>{const b=$("#exportBtn").getBoundingClientRect();crew.to("claude",b.left+b.width/2,b.top+b.height/2,"export");await wait(700);openExport();if($("#exportModal").hidden)throw new Error("There is nothing to export yet");
    exportRes=+a.quality===720?720:1080;window.lastExportId=null;await startExport();if(!window.lastExportId)throw new Error("The export was stopped");return{ok:true,name:lastExport.fname,export:window.lastExportId}},
  copy_style:async a=>({copied:await styler.apply(a.style)}),
  check_ad:async()=>({problems:(await ads.check()).map(f=>({level:f.level,time:+f.t.toFixed(2),text:f.text,id:f.id}))}),
  list_brands:()=>ads.brands().map(b=>b.name),
  apply_brand:async a=>{const b=ads.brands().find(b=>b.name.toLowerCase()===String(a.name||"").toLowerCase());if(!b)throw new Error("No brand with that name. Saved: "+(ads.brands().map(b=>b.name).join(", ")||"none"));return{added:await ads.applyBrand(b)}},
  export_versions:async a=>{const rs=(a.hooks||[]).map(h=>({text:String(h),clip:""}));return{videos:await ads.exportAll({rows:rs.length?rs:undefined,sizes:a.sizes,quality:a.quality})}},
  seek:a=>{pause();seek(+a.time);return{ok:true,time:T}},
  frame:async a=>{const t=+a.time;pause();seek(t);const end=performance.now()+6000,on=P.items.filter(i=>i.kind==="video"&&!i.off&&t>=i.start&&t<i.start+i.dur);const fd=()=>P.full&&design.runAt(t)&&design.player(design.runAt(t));while((fd()?fd().readyState<2||fd().seeking:on.some(i=>!srcFor(i)||srcFor(i).seeking))&&performance.now()<end)await wait(80);const b=await frameAt(t);const u=new Uint8Array(await b.arrayBuffer());let s="";for(const x of u)s+=String.fromCharCode(x);return{jpeg_base64:btoa(s)}}};
async function onCommand(c){let out;
  try{if(S||exporting)throw new Error("AdStudio is busy");
    const was=crew.snap(),say=c.tool.replace(/_/g," ");
    if(Object.hasOwn(EXTRA,c.tool)){out={result:await EXTRA[c.tool](c.args)};if(c.tool==="toggle_cut"||c.tool==="undo")crew.point(was,say)}
    else{const tool=AI_TOOLS.find(t=>t.name===c.tool);if(!tool)throw new Error("Unknown tool. Try: "+[...Object.keys(EXTRA),...AI_TOOLS.map(t=>t.name)].join(", "));
      pushHistory();const r=tool.execute(c.args);cleanupEls();renderAll();crew.point(was,say);out={result:r===undefined?null:r}}}
  catch(e){out={error:e.message}}
  fetch("/api/answer",{method:"POST",headers:{...H,"Content-Type":"application/json"},body:JSON.stringify({id:c.id,...out})}).catch(()=>{})}

/* ---------- frame-exact export (the browser draws each frame, this computer mixes the sound) ---------- */
const FPS=30,screenExport=startExport;
async function settle(els2){for(const e of els2){const end=performance.now()+4000;while((e.seeking||e.readyState<2)&&performance.now()<end)await new Promise(r=>{const f=()=>{clearTimeout(to);e.removeEventListener("seeked",f);e.removeEventListener("loadeddata",f);r()};const to=setTimeout(f,60);e.addEventListener("seeked",f);e.addEventListener("loadeddata",f)})}}
async function exactExport(){
  const [W,Hh]=canvasSize(exportRes),cfg={codec:"avc1.640028",width:W,height:Hh,bitrate:exportRes>=1080?8e6:5e6,framerate:FPS,avc:{format:"annexb"}};
  if(!window.adstudioLocal||!window.VideoEncoder||!(await VideoEncoder.isConfigSupported(cfg).catch(()=>({}))).supported)return screenExport();
  pause();sel=null;renderTimeline();renderProps();const tot=total(),n=Math.max(1,Math.round(tot*FPS)),keep=T;let err=null;const parts=[];
  $("#exportCard").innerHTML=`<h2>${window.exportLabel||"Exporting"}</h2><div class="bar"><i id="exBar2"></i></div><p class="note" id="exNote2">Drawing frame 0 of ${n}</p><button class="btn" id="cancelExport">Cancel</button>`;
  exporting=true;const enc=new VideoEncoder({output:c=>{const b=new Uint8Array(c.byteLength);c.copyTo(b);parts.push(b)},error:e=>{err=e}});enc.configure(cfg);
  const c=document.createElement("canvas");c.width=W;c.height=Hh;const x=c.getContext("2d");
  try{
    await fonts.ready();
    for(let i=0;i<n;i++){if(!exporting)return;if(err)throw err;
      const t=Math.min(i/FPS,tot-.001);T=t;syncMedia(t);
      const vids=[];for(const it of P.items){if(it.kind!=="video"||it.off||design.skips(it)||t<it.start||t>=it.start+it.dur)continue;const e=elFor(it);if(!e)continue;const want=it.trimIn+(t-it.start)*it.speed+.008;if(e.el.readyState<1)await settle([e.el]);if(Math.abs(e.el.currentTime-want)>.004)e.el.currentTime=want;vids.push(e.el)}
      const fd=P.full&&design.exact(t);if(fd){if(fd.readyState<1){await settle([fd]);design.exact(t)}vids.push(fd)}
      const hp=!fd&&pairAt(t);if(hp&&hp.a.kind==="video"){const e=elFor(hp.a),at=lastFrame(hp.a);if(e){if(Math.abs(e.el.currentTime-at)>.004)e.el.currentTime=at;vids.push(e.el)}}
      await settle(vids);renderFrame(x,W,Hh,t,false);
      const f=new VideoFrame(c,{timestamp:Math.round(i*1e6/FPS),duration:Math.round(1e6/FPS)});enc.encode(f,{keyFrame:i%60===0});f.close();
      while(enc.encodeQueueSize>8)await new Promise(r=>setTimeout(r,4));
      if(i%5===0&&$("#exBar2")){$("#exBar2").style.width=i/n*92+"%";$("#exNote2").textContent=`Drawing frame ${i} of ${n}`}}
    await enc.flush();if(err)throw err;if(!exporting)return;
    $("#exNote2").textContent="Mixing the sound";$("#exBar2").style.width="95%";
    const post=async(p,body)=>{const r=await fetch("/api/export"+p,{method:"POST",headers:H,body});const d=await r.json();if(!r.ok)throw new Error(d.error);return d};
    const {id}=await post("","{}");await post(`/${id}/video.h264`,new Blob(parts));
    const loud=P.items.filter(i=>hasAudio(i)&&!i.off&&!i.muted&&!trk(i.lane).mute&&i.volume>0&&media[i.mediaId]),ids=[...new Set(loud.map(i=>i.mediaId))];
    for(const [k,m] of ids.entries())await post(`/${id}/m${k}`,media[m].blob);
    const joined=new Set(Object.keys(chain)),order=mainClips();
    const items=loud.map(i=>{const nx=order[order.indexOf(i)+1];return{file:"m"+ids.indexOf(i.mediaId),trimIn:i.trimIn,dur:i.dur,speed:i.speed,start:i.start,volume:i.volume,curve:i.duck<1?Array.from({length:Math.ceil(i.dur*50)+1},(_,n)=>+duckGain(i,i.start+n*.02).toFixed(3)):null,fadeIn:i.fadeIn,fadeOut:i.fadeOut,joinIn:joined.has(i.id),joinOut:i.lane==="main"&&!!nx&&joined.has(nx.id)}});
    await post(`/${id}/items.json`,JSON.stringify({fps:FPS,total:n/FPS,items}));
    const out=await (await fetch(`/api/export/${id}/out.mp4`)).blob();if(!exporting)return;
    exporting=false;recMime="video/mp4";recChunks=[out];onRecStop();window.lastExportId=id;saveVideo($("#saveVideo"));
  }catch(e){if(exporting){exporting=false;$("#exportCard").innerHTML=`<h2>Export stopped</h2><p class="note">${esc(e.message||String(e))}. Your timeline is safe.</p><button class="btn" id="closeExport">Close</button>`}}
  finally{exporting=false;try{enc.close()}catch(e){}seek(keep)}}
startExport=exactExport;window.openEditByKey=openEdit;
$("#exportBtn").addEventListener("click",()=>{const p=$("#exportCard .note");if(p&&window.adstudioLocal&&window.VideoEncoder)p.textContent=`${fmtS(total())} · ${P.aspect} · MP4, 30 fps, sound at −14 LUFS. Every frame is drawn one by one, so a busy computer can't make the video lag.`});

/* "Write ideas" and "Review my video" use the same AI model on this computer as the chat */
async function localAI(){const d=await (await fetch("/api/brain")).json().catch(()=>({}));if(!d.model)return;
  const write=async(prompt,o={},json=false)=>{const images=[];for(const b of o.images||[]){const u=new Uint8Array(await b.arrayBuffer());let s="";for(const x of u)s+=String.fromCharCode(x);images.push(btoa(s))}
    const r=await fetch("/api/brain/write",{method:"POST",headers:{...H,"Content-Type":"application/json"},body:JSON.stringify({prompt,images,json})}),t=await r.json();if(!r.ok)throw new Error(t.error);o.onText&&o.onText({text:t.text});return t.text};
  write.json=async(p,o)=>JSON.parse(await write(p,o,true));write.limits=async()=>({images:{maxCount:4}});capCache.sample=Promise.resolve(write)}

fetch("/api/health").then(r=>r.json()).then(async d=>{if(d.app!=="adstudio")return;window.adstudioLocal=true;await booted;addCard();loadList();soundLib();renderCuts();voice.setup();localAI();fonts.setup();ads.setup();menu.setup();design.setup();styler.setup();
  new EventSource("/api/live").onmessage=e=>onCommand(JSON.parse(e.data))}).catch(()=>{});
})();
