"use strict";
/* Say it or type it, in Taglish or English, and the AI cursors do it on the timeline. "Download" exports and saves the video.
   Speech is heard by listen.py on this computer. Commands are matched by the rules below, so nothing is sent online. */
const voice=(()=>{
const COLORS={yellow:"#ffe14d",dilaw:"#ffe14d",red:"#ff3b3b",pula:"#ff3b3b",blue:"#3b8bff",asul:"#3b8bff",white:"#ffffff",puti:"#ffffff",black:"#000000",itim:"#000000",green:"#38d66b",berde:"#38d66b",pink:"#ff6fb5",orange:"#ff9330",purple:"#a066ff",violet:"#a066ff",gold:"#e8b84a",ginto:"#e8b84a"};
const NUM={one:1,isa:1,isang:1,two:2,dalawa:2,dalawang:2,three:3,tatlo:3,tatlong:3,four:4,apat:4,five:5,lima:5,limang:5,six:6,anim:6,seven:7,pito:7,eight:8,walo:8,nine:9,siyam:9,ten:10,sampu:10};
const ORD=[/\b(first|1st|una|unang)\b/,/\b(second|2nd|pangalawa|pangalawang|ikalawa|ikalawang)\b(?! mark)/,/\b(third|3rd|pangatlo|pangatlong|ikatlo|ikatlong)\b/,/\b(fourth|4th|pang-?apat na|pang-?apat|ikaapat)\b/,/\b(fifth|5th|pang-?lima|pang-?limang|ikalima)\b/];
const PAIR_ALIAS={whip:"whip","light leak":"lightleak","cross zoom":"crosszoom","zoom in":"zoomin","zoom out":"zoomout",pixel:"pixelize","fade to black":"dip","dip to black":"dip",iris:"circle",crossfade:"fade"};
const FILTER_ALIAS={"black and white":"bw","black & white":"bw",cinematic:"cine",sepia:"vintage",luma:"vintage"};
const ADD=/\b(add|mag-?add|i-?add|lagyan|maglagay|ilagay|dagdagan|magdagdag|put|insert|gawan|place)\b/,DEL=/\b(delete|i-?delete|remove|i-?remove|tanggalin|alisin|burahin|cut out|erase)\b/;
/* "g na yan" = approved: export and download. Only when it is the whole step, so "ok na yan yung captions" does nothing. */
const GO=/^ (?:(?:(?:okay|ok|oks|sige|oo|yes|ayan|ayos|bro|bre) )*(?:g|gi|gee|ji|god|gun|gan|go|game|gora|okay|ok|oks|approved?|goods?|pasado) ?(?:na|nayan|natoh?)(?: (?:na|yan|iyan|to|ito|toh|bro|bre|po|sya|siya))* )+$|^ (?:sige |okay |ok )?(?:gina ?yan|jina ?yan|ginayan) (?:bro )?$/;
/* words the speech model often mishears */
const norm=s=>" "+s.toLowerCase().replace(/^\s*(i-?)?(ando|andu|undu|and do)\b/,"undo").replace(/\b(ng|a|nang) (wish|woosh|wush|wuss|swoosh)\b/g,"$1 whoosh").replace(/[“”"]/g,"").replace(/[,.!?;]+(?=\s|$)/g," ").replace(/\s+/g," ").trim()+" ";
const open=l=>!trk(l).lock;
const number=s=>{const m=s.match(/(\d+(?:\.\d+)?)/);if(m)return+m[1];for(const w of s.split(/\s+/))if(NUM[w])return NUM[w];return null};
const seconds=s=>{const m=s.match(/(\d+(?:\.\d+)?|[a-z]+)\s*(?:na )?(?:seconds?|segundo|secs?)\b/);return m?(isNaN(+m[1])?NUM[m[1]]??null:+m[1]):null};
const live=i=>!i.off&&open(i.lane);
const captions=()=>{const a=P.items.filter(i=>i.kind==="text"&&i.lane==="t1"&&live(i));const c=a.filter(i=>i.isCaption);return c.length?c:a};
const titles=()=>P.items.filter(i=>i.kind==="text"&&i.lane==="t2"&&live(i));
const music=()=>P.items.filter(i=>i.kind==="audio"&&!i.voice&&i.lane!=="fx"&&live(i)),sounds=()=>P.items.filter(i=>i.lane==="fx"&&live(i));
const talk=()=>{const v=P.items.filter(i=>i.voice&&live(i));return v.length?v:mainClips().filter(i=>i.kind==="video"&&live(i))};
const need=(l,what)=>{if(!l.length)throw new Error(`There is no ${what} to change here`);return l};
const clips=()=>need(mainClips().filter(live),"unlocked clip");
/* which clips a sentence is about; null = it did not say */
function which(s){const c=clips();if(/\b(lahat|all|every|each|bawat|buong|whole|entire)\b/.test(s))return c;if(/\b(last|huli|huling|dulo)\b/.test(s))return[c[c.length-1]];
  const k=ORD.findIndex(r=>r.test(s)),n=s.match(/\bclip(?: number| no)? (\d+|[a-z]+)\b/),i=k>=0?k+1:n?(+n[1]||NUM[n[1]]||0):0;
  if(!i)return null;if(!c[i-1])throw new Error(`There are only ${c.length} clips`);return[c[i-1]]}
const here=()=>{const s=sel&&getItem(sel);if(s&&s.kind!=="text"&&s.kind!=="audio"&&live(s))return[s];const c=clips();return[c.find(i=>T>=i.start&&T<i.start+i.dur)||c[c.length-1]]};
const longest=(s,names)=>names.filter(n=>s.includes(" "+n)).sort((a,b)=>b.length-a.length)[0];

/* one short sentence -> {who, say, go}. ctx.topic remembers what "it" is ("make captions yellow, then bigger") */
function understand(raw,ctx){const s=norm(raw),add=ADD.test(s),del=DEL.test(s);
  if(/\b(don'?t|do not|huwag|wag|never|hindi pa|di pa|not yet)\b/.test(s.replace(/’/g,"'")))return{free:true,skip:true,go:()=>{}};
  if(/\b(redo|i-?redo)\b/.test(s))return{who:"ai",say:"redo",free:true,go:redo};
  if(/\b(undo|i-?undo|bawiin|ibalik)\b/.test(s))return{who:"ai",say:"undo",free:true,go:()=>{if(!undoSt.length)throw new Error("Nothing to undo");undo()}};
  if(GO.test(s))return{download:1080};
  if(/\b(download|i-?download|mag-?download|export|i-?export|render|i-?render|i-?save|save)\b/.test(s))return{download:/\b(720|seven twenty)/.test(s)?720:1080};
  const o=s.match(/\b(?:open|buksan|i-?open)\b(?: mo)?(?: na)?(?: yung| ang| the)? (.+)/);if(o)return{who:"ai",say:"opening",free:true,go:()=>openByName(o[1].trim())};
  const asp=/16 ?[:x] ?9|sixteen nine|youtube|landscape|pahiga/.test(s)&&!/shorts/.test(s)?"16:9":/9 ?[:x] ?16|nine sixteen|tiktok|reels?\b|shorts|vertical|patayo/.test(s)?"9:16":/1 ?: ?1\b|square/.test(s)?"1:1":/4 ?: ?5|four five/.test(s)?"4:5":null;
  if(asp&&!add&&!del)return{who:"ai",say:asp,go:()=>{P.aspect=asp;applyAspect()}};
  const words=/\bcaptions?|\bsubtitles?/.test(s)?"captions":/\b(title|titles|pamagat|hook|text|headline)\b/.test(s)?"title":null;
  if(words==="title"&&add)return addTitle(raw,s);
  const color=Object.keys(COLORS).find(c=>new RegExp(`\\b${c}\\b(?! (?:and|&) white)`).test(s)),bigger=/\b(lakihan|palakihin|laki|bigger|larger|mas malaki)\b/.test(s),smaller=/\b(liitan|paliitin|smaller|mas maliit)\b/.test(s),
    up=/\b(itaas|taasan|higher|move up|sa taas|top)\b/.test(s),down=/\b(ibaba|babaan|sa baba|move down|bottom)\b/.test(s),noun=/\b(music|musika|clip|clips|video|boses|voice|sound|filter|volume)\b/.test(s);
  const sty=color||bigger||smaller||up||down;
  if(words||(!noun&&sty&&(!ctx.topic||ctx.topic==="captions"||ctx.topic==="title"))){const topic=words||ctx.topic||"captions",get=topic==="title"?titles:captions;
    if(sty||del){ctx.topic=topic;return{who:topic==="title"?"title":"caption",say:del?"removing":color||(bigger?"bigger":smaller?"smaller":up?"higher":"lower"),go:()=>{const l=need(get(),topic);
      if(del){const ids=new Set(l.map(i=>i.id));P.items=P.items.filter(i=>!ids.has(i.id));return}
      const ol=s.match(/(\w+) (?:na )?outline/),oc=ol&&COLORS[ol[1]],main=Object.keys(COLORS).find(c=>new RegExp(`\\b${c}\\b(?! (?:na )?outline)`).test(s));
      for(const i of l){if(main)i.color=COLORS[main];if(oc){i.stroke=oc;i.strokeW=Math.max(i.strokeW||0,6)}if(bigger)i.size=Math.min(240,i.size*1.2);if(smaller)i.size=Math.max(12,i.size/1.2);if(up)i.y=Math.max(.06,i.y-.1);if(down)i.y=Math.min(.94,i.y+.1)}}}}}
  /* sound */
  const loud=/\b(laksan|lakasan|palakasin|louder|turn up|raise|increase)\b/.test(s),quiet=/\b(hinaan|pahinaan|softer|quieter|lower|turn down|reduce)\b/.test(s),mute=/\b(mute|i-?mute|patayin|walang tunog)\b/.test(s),pct=s.match(/(\d+) ?(?:%|percent)/);
  const snd=/\b(music|musika|tugtog|background|bgm)\b/.test(s)?["music",music]:/\b(sound effects?|sfx|effects?)\b/.test(s)?["sound effect",sounds]:/\b(voice|boses|audio|tunog|volume|sound)\b/.test(s)?["voice",talk]:null;
  if(loud||quiet||mute||(snd&&(del||pct))){const [n,get]=snd||(ctx.topic==="music"?["music",music]:["voice",talk]);ctx.topic=n;
    if(del&&n==="voice")return null;
    return{who:"sound",say:del?"removing "+n:mute?"mute":loud?"louder":quiet?"softer":"volume",go:()=>{const l=need(get(),n);if(del){const ids=new Set(l.map(i=>i.id));P.items=P.items.filter(i=>!ids.has(i.id));return}
      for(const i of l){if(mute)i.muted=true;else{i.muted=false;i.volume=clamp(pct?+pct[1]/100:loud?Math.max(.05,i.volume)*1.5:i.volume*.6,0,2)}}}}}
  if(add&&snd&&snd[0]==="music"){ctx.topic="music";return{who:"sound",say:"adding music",go:()=>addMusic(s)}}
  /* picture */
  const pairName=longest(s,[...Object.keys(PAIR_ALIAS),...Object.values(PAIR).map(p=>p.label.toLowerCase().replace(/ \(.*/,""))]);
  const key=pairName&&(PAIR_ALIAS[pairName]||Object.keys(PAIR).find(k=>PAIR[k].label.toLowerCase().startsWith(pairName)));
  const strong=key&&!/^(zoomin|zoomout|shake|fade|spin|bounce|blur)/.test(key);
  if(/\btransitions?\b/.test(s)||(strong&&!sfxWord(s))||(key&&add&&which(s))){ctx.topic="clip";
    if(del)return{who:"clip",say:"removing transitions",go:()=>{const l=which(s)||clips();for(const i of l){i.transIn=i.transOut="none";P.items=P.items.filter(x=>x.forTrans!==i.id)}}};
    const mix=/\b(random|iba-?ibang?|different|mix|halo-?halo)\b/.test(s),set=["whip","zoomin","glitch","slideleft","lightleak","spin"].filter(k=>PAIR[k]);
    return{who:"clip",say:mix?"mixed transitions":PAIR[key||"whip"].label,go:async()=>{const c=mainClips();if(c.length<2)throw new Error("A transition needs two clips");
      let l=which(s);if(!l){const cut=c.slice(1).sort((a,b)=>Math.abs(a.start-T)-Math.abs(b.start-T))[0];l=[cut]}l=l.filter(i=>i!==c[0]&&pairA(i)&&live(i));if(!l.length)l=[c[1]];
      l.forEach((i,k)=>{i.transIn="x:"+(mix?set[k%set.length]:key||"whip");i.transDur=Math.min(.5,i.dur*.6)});renderAll();for(const i of l)await transSound(i)}}}
  const fl=longest(s,[...Object.keys(FILTER_ALIAS),...Object.keys(PRESETS).filter(k=>k!=="none"&&k!=="fade"&&k!=="pop"),...Object.values(PRESETS).map(p=>p.n.toLowerCase()).filter(n=>n!=="pop")]);
  if(/\bfilters?\b/.test(s)||fl){ctx.topic="clip";const k=del?"none":fl&&(FILTER_ALIAS[fl]||(PRESETS[fl]?fl:Object.keys(PRESETS).find(x=>PRESETS[x].n.toLowerCase()===fl)));if(!k)throw new Error("Which filter? Try vintage, cinematic, warm, cool or black and white");
    return{who:"clip",say:PRESETS[k].n+" filter",go:()=>{for(const i of which(s)||clips())i.preset=k}}}
  const fast=/\b(pabilisin|bilisan|mabilis|faster|speed up|fast|bilis)\b/.test(s),slow=/\b(pabagalin|bagalan|mabagal|slower|slow|slow ?mo|slow down)\b/.test(s);
  if(fast||slow){ctx.topic="clip";const m=s.match(/(\d+(?:\.\d+)?|[a-z]+) ?(?:x|times|beses)\b/),v=m?+m[1]||NUM[m[1]]||0:0;
    return{who:"clip",say:fast?"faster":"slower",go:()=>{const l=(which(s)||here()).filter(i=>i.kind==="video");for(const i of need(l,"video clip"))applyChanges(i,{speed:v?(slow&&v>1?1/v:v):fast?i.speed*1.5:i.speed/1.5})}}}
  if(/\b(split|i-?split|hatiin|cut here|gupitin|putulin)\b/.test(s))return{who:"cut",say:"split",go:()=>{const at=seconds(s)??T,i=clips().find(c=>at>=c.start+.1&&at<=c.start+c.dur-.1);if(!i)throw new Error("Move the playhead over a clip first");splitItem(i,at)}};
  if(/\b(duplicate|i-?duplicate|copy|kopyahin|doblehin)\b/.test(s))return{who:"clip",say:"duplicate",go:()=>{const i=(which(s)||here())[0],b=JSON.parse(JSON.stringify(i));b.id=uid();b.start=i.start+i.dur-.001;relink(b);P.items.splice(P.items.indexOf(i)+1,0,b)}};
  if(add&&/\b(sound|effect|sfx|tunog)\b/.test(s)||sfxWord(s)&&!del)return{who:"sound",say:"adding sound",go:()=>addSfx(s)};
  if(del){return{who:"cut",say:"removing",go:()=>{const cur=sel&&getItem(sel),w=which(s);if(w&&w.length>1&&w.length===clips().length)throw new Error("That would remove every clip. Say which one, like “the second clip”");
    const l=w||(cur&&live(cur)?[cur]:here()),ids=new Set(l.map(i=>i.id));P.items=P.items.filter(i=>!ids.has(i.id)&&!ids.has(i.forTrans))}}}
  const cam=/\bzoom(?:ed)? in\b|\bi-?zoom\b|\blapitan\b/.test(s)?"in":/\bzoom out\b/.test(s)?"out":null;
  if(cam)return{who:"angle",say:cam==="in"?"push in":"pull out",go:()=>{for(const i of which(s)||here())i.cam={...i.cam,k:cam}}};
  if(/\b(stop|pause|i-?pause|ihinto|itigil)\b/.test(s))return{free:true,go:pause};
  if(/\b(play|i-?play|panoorin|simulan)\b/.test(s))return{free:true,go:()=>{if(/\b(simula|start|umpisa|beginning)\b/.test(s))seek(0);play()}};
  if(/\b(go to|punta|pumunta|seek)\b/.test(s)){const at=/\b(simula|start|umpisa|beginning)\b/.test(s)?0:/\b(end|dulo)\b/.test(s)?total():seconds(s)??number(s);if(at!=null)return{free:true,go:()=>{pause();seek(at)}}}
  return null}

function addTitle(raw,s){const m=raw.match(/\b(?:title|pamagat|hook|text|headline)\b\s*(?:(?:na|that says|that say|saying|says|nang|ng|of)\b)?[\s:,]*["“]?(.*)/i);
  let t=(m?m[1]:"").replace(/["”]/g,"").replace(/\b(?:sa simula|sa umpisa|at the (?:start|beginning)|in the beginning|at the end|sa dulo|sa huli|dito|here)\b/gi,"").replace(/^[\s,.:]+|[\s,.]+$/g,"");
  if(!t)throw new Error("Say the words too, like “add title Merry Christmas”");t=t[0].toUpperCase()+t.slice(1);
  return{who:"title",say:"new title",go:()=>{const at=/\b(sa simula|umpisa|start|beginning)\b/.test(s)?0:/\b(sa dulo|at the end|sa huli)\b/.test(s)?Math.max(0,total()-3):T>total()-.5?0:T;P.items.push(newTextItem(at,"title",{text:t,lane:"t2",dur:Math.min(3,Math.max(1,total()-at)),y:.25,size:84}))}}}
/* a word that names a sound effect, like whoosh or ding */
const SOUND_WORDS=/\b(whoosh|swoosh|woosh|wush|ding|bell|boom|pop|click|shutter|cash|ka-?ching|riser|impact|swish|sparkle|shimmer|applause|laugh|drum ?roll|beep|typing)\b/;
const sfxWord=s=>(s.match(SOUND_WORDS)||[])[1];
async function library(){if(!sndLib.sfx||!sndLib.music)await soundLib();return sndLib}
async function addSfx(s){const L=await library(),q=(sfxWord(s)||"").replace(/^(woosh|wush|swoosh)$/,"whoosh").replace(/ka-?ching/,"cash"),w=q?[q]:s.split(" ").filter(x=>x.length>3&&!/sound|effect|tunog|lagyan|dito|maglagay/.test(x));
  const score=x=>w.reduce((n,k)=>n+(x.name.includes(k)?3:0)+(x.tag===k?2:0)+((x.words||"").includes(k)?1:0),0),best=L.sfx.map(x=>[score(x),x]).filter(x=>x[0]).sort((a,b)=>b[0]-a[0])[0];
  if(!best)throw new Error("No sound effect matches that");await placeSound(best[1],T)}
async function addMusic(s){const L=await library(),stop=/music|musika|lagyan|background|tugtog|maglagay|dito/,w=s.split(" ").filter(x=>x.length>3&&!stop.test(x)),score=x=>w.reduce((n,k)=>n+((x.name+" "+x.tag+" "+(x.words||"")).toLowerCase().includes(k)?1:0),0);
  const l=L.music.filter(x=>!x.dur||x.dur>20).map(x=>[score(x),x]).sort((a,b)=>b[0]-a[0]);P.items=P.items.filter(i=>!music().includes(i));if(l.length)return placeSound(l[0][1],0);
  const k=Object.keys(BEATS).find(b=>s.includes(b))||"lofi",m=await addMediaFromBlob(await genBeat(k,clamp(total(),8,120)),BEATS[k].n+".wav"),it=newMediaItem(m,"a2",0);it.dur=Math.min(it.dur,total());it.volume=.14;P.items.push(it)}
async function openByName(q){const d=await(await fetch("/api/edits")).json(),w=q.replace(/\b(edit|video|yung|na)\b/g,"").trim(),e=(d.edits||[]).find(x=>x.id.toLowerCase()===w.replace(/\s/g,""))||(d.edits||[]).find(x=>(x.id+" "+x.name+" "+x.brand).toLowerCase().includes(w));if(!w||!e)throw new Error("No finished edit matches “"+q+"”");await openEditByKey(e.key)}

/* "make captions yellow, then bigger, then download" -> three steps */
const START="(?:i-?|mag-?)?(?:download|export|save|add|undo|delete|remove|lagyan|lakihan|liitan|laksan|lakasan|hinaan|tanggalin|alisin|burahin|gawin|gawing|pabilisin|pabagalin|hatiin|split|make|change|put|palitan|play)\\b";
const pieces=t=>t.split(new RegExp(`\\s*(?:\\b(?:and then|at saka|tapos|then|saka|pagkatapos)\\b|[.;!?]+(?:\\s+|$)|,\\s*(?=${START})|\\b(?:and|at)\\s+(?=${START}))[\\s,]*`,"i")).map(x=>x.trim()).filter(x=>x.replace(/\W/g,"").length>1&&!/^(na|mo|okay|ok|sige|bro|please|yan|yun)$/i.test(x));

/* ---------- free-form requests: a small AI on this computer picks from a fixed list of edits ---------- */
function brief4ai(){const r=n=>+n.toFixed(1),line=i=>`${r(i.start)}s ${i.text.replace(/\s+/g," ")}`;
  return{length:r(total()),aspect:P.aspect,playhead:r(T),clips:mainClips().slice(0,80).map((c,i)=>`${i+1}: ${r(c.start)}-${r(c.start+c.dur)}s${c.preset!=="none"?" filter "+c.preset:""}`),
    captions:captions().sort((a,b)=>a.start-b.start).slice(0,140).map(line),titles:titles().slice(0,12).map(line),music:music().length>0,sounds:sounds().length}}
function action(a){const v=String(a.value||"").toLowerCase().trim(),n=x=>Number.isFinite(+x)?+x:null,c=()=>{const all=clips(),k=(a.clips||[]).map(Number);if(!k.length)return all;const l=mainClips().filter((_,i)=>k.includes(i+1)).filter(live);if(!l.length)throw new Error("Clip "+k.join(", ")+" is not there");return l};
  const drop=l=>{const ids=new Set(l.map(i=>i.id));P.items=P.items.filter(i=>!ids.has(i.id)&&!ids.has(i.forTrans))};
  const kinds={captions,titles,music,sounds,voice:talk};
  switch(a.do){
  case"caption_style":case"title_style":{const cap=a.do==="caption_style",col=COLORS[v]||(/^#[0-9a-f]{6}$/.test(v)?v:null);if(!col&&!a.size&&!a.position)throw new Error("I do not know the colour “"+v+"”");
    return{who:cap?"caption":"title",say:[col&&v,a.size,a.position].filter(Boolean).join(", "),go:()=>{for(const i of need((cap?captions:titles)(),cap?"captions":"title")){if(col)i.color=col;if(a.size)i.size=clamp(i.size*(a.size==="bigger"?1.2:1/1.2),12,240);if(a.position)i.y=clamp(i.y+(a.position==="higher"?-.1:.1),.06,.94)}}}}
  case"add_title":{const t=String(a.text||"").trim();if(!t)throw new Error("The title has no words");const at=clamp(n(a.at)??0,0,Math.max(0,total()-.5));return{who:"title",say:"new title",go:()=>{P.items.push(newTextItem(at,"title",{text:t.slice(0,120),lane:"t2",dur:Math.min(clamp(n(a.amount)||3,.8,10),total()-at),y:.25,size:t.length>28?64:84}))}}}
  case"edit_text":{const f=String(a.find||"").trim(),t=String(a.text||"").trim();if(!f)throw new Error("I need the words to fix");return{who:"caption",say:"fixing text",go:()=>{const re=new RegExp(f.replace(/[.*+?^${}()|[\]\\]/g,"\\$&"),"gi"),l=P.items.filter(i=>i.kind==="text"&&live(i)&&i.text.search(re)>=0);for(const i of need(l,"text with “"+f+"”"))i.text=i.text.replace(re,()=>t)}}}
  case"filter":{const k=PRESETS[v]?v:FILTER_ALIAS[v];if(!k)throw new Error("There is no “"+v+"” filter");return{who:"clip",say:PRESETS[k].n+" filter",go:()=>{for(const i of c())i.preset=k}}}
  case"transition":{const k=PAIR_ALIAS[v]||v;if(k!=="none"&&!PAIR[k])throw new Error("There is no “"+v+"” transition");return{who:"clip",say:k==="none"?"no transitions":PAIR[k].label,go:async()=>{const l=c().filter(i=>i!==mainClips()[0]&&(k==="none"||pairA(i)));
      if(k==="none"){for(const i of l){i.transIn=i.transOut="none";P.items=P.items.filter(x=>x.forTrans!==i.id)}return}need(l,"cut between two clips");for(const i of l){i.transIn="x:"+k;i.transDur=Math.min(.5,i.dur*.6)}renderAll();for(const i of l)await transSound(i)}}}
  case"zoom":return{who:"angle",say:v==="out"?"pull out":"push in",go:()=>{for(const i of c())i.cam={...i.cam,k:v==="out"?"out":"in"}}};
  case"speed":{const x=clamp(n(a.amount)||1,.25,4);return{who:"clip",say:x+"x",go:()=>{for(const i of need(c().filter(i=>i.kind==="video"),"video clip"))applyChanges(i,{speed:x})}}}
  case"remove_clips":return{who:"cut",say:"removing",go:()=>{const l=c();if(!(a.clips||[]).length||l.length>=mainClips().length)throw new Error("That would remove every clip, so I left them");drop(l)}};
  case"cut_time":{const x=n(a.at),y=n(a.to);if(x==null||!(y>x+.05))throw new Error("I need where the cut starts and ends");return{who:"cut",say:"cut "+(y-x).toFixed(1)+"s",go:()=>{if(y-x>total()*.9)throw new Error("That would remove almost everything, so I left it");
      for(const t of[x,y]){const i=clips().find(q=>t>q.start+.05&&t<q.start+q.dur-.05);if(i)splitItem(i,t)}drop(need(clips().filter(i=>i.start>=x-.06&&i.start+i.dur<=y+.06),"clip in that part"))}}}
  case"remove":{if(v==="transitions")return action({do:"transition",value:"none"});if(!kinds[v]||v==="voice")throw new Error("I can not remove “"+v+"”");return{who:v==="captions"?"caption":v==="titles"?"title":"sound",say:"removing "+v,go:()=>drop(need(kinds[v](),v))}}
  case"volume":{if(!kinds[v])throw new Error("Volume of what?");const x=n(a.amount)??1;return{who:"sound",say:v+" "+(x>1?"louder":"softer"),go:()=>{for(const i of need(kinds[v](),v)){i.muted=x===0;if(x)i.volume=clamp((i.volume||.1)*x,0,2)}}}}
  case"add_music":return{who:"sound",say:"adding music",go:()=>addMusic(" "+v+" ")};
  case"add_sound":return{who:"sound",say:"adding "+v,go:async()=>{const keep=T;if(n(a.at)!=null)seek(+a.at);try{await addSfx(norm(v))}finally{seek(keep)}}};
  case"aspect":if(!ASPECTS[v])throw new Error("There is no “"+v+"” size");return{who:"ai",say:v,go:()=>{P.aspect=v;applyAspect()}};
  case"export":return{download:1080}}
  throw new Error("I can not do “"+a.do+"”")}
async function think(text){const r=await fetch("/api/brain",{method:"POST",headers:{...H,"Content-Type":"application/json"},body:JSON.stringify({text,project:brief4ai()})}),d=await r.json();
  if(!r.ok)throw new Error(d.error);return{reply:d.reply,steps:d.actions.map(a=>{try{return{p:a.do.replace(/_/g," "),...action(a)}}catch(e){return{p:a.do,error:e.message}}})}}
const H={"X-AdStudio":"1"};

let busy=false;
async function run(text,onStep=()=>{}){if(busy||exporting||document.querySelector(".live"))throw new Error("AdStudio is busy");busy=true;
  try{let reply="";const ctx={},parts=pieces(text);let steps=parts.map(p=>{try{return{p,...(understand(p,ctx)||{unknown:true,error:"I did not get “"+p+"”"})}}catch(e){return{p,error:e.message}}});
    if(!steps.length)throw new Error("I did not hear a command");
    if(steps.some(s=>s.unknown)){const said=[{ok:true,text:"Thinking about it"}];onStep(said);
      try{const t=await think(text);reply=t.reply;steps=t.steps;
        /* "huwag muna" always wins, and only the person's own words may start the export */
        if(!parts.some(p=>{const u=understand(p,{});return u&&u.download}))steps=steps.filter(s=>!s.download);
        if(!steps.length)return[{ok:false,text:reply||"I could not find an edit for that"}]}
      catch(e){if(e.message!=="no model")throw e;for(const s of steps)if(s.unknown)s.error+=". Free-form requests need the AI chat: run “python adstudio.py brain” once"}}
    pause();const before=snapP(),out=[];let pushed=false,bad=0;
    for(const st of steps){if(st.error||!st.go){if(st.error){bad++;out.push({ok:false,text:st.error});onStep(out)}continue}
      const was=crew.snap();
      try{if(!st.free&&!pushed){pushHistory();pushed=true}await st.go();if(!st.free){if(magnet)packMain();cleanupEls();if(sel&&!getItem(sel))sel=null;renderAll()}if(st.who)await crew.point(was,st.say,st.who);out.push({ok:true,text:st.skip?"OK, left as it is: "+st.p:st.p})}
      catch(e){bad++;out.push({ok:false,text:e.message})}
      onStep(out)}
    if(pushed&&snapP()===before){undoSt.pop();updateUndoBtns()}
    const d=steps.find(s=>s.download);
    if(d){if(bad)out.push({ok:false,text:"Not downloaded yet, because a step above did not work"});
      else{const b=$("#exportBtn").getBoundingClientRect();crew.to("ai",b.left+b.width/2,b.top+b.height/2,"download");await new Promise(r=>setTimeout(r,700));openExport();if($("#exportModal").hidden)out.push({ok:false,text:"There is nothing to export yet"});else{exportRes=d.download;startExport();out.push({ok:true,text:"Exporting. The video downloads by itself when it is done."})}}onStep(out)}
    if(reply&&out.every(x=>x.ok))out.push({ok:true,text:reply});
    return out}
  finally{busy=false}}

/* ---------- microphone ---------- */
let mic=null;
const HINTS=["Lagyan ng whip transition lahat ng clips","Gawing yellow yung captions tapos lakihan mo","Tanggalin yung second clip","Hinaan yung music tapos i-download mo na"];
function panel(){let p=$("#vox");if(!p){p=document.createElement("div");p.id="vox";p.className="vox";p.setAttribute("role","status");document.body.appendChild(p);p.addEventListener("click",e=>{if(e.target.closest("[data-x]")){stop(true);p.remove()}else if(e.target.closest("[data-again]"))listen()})}return p}
function show(title,body="",level=false){const p=panel();p.innerHTML=`<div class="voxh">${level?'<span class="lvl" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>':""}<b>${esc(title)}</b>${level?"":'<button data-again="1" class="btn sm">Speak again</button>'}<button data-x="1" class="ib" aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div>${body}`}
const lines=o=>o.map(x=>`<div class="voxl ${x.ok?"ok":"no"}">${esc(x.text)}</div>`).join("");
function stop(drop){const m=mic;if(!m)return;mic=null;clearInterval(m.tick);m.drop=drop;if(m.rec.state!=="inactive")m.rec.stop();m.stream.getTracks().forEach(t=>t.stop());m.ac.close();$("#voiceBtn").classList.remove("on")}
async function listen(){if(mic)return stop(false);if(busy||exporting)return toast("AdStudio is busy");pause();
  let stream;try{stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}})}catch(e){return show("The microphone is blocked",'<p class="note">Allow the microphone for this page in the browser’s address bar, then try again.</p>')}
  fetch("/api/listen/warm",{method:"POST",headers:H,body:"{}"}).catch(()=>{});
  const ac=new AudioContext(),an=ac.createAnalyser();an.fftSize=1024;ac.createMediaStreamSource(stream).connect(an);const rec=new MediaRecorder(stream),parts=[],m=mic={stream,ac,rec};
  $("#voiceBtn").classList.add("on");show("Listening",`<p class="note">Say what you want, for example: “${esc(HINTS[Math.floor(Math.random()*HINTS.length)])}”</p>`,true);
  rec.ondataavailable=e=>e.data.size&&parts.push(e.data);rec.onstop=()=>{if(!m.drop)hear(new Blob(parts,{type:rec.mimeType}),m.spoke)};rec.start();
  const buf=new Float32Array(an.fftSize),t0=performance.now();let floor=.01,quiet=t0;
  m.tick=setInterval(()=>{an.getFloatTimeDomainData(buf);let e=0;for(const v of buf)e+=v*v;e=Math.sqrt(e/buf.length);const now=performance.now(),talking=e>Math.max(.012,floor*3);
    if(talking){m.spoke=true;quiet=now}else floor=floor*.95+e*.05;
    $$("#vox .lvl i").forEach((b,k)=>b.style.height=4+Math.min(18,e*160*(1-Math.abs(k-2)*.22))+"px");
    if(m.spoke&&now-quiet>1300||!m.spoke&&now-t0>7000||now-t0>20000)stop(false)},60)}
async function hear(blob,spoke){if(!spoke)return show("I did not hear anything",'<p class="note">Check that the right microphone is on, then try again.</p>');
  show("Understanding",'<p class="note">The first command takes longer while the speech model loads.</p>',true);
  try{const r=await fetch("/api/listen",{method:"POST",headers:H,body:blob}),d=await r.json();if(!r.ok)throw new Error(d.error);if(!d.text)return show("I did not catch that",'<p class="note">Try again a little closer to the microphone.</p>');
    const said=`<p class="said">“${esc(d.text)}”</p>`;show("Editing",said,true);
    const out=await run(d.text,o=>show("Editing",said+lines(o),true));show(out.every(x=>x.ok)?"Done":"Check this",said+lines(out)+(out.some(x=>x.ok)?'<p class="note">Ctrl+Z undoes it.</p>':""));
    if(out.every(x=>x.ok))setTimeout(()=>{const p=$("#vox");if(p&&!mic&&!busy)p.remove()},6000)}
  catch(e){show("That did not work",`<p class="note">${esc(e.message)}</p>`)}}

/* the box under "Ask for changes" uses the same commands */
function setup(){const b=document.createElement("button");b.className="btn sm voicebtn";b.id="voiceBtn";b.title="Speak an edit (V)";b.innerHTML='<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0013 0M12 18v3"/></svg>Voice';b.onclick=()=>{b.blur();listen()};$("#newBtn").before(b);
  document.addEventListener("keydown",e=>{if(e.key.toLowerCase()!=="v"||e.ctrlKey||e.metaKey||e.altKey||e.repeat||/^(input|textarea|select)$/i.test(e.target.tagName)||!$("#exportModal").hidden)return;e.preventDefault();listen()});
  aiSend=async t=>{t=(t||$("#aiIn").value).trim();if(!t)return;$("#aiIn").value="";addMsg("u",t);const m=addMsg("a","Editing","AdStudio AI").querySelector("span:last-child");try{m.textContent=(await run(t)).map(x=>(x.ok?"✓ ":"✕ ")+x.text).join("\n")}catch(e){m.textContent=e.message}};
  $("#aiChips").innerHTML=[...HINTS.slice(0,3),"Lagyan ng vintage filter lahat ng clips","Pabilisin yung second clip","Gawing 16:9"].map(c=>`<button class="chip">${esc(c)}</button>`).join("")}
return{run,listen,setup,pieces,understand}})();
