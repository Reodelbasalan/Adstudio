# AdStudio

A video editor for ads and short-form video, laid out like the desktop editors you already know. It runs in the browser on your own computer: your videos are never uploaded.

## Start it

You need Python 3.10+, FFmpeg, and Chrome or Edge.

```
pip install faster-whisper numpy rapidocr-onnxruntime opencv-python
python adstudio.py icon      puts an AdStudio icon on your desktop (Windows)
```

Double-click the icon and the editor opens at http://localhost:4310. Without the icon, run `python adstudio.py`. The first AI edit downloads the speech model once.

You can also open `index.html` directly. The editor works, but AI edit, My edits, My music and the frame-exact export need `adstudio.py`.

## AI edit

Drop a raw talking video. The AI listens to it, cuts pauses, retakes and "ahm", adds new angles, word-timed captions, sound effects and a hook title. You watch it work, with a named cursor for each job, then everything lands on the timeline as normal clips. Every cut has a **Restore** button.

## Voice commands

Press **Voice** (or the V key) and say the edit in Taglish or English. AI cursors do it on the timeline while you watch. You can also type the same commands in the **AI edit** tab.

- "Lagyan ng whip transition lahat ng clips"
- "Gawing yellow yung captions tapos lakihan mo"
- "Tanggalin yung second clip"
- "Add title Merry Christmas at the start"
- "Hinaan yung music tapos i-download mo na"

"G na yan" or "download" exports the video and saves it by itself. If one step was not understood, it does not export, so you can fix it first. Ctrl+Z undoes a voice edit. Your voice is turned into text on your own computer and the recording is deleted right after.

It knows transitions, filters, captions, titles, music, sound effects, volume, speed, split, delete, duplicate, zoom, aspect ratio, undo, play and "open <edit name>".

### Free AI chat

For requests in your own words, like "gawin mong mas energetic yung simula", set up the AI chat once:

```
python adstudio.py brain
```

