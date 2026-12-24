"use strict";
/* Sound library in the Audio tab. Effects: github.com/Reodelbasalan/adbertiser-sfx (CC0), loaded one by one when used.
   Music: the files in your own editing folder, only when AdStudio runs on your computer. */
const SFX_REPO="https://raw.githubusercontent.com/Reodelbasalan/adbertiser-sfx/main/";
const sndLib={kind:"sfx",cat:"whoosh",q:"",sfx:null,music:null,show:40,play:null};
const sfxId=f=>"sfx_"+f.replace(/^sounds\//,"").replace(/\W/g,"_");
async function sfxMedia(file){const id=sfxId(file);if(media[id])return media[id];const r=await fetch(SFX_REPO+file);if(!r.ok)throw new Error("Could not download that sound");return addMediaFromBlob(await r.blob(),file.split("/").pop(),id)}
/* the sound that belongs to a transition follows its clip */
async function transSound(it){P.items=P.items.filter(i=>i.forTrans!==it.id);const k=(it.transIn||"").slice(2);if(!isPair(it)||!$("#trSnd").checked||!pairA(it))return;
  try{const m=await sfxMedia("sounds/"+PAIR[k].snd+".wav");if(!getItem(it.id)||it.transIn!=="x:"+k)return;P.items=P.items.filter(i=>i.forTrans!==it.id);
    const s=newMediaItem(m,"fx",Math.max(0,it.start-.04));s.volume=.45;s.forTrans=it.id;P.items.push(s);renderAll()}catch(e){toast("The sound could not be downloaded. The transition still works.")}}
function followTrans(){for(const s of P.items)if(s.forTrans){const it=getItem(s.forTrans);if(it&&isPair(it))s.start=Math.max(0,it.start-.04);else s.gone=true}P.items=P.items.filter(i=>!i.gone)}
{const base=syncLinked;syncLinked=function(){base();followTrans()}}
/* put a library sound on the timeline: music goes under the video, effects at t */
async function placeSound(x,t){let it;
  if(x.key){let m=media["m"+x.key];if(!m){const r=await fetch("/api/src/"+x.key+".flac");if(!r.ok)throw new Error("Could not load that music");m=await addMediaFromBlob(await r.blob(),x.name+".flac","m"+x.key)}
    const talks=P.items.some(i=>i.lane==="main"&&hasAudio(i)&&!i.muted&&i.volume>0)||P.items.some(i=>i.voice),end=total();it=newMediaItem(m,"a2",t);if(end>t+1)it.dur=Math.min(it.dur,end-t);it.volume=talks?.14:.6;it.fadeIn=.2;it.fadeOut=Math.min(1.5,it.dur/4)}
  else{it=newMediaItem(await sfxMedia(x.file),"fx",t);it.volume=.6}
  P.items.push(it);return it}
async function soundLib(){const box=$("#sndLib");if(!box)return;const L=sndLib;
  if(!L.sfx)try{L.sfx=(await (await fetch(SFX_REPO+"catalog.json")).json()).map(x=>({name:x.name.replace(/_/g," "),tag:x.category,dur:x.duration,file:x.file,words:(x.tags||[]).join(" ")+" "+(x.description||"")}))}catch(e){L.sfx=[]}
  if(!L.music)L.music=window.adstudioLocal?await fetch("/api/music").then(r=>r.json()).then(d=>d.music).catch(()=>[]):[];
  if(!L.sfx.length&&!L.music.length){box.innerHTML='<p class="note">The sound library needs internet the first time.</p>';return}
  box.innerHTML=`<div class="seg">${[["sfx","Sound effects",L.sfx],["music","My music",L.music]].filter(x=>x[2].length).map(([k,n,l])=>`<button data-kind="${k}">${n} · ${l.length}</button>`).join("")}</div>
    <input type="search" id="sndFind" placeholder="Search sounds" aria-label="Search sounds"><select id="sndCat" aria-label="Category"></select><div class="sndlist" id="sndList"></div><button class="btn sm" id="sndMore">Show more</button>`;
  const cats=()=>{const l=L[L.kind],t=[...new Set(l.map(x=>x.tag))].sort();$("#sndCat").innerHTML='<option value="">All categories</option>'+t.map(c=>`<option value="${esc(c)}">${esc(c[0]?c[0].toUpperCase()+c.slice(1):"Other")}</option>`).join("");$("#sndCat").value=t.includes(L.cat)?L.cat:"";L.cat=$("#sndCat").value};
  box.onclick=async e=>{const k=e.target.closest("[data-kind]"),p=e.target.closest("[data-hear]"),a=e.target.closest("[data-add]");
    if(k){L.kind=k.dataset.kind;L.cat=L.kind==="sfx"?"whoosh":"";L.show=40;cats();draw()}
    else if(p){const x=L[L.kind][+p.dataset.hear];if(L.play){L.play.pause();const same=L.play.x===x;L.play=null;if(same){draw();return}}const u=L.play=new Audio(x.key?"/api/src/"+x.key:SFX_REPO+x.file);u.x=x;u.volume=.7;u.onended=()=>{if(L.play===u)L.play=null;draw()};u.play().catch(()=>toast("Could not play that sound"));draw()}
    else if(a){const x=L[L.kind][+a.dataset.add];a.disabled=true;L.play&&L.play.pause();L.play=null;
      try{pushHistory();const it=await placeSound(x,T);sel=it.id;renderAll();toast(x.key?x.name+" added under your video":x.name+" added at "+fmtT(T))}
      catch(err){toast(err.message)}draw()}
    else if(e.target.id==="sndMore"){L.show+=60;draw()}};
  $("#sndFind").oninput=e=>{L.q=e.target.value.toLowerCase().trim();L.show=40;draw()};$("#sndCat").onchange=e=>{L.cat=e.target.value;L.show=40;draw()};
  function draw(){$$("#sndLib [data-kind]").forEach(b=>b.classList.toggle("on",b.dataset.kind===L.kind));
    const hit=L[L.kind].map((x,i)=>[x,i]).filter(([x])=>L.q?(x.name+" "+x.tag+" "+(x.words||"")).toLowerCase().includes(L.q):!L.cat||x.tag===L.cat);
    $("#sndList").innerHTML=hit.slice(0,L.show).map(([x,i])=>{const on=L.play&&L.play.x===x;return`<div class="snd${on?" on":""}"><button data-hear="${i}" aria-label="${on?"Stop":"Play"} ${esc(x.name)}"><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="${on?"M7 6h10v12H7z":"M8 5v14l11-7z"}"/></svg></button><b title="${esc(x.name)}">${esc(x.name)}</b><small>${x.dur?fmtS(x.dur):""}</small><button data-add="${i}" aria-label="Add ${esc(x.name)}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 6v12M6 12h12"/></svg></button></div>`}).join("")||'<p class="note">Nothing matches that search.</p>';
    $("#sndMore").hidden=hit.length<=L.show}
  cats();draw()}
if(!/^(localhost|127\.0\.0\.1)$/.test(location.hostname))booted.then(soundLib);
