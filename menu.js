"use strict";
/* Right-click menu for the timeline, the preview and the media panel, with the clip tools behind it. */
const menu=(()=>{
let clip=null,look=null,box=null,busy=false;
const isMac=/Mac/.test(navigator.platform),K=s=>isMac?s.replace("Ctrl+","⌘"):s,cur=()=>sel&&getItem(sel),over=it=>T>it.start+.05&&T<it.start+it.dur-.05,locked=it=>!!trk(it.lane).lock,visual=it=>it.kind==="video"||it.kind==="image";
const kindOf=it=>it.kind==="text"?"text":it.kind==="audio"?"audio":"visual";
const LOOK={text:["font","weight","size","color","stroke","strokeW","shadow","glow","bg","bgColor","bgOpacity","align","caps","italic","maxW","animIn","animOut","animDur","loop","hl","hlBg","opacity","rot","scale","x","y"],visual:["x","y","scale","rot","opacity","fit","mask","kenburns","preset","adj","transIn","transOut","transDur","flip"],audio:["volume","fadeIn","fadeOut","duck"]};
const copyOf=it=>JSON.parse(JSON.stringify(it));
/* caption and sound links belong to the old footage: once it is swapped or reversed they keep their place instead */
const free=it=>{for(const i of P.items)if(i!==it&&i.src&&i.start>=it.start-.01&&i.start<it.start+it.dur)delete i.src};
const done=()=>{cleanupEls();if(magnet)packMain();renderAll();seek(Math.min(T,total()))};

function copy(){const it=cur();if(!it)return;clip=copyOf(it);toast("Copied")}
function cut(){const it=cur();if(!it||locked(it))return;clip=copyOf(it);deleteSelected()}
function paste(){if(!clip)return toast("Copy a clip first");if(clip.kind!=="text"&&!media[clip.mediaId])return toast("That file is no longer in this project");if(locked(clip))return toast("This track is locked");
  pushHistory();const b=copyOf(clip);b.id=uid();b.off=false;delete b.src;delete b.brandBit;b.start=b.lane==="main"&&magnet?Math.max(0,T-.0005):T;P.items.push(b);sel=b.id;done()}
function trim(side){const it=cur()||P.items.find(i=>i.lane==="main"&&over(i));if(!it||!over(it))return toast("Move the playhead over the clip first");if(locked(it))return toast("This track is locked");pushHistory();const off=T-it.start,at=it.start;
  if(side==="right"){it.dur=off;it.transOut&&(it.transOut="none")}else{it.start=T;it.dur-=off;if(hasAudio(it))it.trimIn+=off*it.speed;if(it.words)it.words=it.words.map(w=>w.map(x=>x-off*(it.rate||1)))}
  relink(it);done();if(side==="left"&&it.lane==="main"&&magnet)seek(at)}
function copyLook(){const it=cur();if(!it)return;const s=it.dis?{...it,...it.dis}:it,k=kindOf(it);look={k,v:copyOf(Object.fromEntries(LOOK[k].filter(f=>s[f]!==undefined).map(f=>[f,s[f]])))};toast("Look copied")}
function pasteLook(it){const v=copyOf(look.v);if(it.isCaption){delete v.x;delete v.y}if(it.dis&&v.opacity!=null){it.dis.opacity=v.opacity;delete v.opacity}Object.assign(it,v)}
function toCaptions(){const it=cur();copyLook();pushHistory();let n=0;for(const i of P.items)if(i!==it&&i.isCaption&&!locked(i)){Object.assign(i,copyOf(look.v));n++}renderAll();toast(n+" captions now have this look")}
function hide(){const it=cur();pushHistory();if(it.dis){Object.assign(it,it.dis);delete it.dis}else{it.dis={opacity:it.opacity??1,muted:!!it.muted};it.opacity=0;it.muted=true}renderAll()}
function setSpeed(v){const it=cur();pushHistory();it.dur=it.dur*it.speed/v;it.speed=v;relink(it);done()}
function layer(front){const it=cur();pushHistory();P.items=P.items.filter(i=>i!==it);front?P.items.push(it):P.items.unshift(it);renderAll()}
function extract(){const it=cur(),m=media[it.mediaId];if(!m.peaks||!m.peaks.some(v=>v>.004))return toast("This clip has no sound");
  const clash=l=>P.items.some(i=>i.lane===l&&!i.off&&i.start<it.start+it.dur-.01&&i.start+i.dur>it.start+.01),lane=["a1","a2"].find(l=>!clash(l)&&!trk(l).lock)||"a2";pushHistory();
  const a=newMediaItem(m,lane,it.start);Object.assign(a,{kind:"audio",dur:it.dur,trimIn:it.trimIn,speed:it.speed,volume:it.volume,fadeIn:it.fadeIn||0,fadeOut:it.fadeOut||0,kenburns:false});if(it.voice)a.voice=it.voice;if(it.duck!=null)a.duck=it.duck;it.muted=true;delete it.voice;P.items.push(a);sel=a.id;done();toast("Sound is now on its own track")}
async function freeze(){const it=cur();if(it.kind!=="video"||!over(it))return toast("Move the playhead over the clip first");const m=media[it.mediaId],v=document.createElement("video");v.muted=true;v.preload="auto";v.src=m.url;await once(v,"loadeddata");v.currentTime=it.trimIn+(T-it.start)*it.speed;await once(v,"seeked",8000);
  const c=document.createElement("canvas");c.width=v.videoWidth;c.height=v.videoHeight;c.getContext("2d").drawImage(v,0,0);v.removeAttribute("src");v.load();
  const at=T,pic=await addMediaFromBlob(await new Promise(r=>c.toBlob(r,"image/png")),m.name.replace(/\.\w+$/,"")+" freeze.png");pushHistory();const b=splitItem(it,at),f=newMediaItem(pic,it.lane,at);
  for(const k of["x","y","scale","rot","opacity","fit","mask","preset","adj","flip"])if(it[k]!==undefined)f[k]=copyOf({v:it[k]}).v;f.dur=2;f.kenburns=false;
  if(it.lane==="main"&&magnet)f.start=at-.0005;else b.start+=2;P.items.push(f);sel=f.id;done();renderMedia()}
async function reverse(){const it=cur(),m=media[it.mediaId],len=it.dur*it.speed;if(len>60)return toast("Reverse works on clips up to 60 seconds. Split it first");const id=it.id,r=await fetch(`/api/reverse?start=${it.trimIn}&dur=${len}`,{method:"POST",headers:{"X-AdStudio":"1"},body:m.blob});
  if(!r.ok)throw new Error((await r.json()).error||"Reverse failed");const n=await addMediaFromBlob(await r.blob(),m.name.replace(/\.\w+$/,"")+" reversed.mp4"),x=getItem(id);if(!x)return;pushHistory();free(x);x.mediaId=n.id;x.trimIn=0;x.dur=Math.min(x.dur,n.duration/x.speed);delete x.src;done();renderMedia()}
const pick=accept=>new Promise(r=>{const i=document.createElement("input");i.type="file";i.accept=accept;i.onchange=()=>r(i.files[0]);i.oncancel=()=>r(null);i.click()});
async function replace(){const it=cur(),id=it.id,f=await pick(it.kind==="audio"?"audio/*,video/*":"video/*,image/*");if(!f)return;const m=await addMediaFromBlob(f,f.name),x=getItem(id);if(!x)return;if(x.kind==="audio"?m.type==="image":m.type==="audio"){removeMedia(m.id);return toast("That kind of file does not fit here")}
  pushHistory();free(x);delete x.src;x.mediaId=m.id;if(x.kind!=="audio")x.kind=m.type;x.trimIn=0;if(m.type!=="image")x.dur=Math.min(x.dur,m.duration/x.speed);x.kenburns=m.type==="image";done();renderMedia();toast("Replaced. The look and timing stay the same")}
async function addHere(){const f=await pick("video/*,image/*,audio/*");if(!f)return;const at=T,m=await addMediaFromBlob(f,f.name);pushHistory();const it=newMediaItem(m,m.type==="audio"?"a1":"main",m.type==="audio"||!magnet?at:Math.max(0,at-.0005));P.items.push(it);sel=it.id;done();renderMedia();renderAudioList()}
async function savePic(){const t=T;pause();await frameAt(t);const c=document.createElement("canvas"),[w,h]=canvasSize(1080);c.width=w;c.height=h;renderFrame(c.getContext("2d"),w,h,t,false);const u=URL.createObjectURL(await new Promise(r=>c.toBlob(r,"image/png"))),a=document.createElement("a");a.href=u;a.download=`${(P.name||"frame").replace(/[^\w\- ]+/g,"")} ${t.toFixed(1)}s.png`;a.click();setTimeout(()=>URL.revokeObjectURL(u),4000);toast("Picture saved to Downloads")}
const work=(say,f)=>async()=>{if(busy)return;busy=true;pause();toast(say);try{await f()}catch(e){toast(e.message||"That did not work")}finally{busy=false}};

/* rows: [label, action, shortcut, disabled] · "-" is a line · {speed:1} is the row of speeds */
function forClip(it){const L=locked(it),track=["Unlock track",()=>{pushHistory();P.tracks={...P.tracks,[it.lane]:{...trk(it.lane),lock:false}};renderAll()}];if(L)return[["Copy",copy,"Ctrl+C"],"-",track];
  const m=media[it.mediaId],v=it.kind==="video",on=over(it),same=look&&look.k===kindOf(it);
  return[["Cut",cut,"Ctrl+X"],["Copy",copy,"Ctrl+C"],["Paste",paste,"Ctrl+V",!clip],["Duplicate",duplicateSelected,"Ctrl+D"],["Delete",deleteSelected,"Del"],"-",
    ["Split",()=>{pushHistory();splitItem(it,T);done()},"S",!on],["Delete left side",()=>trim("left"),"Q",!on],["Delete right side",()=>trim("right"),"W",!on],"-",
    ["Copy look",copyLook,"Ctrl+Alt+C"],["Paste look",()=>{pushHistory();pasteLook(it);renderAll()},"Ctrl+Alt+V",!same],it.isCaption&&["Use this look on all captions",toCaptions],
    it.kind==="text"&&"-",it.kind==="text"&&["Edit text",editText],m&&"-",v&&m&&["Freeze frame",work("Freezing the frame",freeze),"",!on],v&&m&&["Reverse",work("Reversing the clip",reverse)],visual(it)&&[it.flip?"Undo mirror":"Mirror",()=>{pushHistory();it.flip=!it.flip;renderAll()}],
    v&&m&&!it.muted&&["Extract audio",extract],m&&["Replace file",work("Choose the new file",replace)],hasAudio(it)&&!it.dis&&[it.muted?"Unmute":"Mute",()=>{pushHistory();it.muted=!it.muted;renderAll()}],hasAudio(it)&&{speed:it.speed},
    "-",visual(it)&&[it.fit==="cover"?"Fit whole picture":"Fill the frame",()=>{pushHistory();it.fit=it.fit==="cover"?"contain":"cover";renderAll()}],it.kind!=="audio"&&["Reset position",()=>{pushHistory();Object.assign(it,{x:.5,y:.5,scale:1,rot:0});renderAll()}],
    it.kind!=="audio"&&it.lane!=="main"&&["Bring to front",()=>layer(true)],it.kind!=="audio"&&it.lane!=="main"&&["Send to back",()=>layer(false)],[it.dis?"Show clip":"Hide clip",hide,"H"]]}
function editText(){renderProps();const t=$("#props textarea")||document.querySelector("aside textarea[data-k=text],textarea[data-k=text]");if(t){t.focus();t.select()}}
const forEmpty=lane=>[["Paste here",paste,"Ctrl+V",!clip],"-",["Add text here",()=>{pushHistory();const n=newTextItem(T,"title");n.lane=P.items.some(i=>i.lane==="t2"&&n.start<i.start+i.dur&&n.start+n.dur>i.start)?"t1":"t2";P.items.push(n);sel=n.id;renderAll();editText()}],["Add a file here",work("Choose a file",addHere)],"-",
  ["Close all gaps",()=>{pushHistory();packMain();renderAll()},"",magnet||!mainClips().length],lane&&[trk(lane).lock?"Unlock track":"Lock track",()=>{pushHistory();P.tracks={...P.tracks,[lane]:{...trk(lane),lock:!trk(lane).lock}};renderAll()}],["Undo",undo,"Ctrl+Z",!undoSt.length],["Redo",redo,"Ctrl+Shift+Z",!redoSt.length]];
const forStage=()=>[["Paste",paste,"Ctrl+V",!clip],["Add text",forEmpty()[2][1]],"-",["Save this frame as a picture",work("Saving the picture",savePic)],["Full screen",()=>$("#fullBtn").click()]];
const forMedia=m=>[["Add to timeline",()=>addToTimeline(m,m.type==="audio"?"a1":"main")],m.type!=="audio"&&["Add as overlay",()=>addToTimeline(m,"ov")],"-",["Remove from project",()=>{removeMedia(m.id);renderAudioList()}]];

function close(){if(!box)return;box.remove();box=null}
function open(rows,x,y){close();rows=rows.filter(Boolean).filter((r,i,a)=>r!=="-"||i&&i<a.length-1&&a[i-1]!=="-");if(!rows.length)return;box=document.createElement("div");box.className="ctx";box.setAttribute("role","menu");
  for(const r of rows){if(r==="-"){box.append(document.createElement("hr"));continue}
    if(r.speed){const d=document.createElement("div");d.className="ctxsp";d.innerHTML="<span>Speed</span>";for(const v of[.5,1,1.5,2]){const b=document.createElement("button");b.textContent=v+"×";b.setAttribute("role","menuitem");b.classList.toggle("on",Math.abs(r.speed-v)<.01);b.onclick=()=>{close();setSpeed(v)};d.append(b)}box.append(d);continue}
    const b=document.createElement("button");b.setAttribute("role","menuitem");b.disabled=!!r[3];b.innerHTML=`<span>${esc(r[0])}</span>${r[2]?`<kbd>${esc(K(r[2]))}</kbd>`:""}`;b.onclick=()=>{close();r[1]()};box.append(b)}
  document.body.append(box);const w=box.offsetWidth,h=box.offsetHeight;box.style.left=Math.max(6,Math.min(x,innerWidth-w-6))+"px";box.style.top=Math.max(6,Math.min(y,innerHeight-h-6))+"px";const f=box.querySelector("button:not(:disabled)");f&&f.focus({preventScroll:true})}
const blocked=()=>exporting||ads.peeking();
function setup(){
  const on=(el,f)=>el.addEventListener("contextmenu",e=>{if(blocked())return e.preventDefault();const r=f(e);if(r){e.preventDefault();open(r,e.clientX,e.clientY)}});
  const choose=id=>{if(sel!==id){sel=id;renderTimeline();renderProps();refreshContextTabs()}};
  on($("#lanes"),e=>{const c=e.target.closest(".clip"),it=c&&getItem(c.dataset.id);if(it){choose(it.id);return forClip(it)}const l=e.target.closest(".lane");return forEmpty(l&&l.dataset.lane)});
  on(cv,()=>cur()?forClip(cur()):forStage());
  for(const g of["#mediaGrid","#audioGrid"])on($(g),e=>{const c=e.target.closest(".mcard"),m=c&&media[c.dataset.mid];return m&&forMedia(m)});
  addEventListener("pointerdown",e=>{if(box&&!box.contains(e.target))close()},true);addEventListener("blur",close);addEventListener("resize",close);document.addEventListener("wheel",e=>{if(box&&!box.contains(e.target))close()},{passive:true,capture:true});
  document.addEventListener("keydown",e=>{
    if(box){const l=[...box.querySelectorAll("button:not(:disabled)")],i=l.indexOf(document.activeElement);if(e.key==="Escape"||e.key==="Tab")close();else if(e.key==="ArrowDown"||e.key==="ArrowRight")l[(i+1)%l.length].focus();else if(e.key==="ArrowUp"||e.key==="ArrowLeft")l[(i-1+l.length)%l.length].focus();else if(e.key==="Enter"||e.key===" "){e.stopImmediatePropagation();return}else return;e.preventDefault();e.stopImmediatePropagation();return}
    if(blocked()||!$("#exportModal").hidden||/^(input|textarea|select)$/i.test(e.target.tagName)||e.target.isContentEditable)return;const mod=e.ctrlKey||e.metaKey,k=e.key.toLowerCase(),code=e.code;let f=null;
    if(mod&&e.altKey){if(code==="KeyC"&&cur())f=copyLook;else if(code==="KeyV"&&cur())f=()=>{if(!look||look.k!==kindOf(cur()))return toast("Copy the look of a similar clip first");if(locked(cur()))return toast("This track is locked");pushHistory();pasteLook(cur());renderAll()}}
    else if(mod&&!e.shiftKey){if(k==="c"&&cur()&&!String(getSelection()))f=copy;else if(k==="x"&&cur())f=cut;else if(k==="v"&&clip)f=paste}
    else if(!mod&&!e.altKey){if(k==="q")f=()=>trim("left");else if(k==="w")f=()=>trim("right");else if(k==="h"&&cur()&&!locked(cur()))f=hide}
    if(f){e.preventDefault();f()}},true)}
return{setup,forClip,open,close,run:(it,name)=>{sel=it.id;const r=forClip(it).filter(Array.isArray).find(r=>r[0]===name);if(!r)throw new Error("No "+name);if(r[3])throw new Error(name+" is off");return r[1]()},state:()=>({clip:!!clip,look:look&&look.k,busy})}})();
