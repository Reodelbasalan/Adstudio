"use strict";
/* Font library and picker: free Google fonts, your own font files, and the fonts installed on this computer. A font file is only fetched when it is used or shown. */
const fonts=(()=>{
const G={Bold:"Montserrat,Poppins,Inter,Roboto,Open Sans,Outfit,Sora,Urbanist,Plus Jakarta Sans,Archivo,League Spartan,Lexend,Rubik,Kanit,Work Sans,Figtree,Raleway,Nunito,Manrope,Space Grotesk,Syne,Exo 2",
Headline:"Anton,Bebas Neue,Oswald,Archivo Black,Alfa Slab One,Barlow Condensed,Saira Condensed,Teko,Fjalla One,Staatliches,Passion One,Russo One,Black Ops One,Bowlby One,Righteous,Bungee",
Fun:"Bangers,Luckiest Guy,Lilita One,Titan One,Baloo 2,Fredoka,Chewy,Creepster,Monoton,Press Start 2P,Orbitron,Audiowide",
Handwritten:"Pacifico,Permanent Marker,Lobster,Dancing Script,Caveat,Satisfy,Great Vibes,Sacramento,Kaushan Script,Yellowtail,Shadows Into Light,Amatic SC,Indie Flower,Patrick Hand,Gloria Hallelujah,Rock Salt",
Classic:"Playfair Display,DM Serif Display,Abril Fatface,Cinzel,Cormorant Garamond,Lora,Merriweather,Bitter,JetBrains Mono,Special Elite,VT323"};
for(const k in G)G[k]=G[k].split(",");
let mine=[],local=[],pop=null;const add=n=>{if(!FONTS.includes(n))FONTS.push(n)};Object.values(G).flat().forEach(add);
try{local=JSON.parse(localStorage.getItem("clipko.fonts")||"[]").filter(n=>typeof n==="string")}catch(e){}local.forEach(add);
const css=document.createElement("link");css.rel="stylesheet";css.href="https://fonts.googleapis.com/css2?"+Object.values(G).flat().map(n=>"family="+encodeURIComponent(n).replace(/%20/g,"+")+":wght@400;600;800;900").join("&")+"&display=swap";document.head.append(css);
const cssIn=new Promise(r=>{css.onload=css.onerror=r;setTimeout(r,6000)});
const load=(name,weight=800,text="Aa")=>document.fonts.load(`${weight} 40px "${name}"`,text).catch(()=>{});
/* every font the project uses, with the letters it needs (₱ and ñ are separate files) */
const ready=async()=>{await Promise.all([cssIn,own]);await Promise.all(P.items.filter(i=>i.kind==="text").map(i=>load(i.font,i.weight,i.text+i.text.toUpperCase())));await document.fonts.ready};
const clean=f=>f.replace(/\.\w+$/,"").replace(/[_-]+/g," ").replace(/["\\]/g,"").trim()||"My font";
async function face(name,buf){document.fonts.add(await new FontFace(name,buf).load());if(!mine.includes(name))mine.push(name);add(name)}
const own=fetch("/api/fonts").then(r=>r.ok?r.json():[]).then(l=>Promise.all(l.map(async f=>face(clean(f),await(await fetch("/fonts/"+encodeURIComponent(f))).arrayBuffer()).catch(()=>{})))).catch(()=>{});
/* fonts with one thickness look smeared when forced to bold */
const weights=n=>[...new Set([...document.fonts].filter(f=>f.family.replace(/"/g,"")===n).flatMap(f=>{const [a,b]=f.weight.split(" ").map(Number);return b?[400,600,800,900].filter(w=>w>=a&&w<=b):[f.weight==="normal"?400:+f.weight||400]}))];
function use(it,name){const was=weights(it.font),w=weights(name);it.font=name;if(w.length===1)it.weight=w[0];else if(w.length&&(was.length===1||!w.includes(it.weight)))it.weight=w.includes(800)?800:Math.max(...w);load(name,it.weight,it.text+it.text.toUpperCase())}
function close(){if(pop){pop.remove();pop=null}}
function draw(){const it=getItem(sel),q=pop.querySelector("input").value.trim().toLowerCase(),L=[["My fonts",mine],...Object.entries(G),["On this computer",local]];
  pop.querySelector(".fplist").innerHTML=L.map(([k,l])=>{const m=l.filter(n=>n.toLowerCase().includes(q));return m.length?`<h4>${k}</h4>`+m.map(n=>`<button data-f="${esc(n)}" class="${it&&it.font===n?"on":""}" style="font-family:'${esc(n.replace(/'/g,"\\'"))}',Manrope">${esc(n)}</button>`).join(""):""}).join("")||'<p class="note">No font with that name</p>'}
function open(btn){if(pop)return close();pop=document.createElement("div");pop.className="fontpop";const can="queryLocalFonts" in window;
  pop.innerHTML=`<input type="search" placeholder="Search ${FONTS.length} fonts" aria-label="Search fonts"><div class="fplist"></div><div class="rowbtns"><label class="btn sm">Add font file<input type="file" accept=".ttf,.otf,.woff,.woff2" multiple hidden></label>${can?'<button class="btn sm" data-pc="1">Fonts on this computer</button>':""}</div>`;
  document.body.append(pop);const r=btn.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight;pop.style.left=Math.max(6,r.left-w-12)+"px";pop.style.top=clamp(r.top-60,6,Math.max(6,innerHeight-h-6))+"px";draw();const on=pop.querySelector(".on");on&&on.scrollIntoView({block:"center"});
  pop.querySelector("input[type=search]").oninput=draw;pop.querySelector("input[type=search]").focus();
  pop.onclick=async e=>{const b=e.target.closest("button");if(!b)return;if(b.dataset.f){const it=getItem(sel);if(!it||it.kind!=="text")return close();pushHistory();use(it,b.dataset.f);renderAll();pop.querySelectorAll(".on").forEach(x=>x.classList.remove("on"));b.classList.add("on")}
    else if(b.dataset.pc){try{const l=await queryLocalFonts();local=[...new Set(l.map(f=>f.family))].sort();local.forEach(add);localStorage.setItem("clipko.fonts",JSON.stringify(local));if(pop)draw();toast(local.length?local.length+" fonts from this computer":"No fonts were shared")}catch(x){toast("Allow fonts for this page in the browser's address bar, then try again")}}};
  pop.querySelector("input[type=file]").onchange=async e=>{let n=0;for(const f of e.target.files)try{const buf=await f.arrayBuffer();await face(clean(f.name),buf);n++;const r=await fetch("/api/fonts?name="+encodeURIComponent(f.name),{method:"POST",headers:{"X-AdStudio":"1"},body:buf});if(!r.ok)throw new Error((await r.json()).error)}catch(x){toast(f.name+" could not be saved")}if(pop)draw();if(n)toast(n+(n>1?" fonts":" font")+" added")}}
const field=it=>`<div class="fld wide"><label>Font</label><button type="button" class="fontbtn" data-fontpick="1" aria-haspopup="true" style="font-family:'${esc(it.font)}',Manrope">${esc(it.font)}</button></div>`;
function setup(){$("#props").addEventListener("click",e=>{const b=e.target.closest("[data-fontpick]");if(b)open(b)});
  addEventListener("pointerdown",e=>{if(pop&&!pop.contains(e.target)&&!e.target.closest("[data-fontpick]"))close()},true);addEventListener("keydown",e=>{if(pop&&e.key==="Escape"){e.stopPropagation();close()}},true);addEventListener("resize",close)}
return{setup,ready,field,use,weights,list:()=>({google:Object.values(G).flat().length,mine,local:local.length})}})();
