"use strict";
/* Two-clip transitions from https://github.com/Reodelbasalan/Ad-Best-video-transitions (MIT, (c) 2026 Reodelbasalan).
   Each fn(ctx, A, B, p, W, H) draws one frame: A = outgoing picture, B = incoming picture, p = 0..1.
   snd = matching sound in https://github.com/Reodelbasalan/adbertiser-sfx (CC0) */
const PAIR = (() => {
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const easeInOut = p => p < .5 ? 4*p*p*p : 1 - Math.pow(-2*p + 2, 3) / 2;
const easeOutExpo = p => p >= 1 ? 1 : 1 - Math.pow(2, -10*p);
const easeInExpo = p => p <= 0 ? 0 : Math.pow(2, 10*p - 10);
const bell = p => Math.sin(p * Math.PI);
function makeCanvas(w, h){ const c = document.createElement("canvas"); c.width = w; c.height = h; return c; }
function rng(seed){ return () => { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; }; }
function drawAt(ctx, img, x, y, sx = 1, sy = sx, rot = 0){
  const W = ctx.canvas.width, H = ctx.canvas.height;
  ctx.save();
  ctx.translate(W/2 + x, H/2 + y); ctx.rotate(rot); ctx.scale(sx, sy);
  ctx.drawImage(img, -W/2, -H/2, W, H);
  ctx.restore();
}
function overlay(ctx, color, a){ ctx.save(); ctx.globalAlpha = clamp(a,0,1); ctx.fillStyle = color; ctx.fillRect(0,0,ctx.canvas.width,ctx.canvas.height); ctx.restore(); }
function slide(dx, dy, ease = easeInOut){
  return (ctx, A, B, p, W, H) => { const e = ease(p); drawAt(ctx, A, -dx*e*W, -dy*e*H); drawAt(ctx, B, dx*(1-e)*W, dy*(1-e)*H); };
}
function wipe(dir){
  return (ctx, A, B, p, W, H) => {
    const e = easeInOut(p);
    ctx.drawImage(A, 0, 0);
    ctx.save(); ctx.beginPath();
    if (dir === "left")  ctx.rect(W*(1-e), 0, W*e, H);
    if (dir === "right") ctx.rect(0, 0, W*e, H);
    if (dir === "up")    ctx.rect(0, H*(1-e), W, H*e);
    if (dir === "down")  ctx.rect(0, 0, W, H*e);
    ctx.clip(); ctx.drawImage(B, 0, 0); ctx.restore();
  };
}
const pix = makeCanvas(1, 1);

const TRANSITIONS = {
  fade:      { label: "Fade (crossfade)", fn: (ctx, A, B, p) => { ctx.drawImage(A,0,0); ctx.globalAlpha = easeInOut(p); ctx.drawImage(B,0,0); ctx.globalAlpha = 1; } },
  flash:     { label: "Flash (white)", fn: (ctx, A, B, p) => { ctx.drawImage(p < .5 ? A : B, 0, 0); overlay(ctx, "#fff", bell(p) * 1.4); } },
  dip:       { label: "Dip to black", fn: (ctx, A, B, p) => { ctx.drawImage(p < .5 ? A : B, 0, 0); overlay(ctx, "#000", bell(p) * 1.15); } },
  whip:      { label: "Whip pan", fn: (ctx, A, B, p, W, H) => {
    const e = easeInOut(p); ctx.save(); ctx.filter = `blur(${Math.round(bell(p) * 28)}px)`;
    drawAt(ctx, A, -e*W, 0); drawAt(ctx, B, (1-e)*W, 0); ctx.restore(); } },
  zoomin:    { label: "Zoom in", fn: (ctx, A, B, p) => {
    ctx.save(); ctx.filter = `blur(${Math.round(bell(p) * 18)}px)`;
    if (p < .5) { const e = easeInExpo(p*2); drawAt(ctx, A, 0, 0, 1 + e*2); }
    else        { const e = 1 - easeOutExpo((p-.5)*2); drawAt(ctx, B, 0, 0, 1 + e*0.6); }
    ctx.restore(); overlay(ctx, "#fff", bell(p) * .25); } },
  zoomout:   { label: "Zoom out", fn: (ctx, A, B, p) => {
    ctx.save(); ctx.filter = `blur(${Math.round(bell(p) * 18)}px)`;
    if (p < .5) { const e = easeInExpo(p*2); drawAt(ctx, A, 0, 0, 1 - e*.5); }
    else        { const e = 1 - easeOutExpo((p-.5)*2); drawAt(ctx, B, 0, 0, 1 + e*1.5); }
    ctx.restore(); } },
  spin:      { label: "Spin", fn: (ctx, A, B, p) => {
    ctx.save(); ctx.filter = `blur(${Math.round(bell(p) * 14)}px)`;
    const e = easeInOut(p);
    if (p < .5) drawAt(ctx, A, 0, 0, 1 + e*1.2, 1 + e*1.2, e * Math.PI);
    else        drawAt(ctx, B, 0, 0, 1 + (1-e)*1.2, 1 + (1-e)*1.2, -(1-e) * Math.PI);
    ctx.restore(); } },
  glitch:    { label: "Glitch", fn: (ctx, A, B, p, W, H) => {
    const src = p < .5 ? A : B, other = p < .5 ? B : A, k = bell(p);
    ctx.drawImage(src, 0, 0);
    const r = rng(Math.floor(p * 40) + 7), n = 4 + Math.floor(k * 14);
    for (let i = 0; i < n; i++) {
      const y = r() * H, h = 4 + r() * H * .08, dx = (r() - .5) * W * .25 * k;
      ctx.drawImage(r() < .3 ? other : src, 0, y, W, h, dx, y, W, h);
    }
    ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.globalAlpha = .55 * k;
    ctx.filter = "hue-rotate(90deg) saturate(3)"; ctx.drawImage(src, 18 * k, 0);
    ctx.filter = "hue-rotate(-90deg) saturate(3)"; ctx.drawImage(src, -18 * k, 0);
    ctx.restore(); } },
  pixelize:  { label: "Pixelize", fn: (ctx, A, B, p, W, H) => {
    const block = 1 + bell(p) * 60, w = Math.max(1, Math.round(W / block)), h = Math.max(1, Math.round(H / block));
    pix.width = w; pix.height = h; const pc = pix.getContext("2d");
    pc.drawImage(p < .5 ? A : B, 0, 0, w, h);
    ctx.save(); ctx.imageSmoothingEnabled = false; ctx.drawImage(pix, 0, 0, W, H); ctx.restore(); } },
  blur:      { label: "Blur dissolve", fn: (ctx, A, B, p) => {
    ctx.save(); ctx.filter = `blur(${Math.round(bell(p) * 30)}px)`; ctx.drawImage(A,0,0);
    ctx.globalAlpha = easeInOut(p); ctx.drawImage(B,0,0); ctx.restore(); } },
  circle:    { label: "Circle open (iris)", fn: (ctx, A, B, p, W, H) => {
    ctx.drawImage(A,0,0); ctx.save(); ctx.beginPath();
    ctx.arc(W/2, H/2, easeInOut(p) * Math.hypot(W, H) / 2, 0, Math.PI*2); ctx.clip(); ctx.drawImage(B,0,0); ctx.restore(); } },
  circleclose: { label: "Circle close", fn: (ctx, A, B, p, W, H) => {
    ctx.drawImage(B,0,0); ctx.save(); ctx.beginPath();
    ctx.arc(W/2, H/2, (1 - easeInOut(p)) * Math.hypot(W, H) / 2, 0, Math.PI*2); ctx.clip(); ctx.drawImage(A,0,0); ctx.restore(); } },
  slideleft:  { label: "Slide left",  fn: slide(1, 0) },
  slideright: { label: "Slide right", fn: slide(-1, 0) },
  slideup:    { label: "Slide up",    fn: slide(0, 1) },
  slidedown:  { label: "Slide down",  fn: slide(0, -1) },
  wipeleft:   { label: "Wipe left",   fn: wipe("left") },
  wiperight:  { label: "Wipe right",  fn: wipe("right") },
  wipeup:     { label: "Wipe up",    fn: wipe("up") },
  wipedown:   { label: "Wipe down",  fn: wipe("down") },
  diagonal:   { label: "Diagonal wipe", fn: (ctx, A, B, p, W, H) => {
    const e = easeInOut(p) * (W + H); ctx.drawImage(A,0,0); ctx.save(); ctx.beginPath();
    ctx.moveTo(0,0); ctx.lineTo(e,0); ctx.lineTo(0,e); ctx.closePath(); ctx.clip(); ctx.drawImage(B,0,0); ctx.restore(); } },
  blinds:     { label: "Blinds", fn: (ctx, A, B, p, W, H) => {
    const n = 10, e = easeInOut(p), sw = W / n; ctx.drawImage(A,0,0); ctx.save(); ctx.beginPath();
    for (let i = 0; i < n; i++) ctx.rect(i*sw, 0, sw*e, H); ctx.clip(); ctx.drawImage(B,0,0); ctx.restore(); } },
  squeeze:    { label: "Squeeze", fn: (ctx, A, B, p) => {
    const e = easeInOut(p); ctx.fillStyle = "#000"; ctx.fillRect(0,0,ctx.canvas.width,ctx.canvas.height);
    if (p < .5) drawAt(ctx, A, 0, 0, Math.max(.001, 1 - e*2), 1); else drawAt(ctx, B, 0, 0, Math.max(.001, (e-.5)*2), 1); } },
  flip:       { label: "Card flip", fn: (ctx, A, B, p) => {
    const e = easeInOut(p), s = Math.abs(Math.cos(e * Math.PI)); ctx.fillStyle = "#000"; ctx.fillRect(0,0,ctx.canvas.width,ctx.canvas.height);
    drawAt(ctx, e < .5 ? A : B, 0, 0, Math.max(.001, s) * (1 - bell(p)*.15), 1 - bell(p)*.15); } },
  bounce:     { label: "Bounce in", fn: (ctx, A, B, p, W, H) => {
    const t = p, b = 1 - Math.abs(Math.cos(t * Math.PI * 2.5)) * Math.pow(1 - t, 2);
    ctx.drawImage(A,0,0); drawAt(ctx, B, 0, -(1 - b) * H); } },
  shake:      { label: "Shake", fn: (ctx, A, B, p, W, H) => {
    const k = bell(p), r = rng(Math.floor(p * 60) + 3);
    const dx = (r() - .5) * W * .08 * k, dy = (r() - .5) * H * .08 * k, rot = (r() - .5) * .08 * k;
    ctx.save(); ctx.filter = `blur(${Math.round(k * 6)}px)`;
    drawAt(ctx, A, dx, dy, 1 + k * .15, 1 + k * .15, rot); ctx.globalAlpha = easeInOut(p); drawAt(ctx, B, dx, dy, 1 + k * .15, 1 + k * .15, rot);
    ctx.restore(); } },
  lightleak:  { label: "Light leak", fn: (ctx, A, B, p, W, H) => {
    ctx.drawImage(A,0,0); ctx.globalAlpha = easeInOut(p); ctx.drawImage(B,0,0); ctx.globalAlpha = 1;
    const k = bell(p), x = W * (-.2 + p * 1.4), g = ctx.createRadialGradient(x, H*.4, 0, x, H*.4, Math.max(W, H) * .9);
    g.addColorStop(0, `rgba(255,220,150,${.95*k})`); g.addColorStop(.35, `rgba(255,120,40,${.7*k})`); g.addColorStop(1, "rgba(255,40,80,0)");
    ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.fillStyle = g; ctx.fillRect(0,0,W,H); ctx.restore(); } },
  crosszoom:  { label: "Cross zoom", fn: (ctx, A, B, p) => {
    const e = easeInOut(p); ctx.save(); ctx.filter = `blur(${Math.round(bell(p) * 22)}px)`;
    drawAt(ctx, A, 0, 0, 1 + e * 1.5); ctx.globalAlpha = e; drawAt(ctx, B, 0, 0, 1 + (1 - e) * .8); ctx.restore(); } },
};
const SND = {fade:"whoosh/whoosh_soft_1",flash:"camera/shutter_2",dip:"whoosh/whoosh_low_1",whip:"whoosh/whoosh_fast_4",zoomin:"transition/zoom_in_1",zoomout:"transition/zoom_out_1",spin:"transition/spin",
  glitch:"glitch/glitch_short_1",pixelize:"glitch/data_chirp_1",blur:"whoosh/whoosh_soft_2",circle:"whoosh/whoosh_air_1",circleclose:"whoosh/whoosh_air_2",blinds:"swish/swish_cloth_1",squeeze:"transition/swoosh_tape",
  flip:"swish/swish_cloth_2",bounce:"cartoon/boing_1",shake:"impact/impact_1",lightleak:"magic/shimmer_1",crosszoom:"transition/whoosh_hit_1",diagonal:"transition/swipe_2"};
for (const k in TRANSITIONS) TRANSITIONS[k].snd = SND[k] || (k.startsWith("wipe") ? "transition/swipe_1" : "transition/slide_in");
return TRANSITIONS;
})();