It needs [Ollama](https://ollama.com/download) and downloads one model (about 3.3 GB). It runs on your computer, costs nothing and sends nothing online. It also runs **Write ideas** and **Review my video**. The AI can only choose from a fixed list of edits: it never deletes every clip, and it exports only when you say so. For bigger work, use Claude Code (below).

## Copy a style

In the **AI edit** tab, choose a sample video you like. AdStudio reads its cut speed, caption look, title and colours, then puts that style on your open edit. The sample's clips, words and music are never used. Your last 12 styles stay as buttons.

## Ads: many versions, one look, no mistakes

The **Ads** tab has three tools:

- **Hook versions.** Write 3 to 8 hooks, choose the sizes (9:16, 4:5, 1:1, 16:9), and export them all at once as separately named videos. Each hook can also start with a different clip. Use `|` to split a hook into a big line and a small one. Your open edit stays as it is.
- **Brand kit.** Save a logo, two colours, a font and an end card for each brand. One click puts them on the open edit. Brands are kept in `brands.json` on your computer.
- **Ad check.** Finds text hidden under the Reels and TikTok buttons, overlaps, black or empty frames, a weak opening, loud music, silence, a missing call to action, and words Meta may reject. Click a problem to jump to it. Some have a **Fix** button. It is a helper, not a promise that Meta will approve the ad.

## Right-click

Right-click a clip for cut, copy, paste, duplicate, split, delete left or right side, copy and paste look, freeze frame, reverse, mirror, extract audio, replace file, mute, speed, fit or fill, layer order and hide. Captions also have **Use this look on all captions**. The empty timeline, the preview and the media panel have their own menus.

Shortcuts: Ctrl+C, X, V · Ctrl+Alt+C and V for the look · S split · Q and W delete the left or right side · H hide.

## Fonts

77 free Google fonts in groups, each shown in its own style. **Add font file** keeps your own .ttf, .otf or .woff in `fonts/` on your computer. **Fonts on this computer** adds the installed ones. The free fonts need the internet the first time they are used.

## My edits

Finished automated edits made with [editor-skills](https://github.com/Reodelbasalan/editor-skills) open as real timelines: clips, captions, titles, voice-over, music and sound effects, each one movable. AdStudio looks for the editing folder on your Desktop or in Documents (the one with `projects` and `reels` inside), or you can paste its path in the **My edits** tab. The original files are only read, never changed.

An edit opens with its **full design**: the picture is the finished render, and the real parts are underneath. AdStudio finds the render by its file name, or by its voice-over in `FINAL OUTPUTS`. Move or trim a shot and it keeps its design. Change something inside a shot and only that shot switches to its editable parts, where designed cards and motion graphics are simple text and pictures. New text and stickers go on top of the design. The **Full design** button under the player switches between the two.

To change words inside a designed card and keep its look, revise here, then let Claude Code read `python adstudio.py changes` and render again with the original engine.

## Work with Claude Code

Keep the editor open, then in a terminal in this folder:

```
python adstudio.py edits collagen       list finished edits (the word is optional)
python adstudio.py open <ID>            open one on the timeline
python adstudio.py open my-edit.json    open an edit from another engine
python adstudio.py changes              what you revised since opening it
python adstudio.py style sample.mp4     copy the style of a sample video onto the open edit
python adstudio.py export               export the open timeline and save it
python adstudio.py tool get_project     read the open timeline
python adstudio.py tool check_ad        list the problems in the open ad
python adstudio.py tool apply_brand '{"name": "My brand"}'
python adstudio.py tool export_versions '{"hooks": ["Hook one", "Hook two"], "sizes": ["9:16", "1:1"]}'
```

A cursor named Claude shows which clip is being changed.

### Open an edit from another engine

```json
{"name": "My ad", "aspect": "9:16",
 "media": {"a": "clips/a.mp4", "vo": "voice.wav"},
 "items": [
  {"lane": "main", "media": "a", "start": 0, "dur": 3, "trimIn": 1.5, "fit": "cover"},
  {"lane": "a1", "media": "vo", "start": 0, "dur": 9, "voice": true},
  {"lane": "t2", "text": "Big hook", "start": 0, "dur": 2, "size": 90, "y": 0.2}]}
```

Lanes: `main`, `ov` (overlay), `t1` and `t2` (text), `a1` and `a2` (audio), `fx` (sound effects). Times are in seconds, `x` and `y` go from 0 to 1.

## Features

- **Multi-track timeline:** Main, Overlay (picture-in-picture), two Text tracks, two Audio tracks and a sound effects track. Drag, trim, split, duplicate, snapping, and a magnetic main track.
- **Text:** 8 styles (Title, Caption, Meme, Neon, Label, Script, Comic and more), in/out animations, and karaoke-style word highlighting.
- **Captions from script:** paste a script and it is split and timed across a range.
- **Filters and adjustments:** 12 presets plus brightness, contrast, saturation, hue, blur and vignette.
- **Transitions:** 28 between two clips (whip, glitch, light leak, cross zoom and more), from [Ad-Best-video-transitions](https://github.com/Reodelbasalan/Ad-Best-video-transitions), each with a matching sound.
- **Sound library:** 408 free CC0 effects from [adbertiser-sfx](https://github.com/Reodelbasalan/adbertiser-sfx), plus the music in your own editing folder.
- **Track controls:** lock, hide and mute for each track.
- **Speed and sound:** 0.25× to 4× speed, volume up to 200%, fades, and extract audio.
- **Beat maker:** royalty-free music loops generated in the browser.
- **Aspect ratios:** 9:16, 16:9, 1:1, 4:5 and 3:4, with a blurred or solid background.
- **Export:** MP4 (H.264) at 720p or 1080p.
- **Auto-save:** the project is saved in the browser (localStorage and IndexedDB).
- **AI writer:** hooks, captions, hashtags and a review of your video, with the free AI chat.

## Keyboard shortcuts

| Key | Action |
|---|---|
| Space | Play / pause |
| V | Speak an edit |
| S | Split at playhead |
| Delete | Delete selected |
| Ctrl+D | Duplicate |
| Ctrl+Z / Ctrl+Shift+Z | Undo / redo |
| ← → | Step one frame (Shift: 1 second) |
| Ctrl + mouse wheel | Zoom timeline |

## Notes

- With `adstudio.py`, export draws every frame one by one at 30 fps and masters the sound to −14 LUFS. Without it, export records in real time, so keep the tab in front.
- Chrome or Edge gives the best results. Filters may not show in Safari.
- `engine/` holds MIT-licensed scripts from the ai-video-editor plugin. See `engine/LICENSE`.
