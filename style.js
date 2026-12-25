"use strict";
/* Copy a style: style.py reads a sample video (cut speed, captions, title, colours) and this puts that style on the open edit.
   Only the look is copied. The sample's own clips, words and music are never used. */
const styler=(()=>{
const KEY="adstudio.styles",saved=()=>{try{return JSON.parse(localStorage.getItem(KEY)||"[]")}catch(e){return[]}};
const talking=i=>i.kind==="video"&&!trk("main").lock;
/* what was found, in plain words */
function words(s){const o=[`${s.cuts} cuts, a new shot every ${s.shot.toFixed(1)}s`];
  if(s.captions)o.push(`captions: ${s.captions.words} word${s.captions.words>1?"s":""} at a time${s.captions.caps?", ALL CAPS":""}${s.captions.outline?", outlined":""}`);else o.push("no captions found");
  if(s.title)o.push("a title at the start");o.push(s.look.warm>.06?"warm colours":s.look.warm<-.06?"cool colours":"neutral colours");return o}
/* the same measures as style.py, on the open edit */
async function look(){const c=document.createElement("canvas");c.width=48;c.height=84;const x=c.getContext("2d",{willReadFrequently:true}),st=[],keep=T,n=6;
  for(let k=0;k<n;k++){const im=await createImageBitmap(await frameAt(total()*(k+.5)/n));x.drawImage(im,0,0,48,84);const d=x.getImageData(0,0,48,84).data;let y=0,yy=0,s=0,w=0;const N=d.length/4;
    for(let i=0;i<d.length;i+=4){const r=d[i]/255,g=d[i+1]/255,b=d[i+2]/255,l=.299*r+.587*g+.114*b,mx=Math.max(r,g,b);y+=l;yy+=l*l;s+=(mx-Math.min(r,g,b))/(mx+.001);w+=r-b}
    st.push([y/N,Math.sqrt(Math.max(0,yy/N-(y/N)**2)),s/N,w/N])}
  seek(keep);const m=k=>st.reduce((a,v)=>a+v[k],0)/n;return{bright:m(0),contrast:m(1),sat:m(2),warm:m(3)}}
function regroup(n){const out=[];
  for(const c of P.items){if(!(c.isCaption&&c.kind==="text"&&!c.off&&!trk(c.lane).lock&&c.words)){out.push(c);continue}
    const w=c.text.split(/\s+/).filter(Boolean);if(w.length!==c.words.length||w.length<=n*1.5){out.push(c);continue}
    const size=Math.ceil(w.length/Math.round(w.length/n));
    for(let k=0;k<w.length;k+=size){const ws=c.words.slice(k,k+size),a=k?ws[0][0]:0,next=c.words[k+size],end=next?next[0]:c.dur*(c.rate||1),b=JSON.parse(JSON.stringify(c)),r=c.rate||1;if(k)b.id=uid();
      b.text=w.slice(k,k+size).join(" ");b.words=ws.map(q=>[q[0]-a,q[1]-a]);b.start=c.start+a/r;b.dur=Math.max(.08,(end-a)/r);if(c.src)b.src={...c.src,t:c.src.t+a,d:Math.max(.08,end-a)};out.push(b)}}
  P.items=out}
/* cut long takes at the pace of the sample, between words, with a closer angle on every other piece */
function pace(shot){const caps=P.items.filter(i=>i.isCaption&&!i.off).map(i=>i.start).sort((a,b)=>a-b);let made=0;
  for(const c of mainClips().filter(talking)){if(c.dur<shot*1.6||made>150)continue;const n=Math.round(c.dur/shot),end=c.start+c.dur;let cur=c,base=c.scale;
    for(let k=1;k<n;k++){const want=c.start+shot*k,near=caps.filter(t=>Math.abs(t-want)<shot*.4).sort((a,b)=>Math.abs(a-want)-Math.abs(b-want))[0]??want;
      if(near-cur.start<.6||cur.start+cur.dur-near<.6)continue;cur=splitItem(cur,near);made++;cur.scale=k%2?(base>1.08?base/1.14:base*1.14):base;cur.transIn="none"}}
  return made}
async function apply(s,name=""){if(!mainClips().length)throw new Error("Put your own video on the timeline first, then copy the style");
  const did=[],step=async(who,say,f)=>{const was=crew.snap();const r=f();if(magnet)packMain();cleanupEls();renderAll();await crew.point(was,say,who);return r};
  pause();const mine=await look();pushHistory();if(P.full)P.full.off=true;
  const made=await step("cut","pace "+s.shot+"s",()=>pace(clamp(s.shot,.9,8)));if(made)did.push(`${made} new cuts at the sample's pace`);
  const cap=s.captions,has=P.items.some(i=>i.isCaption&&!i.off);
  if(cap&&has){await step("caption","caption style",()=>{regroup(clamp(cap.words,1,7));for(const i of P.items){if(!i.isCaption||trk(i.lane).lock)continue;
      Object.assign(i,{color:cap.color,y:clamp(cap.y,.08,.92),size:clamp(cap.height*1920/(cap.caps?1.83:2.16),34,110),caps:cap.caps,strokeW:cap.outline?Math.max(5,i.strokeW||0):0,stroke:cap.outline?"#000000":i.stroke});
      if(cap.highlight&&i.words){i.loop="karaoke";i.hl=cap.highlight}else if(i.loop==="karaoke")i.loop="none"}});did.push("caption look, size and position")}
  const heads=P.items.filter(i=>i.kind==="text"&&i.lane==="t2"&&!i.off&&i.start<1.5);
  if(s.title&&heads.length&&!trk("t2").lock){await step("title","title style",()=>{for(const i of heads)Object.assign(i,{color:s.title.color,y:clamp(s.title.y,.08,.85),size:clamp(s.title.height*1920/2.2,48,130)})});did.push("title look")}
  if(!trk("main").lock){const d={b:clamp(Math.round((s.look.bright-mine.bright)*70),-18,18),c:clamp(Math.round((s.look.contrast-mine.contrast)*120),-18,18),s:clamp(Math.round((s.look.sat-mine.sat)*110),-30,30)},w=s.look.warm-mine.warm;
    await step("clip","colours",()=>{for(const i of mainClips()){i.adj={...i.adj};for(const k in d)i.adj[k]=clamp((i.adj[k]||0)+d[k],-60,60);if(Math.abs(w)>.05&&i.preset==="none")i.preset=w>0?"warm":"cool"}});did.push("colours")}
  if(name){const l=saved().filter(x=>x.name!==name);l.unshift({name,style:s});try{localStorage.setItem(KEY,JSON.stringify(l.slice(0,12)))}catch(e){}draw()}
  return did}
let busy=false;
async function fromFile(f){if(busy)return;const out=$("#styOut");busy=true;out.textContent="Watching the sample. This takes about half a minute.";
  try{const r=await fetch("/api/style",{method:"POST",headers:{"X-AdStudio":"1"},body:f}),s=await r.json();if(!r.ok||s.error)throw new Error(s.error||"The sample could not be read");
    out.textContent="Found: "+words(s).join("; ")+".";const did=await apply(s,f.name.replace(/\.\w+$/,"").slice(0,40));out.textContent+="\nCopied: "+(did.join(", ")||"nothing to change")+". Ctrl+Z undoes it."}
  catch(e){out.textContent=e.message}finally{busy=false}}
function draw(){const b=$("#styList");if(!b)return;const l=saved();b.hidden=!l.length;b.innerHTML=l.map((x,i)=>`<button class="chip" data-sty="${i}" title="Use this style again">${esc(x.name)}</button>`).join("")}
function setup(){const d=document.createElement("div");d.className="aicard sty";d.innerHTML=`<h3>Copy a style</h3><p class="note">Give a sample video you like. Your open edit gets its cut speed, caption look, title and colours.</p><label class="btn" id="styBtn">Choose a sample video<input type="file" id="styFile" accept="video/*" hidden></label><div class="chips" id="styList"></div><p class="note" id="styOut" style="white-space:pre-line"></p>`;
  $("#aiCard").after(d);$("#styFile").onchange=e=>{const f=e.target.files[0];e.target.value="";if(f)fromFile(f)};
  $("#styList").onclick=e=>{const b=e.target.closest("[data-sty]");if(!b||busy)return;busy=true;apply(saved()[+b.dataset.sty].style).then(d=>$("#styOut").textContent="Copied: "+d.join(", ")+". Ctrl+Z undoes it.",e=>$("#styOut").textContent=e.message).finally(()=>busy=false)};draw()}
return{apply,setup,words,look}})();
