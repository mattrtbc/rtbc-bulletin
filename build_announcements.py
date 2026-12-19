"""Build the mobile announcement viewer from an approved, dated Canva export.

Place all PNG/JPG pages in announcements/YYYY-MM-DD/ or upload a ZIP to
announcements/YYYY-MM-DD.zip. Only upload finished, public announcements.
"""
import datetime as dt
import html
import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path("announcements")
SITE = Path("_site")
MAX_BYTES = 150 * 1024 * 1024

def date_of(path):
    try:
        d = dt.date.fromisoformat(path.stem if path.is_file() else path.name)
        return d if d.isoformat() == (path.stem if path.is_file() else path.name) else None
    except ValueError:
        return None

def page_no(name):
    match = re.search(r"(\d+)$", Path(name).stem)
    if not match:
        raise ValueError(f"No page number at end of {name}")
    return int(match.group(1))

def load_pages(path):
    def eligible(name):
        p = Path(name)
        return p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and not any(x.startswith(".") or x == "__MACOSX" for x in p.parts)
    if path.is_dir():
        files = [p for p in path.iterdir() if p.is_file() and eligible(p.name)]
        if sum(p.stat().st_size for p in files) > MAX_BYTES:
            raise ValueError("Export is too large")
        pages = [(page_no(p.name), p.suffix.lower(), p.read_bytes()) for p in files]
    else:
        with zipfile.ZipFile(path) as z:
            files = [p for p in z.infolist() if not p.is_dir() and eligible(p.filename)]
            if sum(p.file_size for p in files) > MAX_BYTES:
                raise ValueError("Export is too large")
            pages = [(page_no(p.filename), Path(p.filename).suffix.lower(), z.read(p)) for p in files]
    pages.sort(key=lambda x: x[0])
    if not pages or [x[0] for x in pages] != list(range(1, len(pages)+1)):
        raise ValueError("Pages must be numbered consecutively from 1 with no duplicates")
    for n, ext, data in pages:
        valid = (ext == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n")) or (ext in (".jpg", ".jpeg") and data.startswith(b"\xff\xd8\xff")) or (ext == ".webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
        if not valid:
            raise ValueError(f"Page {n} is not a valid {ext} image")
    return pages

candidates = sorted([(date_of(p), p) for p in ROOT.iterdir() if (p.is_dir() or p.suffix.lower() == ".zip") and date_of(p)] if ROOT.exists() else [], key=lambda x: (x[0], x[1].is_dir()), reverse=True)
urls = []
label = ""
for date, path in candidates:
    try:
        pages = load_pages(path)
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        print(f"::warning::Ignoring {path}: {exc}")
        continue
    output = SITE / "announcement-images" / date.isoformat()
    output.mkdir(parents=True, exist_ok=True)
    for n, ext, data in pages:
        name = f"{n:03d}{ext}"
        (output / name).write_bytes(data)
        urls.append(f"announcement-images/{date.isoformat()}/{name}")
    label = date.strftime("%B %d, %Y")
    break

slides = "".join(f'<button class="slide" aria-label="Enlarge announcement {i+1}" data-index="{i}"><img src="{html.escape(url)}" alt="Announcement slide {i+1}" loading="{"eager" if i < 2 else "lazy"}" width="1920" height="1080"></button>' for i,url in enumerate(urls))
if not urls:
    slides = '<p class="notice">The announcement slides have not been uploaded yet. The printable bulletin is available below.</p>'
template = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>RTBC Weekly Announcements</title>
<style>
*{box-sizing:border-box}html{color-scheme:light}body{margin:0;background:#fff;color:#172033;font-family:system-ui,sans-serif}main{max-width:960px;margin:auto;padding:4px}.slide{display:block;border:0;padding:0;margin:0 0 6px;background:white;width:100%;cursor:zoom-in}.slide img{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:contain;background:#f4f5f6}.footer,.notice{padding:16px;text-align:center;line-height:1.5}.footer a{color:#174477}.footer small{display:block;color:#606975;margin-top:6px}dialog{border:0;padding:0;margin:0;max-width:none;max-height:none;width:100%;height:100%;height:100dvh;background:white;color:#172033}dialog::backdrop{background:white}.viewer{height:100%;display:flex;flex-direction:column}.bar{display:flex;align-items:center;justify-content:center;gap:6px;flex-wrap:wrap;padding:8px;border-bottom:1px solid #ddd}button.control{font:inherit;min-height:44px;min-width:44px;padding:8px 12px;border:1px solid #ccc;background:white;color:#172033;border-radius:6px}button:disabled{opacity:.4}.pan{overflow:auto;flex:1;min-height:0;overscroll-behavior:contain;touch-action:pan-x pan-y pinch-zoom}.pan img{display:block;max-width:none;height:auto;margin:0 auto}body.enlarged{overflow:hidden}
</style></head><body><main>
SLIDES
<footer class="footer"><a href="latest.pdf">Printable bulletin (PDF)</a><small>DATE</small></footer>
</main><dialog id="dialog" aria-label="Enlarged announcement"><div class="viewer"><div class="bar"><button class="control" id="prev" aria-label="Previous slide">‹</button><span id="counter" aria-live="polite"></span><button class="control" id="next" aria-label="Next slide">›</button><button class="control" id="minus" aria-label="Zoom out">−</button><button class="control" id="fit">Fit</button><button class="control" id="plus" aria-label="Zoom in">+</button><button class="control" id="close">Close</button></div><div class="pan" id="pan"><img id="large" alt=""></div></div></dialog>
<script>
const urls=URLS;const $=id=>document.getElementById(id);let index=0,zoom=1;
function resize(){ $('large').style.width=Math.max(1,$('pan').clientWidth)*zoom+'px'; }
function show(i){index=i;zoom=1;$('large').src=urls[i];$('large').alt='Announcement slide '+(i+1);$('counter').textContent=(i+1)+' / '+urls.length;$('prev').disabled=i===0;$('next').disabled=i===urls.length-1;if(!$('dialog').open){$('dialog').showModal();document.body.classList.add('enlarged')} $('pan').scrollTo(0,0);requestAnimationFrame(resize)}
function adjust(z){zoom=Math.max(1,Math.min(4,z));resize()}
document.querySelectorAll('.slide').forEach(b=>b.addEventListener('click',()=>show(Number(b.dataset.index))));
$('prev').onclick=()=>{if(index>0)show(index-1)};$('next').onclick=()=>{if(index<urls.length-1)show(index+1)};$('minus').onclick=()=>adjust(zoom/1.5);$('plus').onclick=()=>adjust(zoom*1.5);$('fit').onclick=()=>adjust(1);$('close').onclick=()=>$('dialog').close();$('dialog').addEventListener('close',()=>document.body.classList.remove('enlarged'));window.addEventListener('resize',()=>{if($('dialog').open)resize()});
</script></body></html>"""
SITE.mkdir(exist_ok=True)
# Replace placeholders in one pass to avoid replacing inside slide markup.
tokens = {"SLIDES": slides, "DATE": html.escape(label), "URLS": json.dumps(urls)}
(SITE / "announcements.html").write_text(re.sub(r"\b(SLIDES|DATE|URLS)\b", lambda m: tokens[m.group()], template), encoding="utf-8")
print(f"Built announcements.html with {len(urls)} slides ({label or 'no approved export'})")


# A separate, responsive gallery for the public WordPress Events page.
# It uses the same approved export and image paths as the app viewer.
grid_cards = "\n".join(
    f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener" '
    f'aria-label="Open announcement slide {i + 1} in a new tab">'
    f'<img src="{html.escape(url, quote=True)}" alt="Announcement slide {i + 1}" '
    f'width="1920" height="1080" loading="{"eager" if i < 3 else "lazy"}" decoding="async"></a>'
    for i, url in enumerate(urls)
)
if not grid_cards:
    grid_cards = '<p class="empty">Weekly announcements are not available yet. <a href="latest.pdf" target="_blank" rel="noopener">View the printable bulletin.</a></p>'
grid_template = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RTBC Weekly Announcements</title>
<style>
*{box-sizing:border-box}html,body{margin:0;background:#fff;color:#263244;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1240px;margin:auto;padding:12px 6px 20px}
header{text-align:center;margin-bottom:20px}h1{margin:0;font-size:clamp(1.5rem,3vw,2rem);line-height:1.25;font-weight:700}
header p{margin:.4rem 0 0;color:#5e6672}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
.grid>a{display:block;overflow:hidden;border:1px solid #e4e6eb;border-radius:6px;background:#f5f6f8;text-decoration:none}
.grid>a:focus-visible{outline:3px solid #174477;outline-offset:3px}
.grid img{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:contain}
.empty{grid-column:1/-1;text-align:center}
footer{text-align:center;margin-top:20px}a{color:#174477}
@media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}
@media(max-width:540px){.grid{grid-template-columns:1fr;gap:12px}main{padding:8px 2px 16px}}
</style></head><body><main>
<header><h1>Weekly Announcements</h1><p>DATE_LABEL</p></header>
<div class="grid">GRID_CARDS</div>
<footer><a href="latest.pdf" target="_blank" rel="noopener">Printable bulletin (PDF)</a></footer>
</main><script>
const parentOrigins = ["https://ripleytabernacle.com","https://www.ripleytabernacle.com"];
const main = document.querySelector("main");
function sendSize(){
  if(window.parent === window) return;
  const height=Math.ceil(main.getBoundingClientRect().height);
  parentOrigins.forEach(origin => window.parent.postMessage({type:"rtbc-announcements-size",height},origin));
}
window.addEventListener("message",event=>{
  if(event.source===window.parent && parentOrigins.includes(event.origin) && event.data?.type==="rtbc-announcements-size-request") sendSize();
});
window.addEventListener("load",sendSize);
window.addEventListener("resize",sendSize);
if("ResizeObserver" in window) new ResizeObserver(sendSize).observe(main);
sendSize();
</script></body></html>"""
grid_tokens = {"DATE_LABEL": html.escape(label), "GRID_CARDS": grid_cards}
(SITE / "events-announcements.html").write_text(
    re.sub(r"\b(DATE_LABEL|GRID_CARDS)\b", lambda m: grid_tokens[m.group()], grid_template),
    encoding="utf-8"
)
print(f"Built events-announcements.html with {len(urls)} slides")


# A slideshow version for the Events page, independent of the app and grid.
carousel_image = (
    f'<a class="slide-link" id="slide-link" href="{html.escape(urls[0], quote=True)}" '
    'target="_blank" rel="noopener" aria-label="Open announcement slide 1 in a new tab">'
    f'<img id="slide-image" src="{html.escape(urls[0], quote=True)}" alt="Announcement slide 1" '
    'width="1920" height="1080" fetchpriority="high"></a>'
    if urls else '<p class="empty">Weekly announcements are not available yet. Please check the printable bulletin below.</p>'
)
carousel_controls = """
<div class="controls">
  <button id="previous" type="button" aria-label="Previous announcement">‹</button>
  <span id="counter" aria-live="off">1 / TOTAL_SLIDES</span>
  <button id="next" type="button" aria-label="Next announcement">›</button>
  <button id="toggle" type="button" aria-label="Pause automatic rotation">Pause</button>
</div>""" if len(urls) > 1 else ""
carousel_template = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RTBC Weekly Announcements</title>
<style>
*{box-sizing:border-box}html,body{margin:0;background:#fff;color:#263244;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1000px;margin:auto;padding:12px 6px 18px}
header{text-align:center;margin-bottom:18px}h1{margin:0;font-size:clamp(1.5rem,3vw,2rem);line-height:1.25;font-weight:700}
header p{margin:.35rem 0 0;color:#5e6672}
.stage{position:relative;background:#f6f7f9;border-radius:6px;overflow:hidden;touch-action:pan-y}
.slide-link,.slide-link img{display:block;width:100%;height:auto}
.slide-link img{aspect-ratio:16/9;object-fit:contain}
.slide-link:focus-visible{outline:3px solid #174477;outline-offset:-3px}
.controls{display:flex;align-items:center;justify-content:center;gap:10px;padding-top:10px}
.controls button{font:inherit;color:#263244;background:white;border:1px solid #d5dae0;border-radius:6px;min-height:44px;padding:7px 15px;cursor:pointer}
.controls button:first-child,.controls button:nth-child(3){font-size:1.7rem;line-height:1;min-width:44px;padding:5px 12px}
.controls button:hover{background:#eef2f6}
.controls button:focus-visible{outline:3px solid #174477;outline-offset:2px}
#counter{min-width:58px;text-align:center;font-variant-numeric:tabular-nums}
.empty{text-align:center;padding:24px 12px;margin:0}
footer{text-align:center;margin-top:14px}a{color:#174477}
@media(max-width:540px){main{padding:8px 2px 12px}.controls{gap:6px}header{margin-bottom:12px}}
</style></head><body><main>
<header><h1>Weekly Announcements</h1><p>DATE_LABEL</p></header>
<section id="carousel" role="region" aria-roledescription="carousel" aria-label="Weekly announcement slides">
<div class="stage" id="stage">FIRST_SLIDE</div>
CAROUSEL_CONTROLS
</section>
<footer><a href="latest.pdf" target="_blank" rel="noopener">Printable bulletin (PDF)</a></footer>
</main><script>
const slides=CAROUSEL_URLS;
if(slides.length>1){
  const carousel=document.getElementById("carousel"),stage=document.getElementById("stage");
  const img=document.getElementById("slide-image"),link=document.getElementById("slide-link");
  const counter=document.getElementById("counter"),toggle=document.getElementById("toggle");
  const motion=window.matchMedia("(prefers-reduced-motion: reduce)");
  let index=0,playing=!motion.matches,timer=null,hovered=false,focused=false,start=null,suppressClick=false;
  function updateToggle(){
    toggle.textContent=playing?"Pause":"Play";
    toggle.setAttribute("aria-label",playing?"Pause automatic rotation":"Play automatic rotation");
    counter.setAttribute("aria-live",playing?"off":"polite");
  }
  function schedule(){
    clearTimeout(timer);
    if(playing&&!hovered&&!focused&&!document.hidden) timer=setTimeout(()=>show(index+1),8000);
  }
  function show(i){
    index=(i+slides.length)%slides.length;
    img.src=slides[index];
    img.alt="Announcement slide "+(index+1);
    link.href=slides[index];
    link.setAttribute("aria-label","Open announcement slide "+(index+1)+" in a new tab");
    counter.textContent=(index+1)+" / "+slides.length;
    const preload=new Image();
    preload.src=slides[(index+1)%slides.length];
    schedule();
  }
  function manual(i){playing=false;updateToggle();show(i)}
  document.getElementById("previous").onclick=()=>manual(index-1);
  document.getElementById("next").onclick=()=>manual(index+1);
  toggle.onclick=()=>{playing=!playing;updateToggle();schedule()};
  carousel.addEventListener("mouseenter",()=>{hovered=true;schedule()});
  carousel.addEventListener("mouseleave",()=>{hovered=false;schedule()});
  carousel.addEventListener("focusin",()=>{focused=true;schedule()});
  carousel.addEventListener("focusout",event=>{if(!carousel.contains(event.relatedTarget)){focused=false;schedule()}});
  carousel.addEventListener("keydown",event=>{
    if(event.key==="ArrowLeft"||event.key==="ArrowRight"){event.preventDefault();manual(index+(event.key==="ArrowLeft"?-1:1))}
  });
  stage.addEventListener("touchstart",event=>{start=event.touches.length===1?{x:event.touches[0].clientX,y:event.touches[0].clientY}:null}, {passive:true});
  stage.addEventListener("touchend",event=>{
    if(!start)return;const t=event.changedTouches[0],dx=t.clientX-start.x,dy=t.clientY-start.y;start=null;
    if(Math.abs(dx)>45&&Math.abs(dx)>Math.abs(dy)*1.3){suppressClick=true;manual(index+(dx<0?1:-1));setTimeout(()=>suppressClick=false,400)}
  },{passive:true});
  stage.addEventListener("click",event=>{if(suppressClick){event.preventDefault();suppressClick=false}});
  document.addEventListener("visibilitychange",schedule);
  motion.addEventListener("change",event=>{if(event.matches){playing=false;updateToggle();schedule()}});
  updateToggle();show(0);
}
const parentOrigins=["https://ripleytabernacle.com","https://www.ripleytabernacle.com"];
const main=document.querySelector("main");
function sendSize(){
  if(window.parent===window)return;
  const height=Math.ceil(main.getBoundingClientRect().height);
  parentOrigins.forEach(origin=>window.parent.postMessage({type:"rtbc-announcements-size",height},origin));
}
window.addEventListener("message",event=>{
  if(event.source===window.parent&&parentOrigins.includes(event.origin)&&event.data?.type==="rtbc-announcements-size-request")sendSize();
});
window.addEventListener("load",sendSize);
window.addEventListener("resize",sendSize);
if("ResizeObserver" in window)new ResizeObserver(sendSize).observe(main);
sendSize();
</script></body></html>"""
carousel_tokens = {
    "DATE_LABEL": html.escape(label),
    "FIRST_SLIDE": carousel_image,
    "CAROUSEL_CONTROLS": carousel_controls.replace("TOTAL_SLIDES", str(len(urls))),
    "CAROUSEL_URLS": json.dumps(urls),
}
(SITE / "events-carousel.html").write_text(
    re.sub(r"\b(DATE_LABEL|FIRST_SLIDE|CAROUSEL_CONTROLS|CAROUSEL_URLS)\b",
           lambda m: carousel_tokens[m.group()], carousel_template),
    encoding="utf-8"
    
# Publish announcement image list for the native WordPress Divi slider.
manifest = {
    "date": label,
    "images": [
        "https://mattrtbc.github.io/rtbc-bulletin/" + url
        for url in urls
    ]
}

(SITE / "announcements-manifest.json").write_text(
    json.dumps(manifest, indent=2),
    encoding="utf-8"
)
)
print(f"Built events-carousel.html with {len(urls)} slides")
