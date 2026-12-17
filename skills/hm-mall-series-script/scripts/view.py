"""Build an offline, printable HTML review view for a series video script.

The module intentionally has no file, network, or browser dependencies.  The
caller owns the data loading step and may pass trusted local image data URLs in
``pictures``.
"""

from __future__ import annotations
from infoai import learning_by_shot
from brief import trace_html

import html
from urllib.parse import quote
import json
from urllib.parse import urlsplit
from collections.abc import Mapping, Sequence
from typing import Any


__all__ = ["render"]


_PARTS = (
    ("part-origin", "產品溯源", 0, 60),
    ("part-benefit", "產品優點", 60, 140),
    ("part-contrast", "對比優勢", 140, 200),
)


_STYLE = r"""
:root {
  --cream: #f5f0e7;
  --paper: #fbf9f4;
  --ink: #183c35;
  --muted: #6c746e;
  --line: #d9d8cc;
  --soft-green: #e3ece5;
  --gold: #885829;
  --shadow: 0 18px 50px rgba(24, 60, 53, .08);
  color-scheme: light;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--cream);
  color: #24352f;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang HK", "PingFang TC",
    "Noto Sans TC", "Microsoft JhengHei", sans-serif;
  line-height: 1.65;
}
button, summary, a { -webkit-tap-highlight-color: transparent; }
button, summary { font: inherit; }
a { color: inherit; }
.page-shell { max-width: 1220px; margin: 0 auto; padding: 34px 24px 80px; }
.masthead {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 30px;
  align-items: end;
  padding: 8px 0 24px;
  border-bottom: 1px solid var(--line);
}
.kicker {
  margin: 0 0 8px;
  color: var(--gold);
  font-size: .72rem;
  font-weight: 700;
  letter-spacing: .14em;
  text-transform: uppercase;
}
h1, h2, h3, p { margin-top: 0; }
h1 {
  max-width: 820px; text-wrap: balance;
  margin-bottom: 12px;
  color: var(--ink);
  font-family: "Noto Serif TC", "Songti TC", "STSong", serif;
  font-size: clamp(1.8rem, 4vw, 2.65rem);
  font-weight: 600;
  letter-spacing: .02em;
  line-height: 1.25;
}
.subtitle { max-width: 700px; margin-bottom: 0; color: var(--muted); font-size: .94rem; }
.meta {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px 18px;
  margin: 0;
  color: var(--muted);
  font-size: .82rem;
  text-align: right;
}
.meta div { display: grid; gap: 1px; }
.meta dt { color: var(--gold); font-size: .67rem; letter-spacing: .12em; }
.meta dd { margin: 0; color: var(--ink); font-weight: 600; }
.quick-nav {
  position: sticky;
  z-index: 5;
  top: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  padding: 12px 0;
  background: color-mix(in srgb, var(--cream) 90%, transparent);
  backdrop-filter: blur(12px);
}
.quick-nav a, .copy-button {
  border: 1px solid var(--line);
  border-radius: 99px;
  color: var(--ink);
  background: rgba(251, 249, 244, .75);
  font-size: .78rem;
  text-decoration: none;
  transition: border-color .18s ease, background .18s ease, transform .18s ease;
}
.quick-nav a { padding: 5px 12px; }
.quick-nav a:hover, .copy-button:hover { border-color: var(--ink); background: var(--soft-green); }
.quick-nav a:focus-visible, .copy-button:focus-visible, summary:focus-visible {
  outline: 2px solid var(--gold);
  outline-offset: 2px;
}
.copy-button { cursor: pointer; padding: 6px 11px; }
.copy-button:active { transform: translateY(1px); }
.copy-status { min-height: 1.6em; margin: 2px 0 5px; color: var(--muted); font-size: .78rem; }
.deliverables{margin:4px 0 16px;padding:10px 14px;border:1px solid #bed0c6;border-radius:6px;background:#fcfbf7;scroll-margin-top:90px}
.deliverables summary{font-size:.94rem;font-weight:600;color:var(--ink);cursor:pointer}
.deliverables summary::after{content:'按用途開啟文件';font-weight:400;font-size:.78rem;color:#55655d;float:right;margin-top:3px}
.deliverables[open] summary::after{content:'收起'}
.file-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 22px;margin-top:12px}
@media(max-width:760px){.file-grid{grid-template-columns:1fr}}
.file-grid a{min-width:0;display:flex;align-items:center;gap:9px;padding:11px 0;text-decoration:none;border-top:1px solid var(--line);font-size:.9rem}
.file-grid a:hover span{text-decoration:underline}
.file-grid em{font-family:Georgia,serif;font-style:normal;color:var(--gold)}
.file-grid small{margin-left:auto;color:#53635d;font-size:.7rem}
.word-link{display:inline-block;padding:6px 13px;border-radius:30px;background:var(--ink);color:white;font-size:.8rem;text-decoration:none}
.word-link:hover{background:#365f51}
@media print{.deliverables,.word-link{display:none}}
.hero-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.timeline-ticks span:last-child{justify-self:end}.timeline-wrap { margin: 15px 0 20px; }
.timeline-head { display: flex; justify-content: space-between; gap: 16px; align-items: baseline; margin-bottom: 12px; }
.eyebrow {
  margin: 0 0 5px;
  color: var(--gold);
  font-size: .68rem;
  font-weight: 700;
  letter-spacing: .13em;
  text-transform: uppercase;
}
.timeline-title { margin: 0; color: var(--ink); font-family: "Noto Serif TC", "Songti TC", serif; font-size: 1.3rem; font-weight: 600; }
.timeline-note { margin: 0; color: var(--muted); font-size: .8rem; }
.timeline {
  display: grid;
  grid-template-columns: 3fr 4fr 3fr;
  gap: 6px;
  min-height: 76px;
}
.timeline-part {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-width: 0;
  padding: 13px 15px 11px;
  border-top: 3px solid var(--ink);
  background: var(--soft-green);
  text-decoration: none;
}
.timeline-part:nth-child(2) { border-color: var(--gold); background: #eee8dc; }
.timeline-part:nth-child(3) { border-color: #637b68; background: #e8eee7; }
.timeline-part:hover { filter: saturate(1.08); }
.timeline-part strong { overflow: hidden; color: var(--ink); font-size: .9rem; text-overflow: ellipsis; white-space: nowrap; }
.timeline-part small { color: var(--muted); font-size: .72rem; }
.timeline-ticks { display:grid;grid-template-columns:3fr 4fr 3fr 0; padding-top: 7px; color: var(--muted); font-variant-numeric: tabular-nums; font-size: .72rem; }
.script-section { scroll-margin-top: 78px; margin-top: 38px; }
.section-head {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 14px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line);
}
.section-head h2 { margin: 0; color: var(--ink); font-family: "Noto Serif TC", "Songti TC", serif; font-size: 1.45rem; font-weight: 600; }
.section-time { margin: 0; color: var(--muted); font-variant-numeric: tabular-nums; font-size: .78rem; }
.shot-list { display: grid; gap: 13px; }
.shot {
  scroll-margin-top: 88px;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--paper);
  box-shadow: var(--shadow);
}
.shot-head { display: flex; align-items: center; gap: 11px; padding: 11px 15px; border-bottom: 1px solid var(--line); background: rgba(227, 236, 229, .42); }
.shot-id { min-width: 2.05rem; color: var(--gold); font-size: .9rem; font-weight: 700; font-variant-numeric: tabular-nums; }
.shot-info { display: flex; flex: 1; flex-wrap: wrap; gap: 4px 12px; align-items: center; min-width: 0; }
.shot-section-label { color: var(--ink); font-size: .82rem; font-weight: 600; }
.shot-time { color: var(--muted); font-size: .75rem; font-variant-numeric: tabular-nums; }
.shot-copy { margin-left: auto; flex-shrink: 0; }
.info-badges { display:flex; flex-wrap:wrap; gap:6px; margin:10px 0 0; }
.info-badge { display:inline-flex; max-width:100%;flex-wrap:wrap;overflow-wrap:anywhere; align-items:baseline; gap:6px; padding:4px 9px; border-radius:99px; background:#f5eadb; color:var(--gold); font-size:.73rem; font-weight:700; line-height:1.35; }
.info-badge time { font-variant-numeric:tabular-nums; }
.info-lessons { margin:8px 0 0; padding:9px 11px; border-left:3px solid var(--gold); background:#f8f4ec; color:#48574e; font-size:.83rem; line-height:1.55; }
.knowledge-index { margin:18px 0 4px; padding:13px 15px; border:1px solid #d9c8ad; border-radius:7px; background:#fbf5e9; }
.knowledge-index h3 { margin:0 0 8px; color:var(--ink); font-size:1rem; }
.knowledge-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,255px),1fr)); gap:7px 16px; }
.knowledge-grid a { display:flex; flex-wrap:wrap;overflow-wrap:anywhere; gap:8px; align-items:baseline; color:var(--ink); font-size:.82rem; text-decoration:none; }
.knowledge-grid a:hover { text-decoration:underline; text-underline-offset:3px; }
.knowledge-grid time { color:var(--gold); font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
.av-grid { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, .8fr); }
.av-cell { min-width: 0; padding: 17px 18px 16px; }
.av-cell + .av-cell { border-left: 1px solid var(--line); }
.av-cell .eyebrow { margin-bottom: 8px; }
.visual-copy, .narration { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.visual-copy { color: #33443c; }
.narration { color: var(--ink); font-family: "Noto Serif TC", "Songti TC", serif; font-size: 1rem; line-height: 1.85; }
.narration::before { content: "「"; color: var(--gold); }
.narration::after { content: "」"; color: var(--gold); }
.asset-chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 13px; }
.asset-chip { overflow-wrap:anywhere; padding: 2px 8px; border-radius: 99px; background: var(--soft-green); color: var(--ink); font-size: .72rem; }
.thumb-strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.thumb { width: 102px; margin: 0; }
.thumb img { display: block; width: 102px; height: 102px; border: 1px solid var(--line); border-radius: 4px; background: #ece9e0; object-fit: contain; }
.thumb figcaption { margin-top: 3px; overflow: hidden; color: var(--muted); font-size: .68rem; text-overflow: ellipsis; white-space: nowrap; }
.prompts { border-top: 1px solid var(--line); }
.prompts summary { padding: 8px 18px; cursor: pointer; color: var(--muted); font-size: .75rem; }
.prompts summary:hover { color: var(--ink); }
.ref-trail{padding:0 18px 12px;color:var(--muted);font-size:.79rem;overflow-wrap:anywhere}.prompt-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; padding: 0 18px 17px; }
.prompt { min-width: 0; padding: 11px 12px; border-left: 2px solid var(--gold); background: #f4f1e9; }
.prompt-label { margin: 0 0 4px; color: var(--gold); font-size: .7rem; font-weight: 700; letter-spacing: .08em; }
.prompt-text { margin: 0; color: #3c4c44; white-space: pre-wrap; overflow-wrap: anywhere; font-size: .84rem; }
.empty { margin: 0; padding: 17px; border: 1px dashed var(--line); color: var(--muted); font-size: .84rem; }
.secondary-stack { display: grid; gap: 10px; margin-top: 46px; scroll-margin-top: 78px; }
.secondary {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: rgba(251, 249, 244, .62);
}
.secondary summary { padding: 13px 16px; cursor: pointer; color: var(--ink); font-size: .88rem; font-weight: 600; }
.secondary summary::marker { color: var(--gold); }
.secondary-body { padding: 0 16px 17px; }
.secondary-body ul { margin: 0; padding-left: 1.2rem; }
.secondary-body li { padding: 3px 0; color: #495850; font-size: .84rem; white-space: pre-wrap; overflow-wrap: anywhere; }
.asset-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }
.asset-card { display: grid; grid-template-columns: 1fr auto; gap: 10px; padding: 12px; border: 1px solid var(--line); background: var(--paper); }
.asset-card h3 { margin: 0 0 3px; color: var(--ink); font-size: .88rem; }
.asset-card p { margin: 0; color: var(--muted); font-size: .76rem; }
.asset-card .asset-id { color: var(--gold); font-variant-numeric: tabular-nums; }
.asset-card .thumb { grid-row: span 2; }
.asset-meta { display: grid; grid-column: 1 / -1; grid-template-columns: max-content 1fr; gap: 2px 10px; margin: 6px 0 0; border-top: 1px solid var(--line); padding-top: 7px; font-size: .72rem; }
.asset-meta dt { color: var(--muted); }
.asset-meta dd { margin: 0; overflow-wrap: anywhere; }
.comparison{margin:18px 0 0;font-size:.86rem;color:#385148;overflow-wrap:anywhere}
.comparison h3{font-size:1rem;margin:18px 0 6px;color:var(--ink)}
.comparison dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:8px 15px}
.comparison dt{font-weight:600;color:var(--ink)}.comparison dd{margin:0}
.comparison a{color:#175a51;text-underline-offset:3px}
.asset-card,.asset-card>div,.meta div{min-width:0;overflow-wrap:anywhere}
.thumb figcaption{white-space:normal}
.frame{display:block;width:102px;height:102px;background:white;overflow:hidden;border-radius:4px}
.frame:focus-within{outline:2px solid var(--gold)}
.frame img{border:none;border-radius:0}
.thumb img{cursor:zoom-in}
#lightbox {padding:14px;background:var(--paper);border:1px solid var(--line);border-radius:8px;color:var(--ink);max-width:min(94vw,860px)}
#lightbox::backdrop{background:#102f29c4}
#lightbox img{display:block;max-width:min(83vw,780px);max-height:72vh;object-fit:contain}
#lightbox p{display:flex;justify-content:space-between;align-items:center;gap:12px;max-width:80vw;margin:12px auto 0;overflow-wrap:anywhere}
#lightbox button{white-space:nowrap}
.footer-note { margin-top: 38px; color: var(--muted); font-size: .74rem; }
[id] {scroll-margin-top:75px}
.narration + button{margin-top:14px}
.asset-meta dd{min-width:0}
@media (max-width: 720px) {
  .page-shell { padding: 22px 14px 55px; }
  .masthead { grid-template-columns: 1fr; gap: 16px; }
  .meta { justify-content: flex-start; text-align: left; }
  .timeline { grid-template-columns: 1fr; gap: 5px; }
  .timeline-part { min-height: 58px; }
  .timeline-ticks { display: none; }
  .section-head { align-items: flex-start; flex-direction: column; gap: 3px; }
  .av-grid { grid-template-columns: 1fr; }
  .av-cell + .av-cell { border-top: 1px solid var(--line); border-left: 0; }
  .prompt-grid { grid-template-columns: 1fr; }
  .shot-head { align-items: flex-start; flex-wrap: wrap; }
  .shot-copy { margin-left: 0; }
}
@media print {
  :root { --cream: #fff; --paper: #fff; --shadow: none; }
  body { background: #fff; color: #111; }
  .page-shell { max-width: none; padding: 0; }
  .quick-nav, .copy-button, .copy-status, .hero-tools { display: none !important; }
  .masthead { padding-top: 0; }
  .timeline-wrap { margin: 19px 0 24px; }
  .script-section { break-inside: avoid; margin-top: 22px; }
  .shot { break-inside: avoid; box-shadow: none; }
  .prompts { break-inside: avoid; }
  .prompts[open] summary { display: none; }
  .prompts:not([open]) { display: none; }
  .secondary-stack { margin-top: 28px; }
  .secondary { break-inside: avoid; }
  .secondary[open] summary { border-bottom: 1px solid var(--line); }
  a { text-decoration: none; }
}
"""


_SCRIPT = r"""
(() => {
  const source = document.getElementById("copy-payload");
  const status = document.querySelector("[data-copy-status]");
  let payload = {};
  try { payload = JSON.parse(source ? source.textContent : "{}"); } catch (_) {}

  const box=document.getElementById("lightbox");
  document.querySelectorAll(".thumb img").forEach(img=>{
    img.setAttribute("role","button"); img.tabIndex=0;
    img.setAttribute("aria-label","放大 "+img.alt);
    const open=()=>{
      const big=box.querySelector("img") || box.insertBefore(document.createElement("img"),box.firstChild);
      big.src=img.src;big.alt=img.alt;box.querySelector("span").textContent=img.alt;
      box.showModal()
    };
    img.addEventListener("click",open);
    img.addEventListener("keydown",e=>{if([" ","Enter"].includes(e.key)){e.preventDefault();open()}});
  });
  box.addEventListener("click",e=>{if(e.target===box||e.target.closest("button"))box.close()});
  function expand(){
    const h=location.hash.slice(1);
    const t=document.getElementById(h);
    if(t?.matches("details"))t.open=true;
    else if(h==="source" && t)t.querySelector("details").open=true;
  }
  expand();window.addEventListener("hashchange",expand);
  function fallback(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.focus();
    area.select();
    let copied = false;
    try { copied = document.execCommand("copy"); } catch (_) {}
    area.remove();
    return copied;
  }

  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(() => true, () => fallback(text));
    }
    return Promise.resolve(fallback(text));
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest(".quick-nav a");
    if(link && link.hash){const t=document.querySelector(link.hash); if(t?.matches('details'))t.open=true;else if(link.hash==='#source')t.querySelector('details').open=true}
    const button = event.target.closest("[data-copy-key]");
    if (!button) return;
    const text = payload[button.dataset.copyKey] || "";
    if (!text) {
      if (status) status.textContent = "沒有可複製的文字。";
      return;
    }
    copy(text).then((ok) => {
      if (status) status.textContent = ok ? "已複製到剪貼簿。" : "複製未成功，請手動選取文字。";
      const label = button.dataset.original || button.textContent;
      button.dataset.original = label;
      button.textContent = ok ? '已複製' : '請選取文字';
      setTimeout(()=>{button.textContent=label},1500);
    });
  });
})();
"""


def _text(value: Any) -> str:
    """Return display text without treating missing values as product facts."""

    if value is None:
        return ""
    return str(value).strip()


def _esc(value: Any) -> str:
    return html.escape(_text(value), quote=True)


def _records(value: Any) -> list[Mapping[str, Any]]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [item for item in value if isinstance(item, Mapping)]
    return []


def _info_badges(infos: Sequence[Mapping[str, Any]], shot_index: int) -> tuple[str, str]:
    badges = []
    lessons = []
    for item in infos:
        if item.get("at") is None:
            continue
        label = item.get("topic") or "知識點"
        badges.append(f'<a class="info-badge" href="#shot-{shot_index + 1}"><time>{_esc(_clock(item["at"]))}</time><span>infoAI 知識點 {item["number"]:02d}</span><b>{_esc(label)}</b></a>')
        if item.get("lesson"):
            lessons.append(f'<span>{_esc(item["lesson"])}</span>')
    badge_html = '<div class="info-badges" aria-label="infoAI 知識點">' + "".join(badges) + "</div>" if badges else ""
    lesson_html = '<div class="info-lessons" aria-label="知識點摘要">' + "<br>".join(lessons) + "</div>" if lessons else ""
    return badge_html, lesson_html


def _number(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool) or _text(value) == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _clock(value: Any) -> str:
    seconds = _number(value)
    if seconds is None:
        return "—"
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _value_for_meta(value: Any) -> str:
    if isinstance(value, (Mapping, list, tuple)):
        try:
            return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
        except (TypeError, ValueError):
            return str(value)
    return _text(value)


def _safe_picture(value: Any) -> str:
    """Only permit caller-supplied embedded data URLs in image attributes."""

    candidate = _text(value)
    return candidate if candidate.startswith("data:") else ""


def _script_json(value: Any) -> str:
    """Serialize JSON safely inside a script element."""

    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _thumb(asset_id: str, asset: Mapping[str, Any], pictures: Mapping[Any, Any], relative: float=1) -> str:
    picture = ""
    for key in (asset_id, asset.get("id")):
        if key in pictures:
            picture = _safe_picture(pictures.get(key))
            if picture:
                break
    if not picture:
        return ""
    label = _text(asset.get("name")) or asset_id or "原始素材"
    if asset.get("detail_box"):
        from items import detail_image
        return '<figure class="thumb">'+detail_image(asset,picture,label)+f'<figcaption>{_esc(label)}</figcaption></figure>'
    x, y = asset.get("display_margin",(0,0))
    if x or y or relative!=1:
        scale=relative/(1-2*min(x,y))
        return ('<figure class="thumb"><span class="frame">'
                f'<img src="{html.escape(picture,quote=True)}" alt="{_esc(label)}" loading="lazy" style="transform:scale({scale:.4f})">'
                f'</span><figcaption>{_esc(label)}</figcaption></figure>')
    return (
        '<figure class="thumb">'
        f'<img src="{html.escape(picture, quote=True)}" alt="{_esc(label)}" loading="lazy">'
        f"<figcaption>{_esc(label)}</figcaption>"
        "</figure>"
    )


def _asset_ids(shot: Mapping[str, Any]) -> list[str]:
    values = shot.get("assets")
    if isinstance(values, (str, bytes, bytearray)):
        values = [values]
    if not isinstance(values, Sequence):
        return []
    result: list[str] = []
    for value in values:
        if isinstance(value, Mapping):
            value = value.get("id")
        item = _text(value)
        if item and item not in result:
            result.append(item)
    return result


def _field_list(items: Any, empty: str) -> str:
    values = [_text(item) for item in (items if isinstance(items, Sequence) and not isinstance(items, (str, bytes, bytearray)) else [])]
    values = [value for value in values if value]
    if not values:
        return f'<p class="empty">{_esc(empty)}</p>'
    return '<ul>' + "".join(f"<li>{_esc(value)}</li>" for value in values) + "</ul>"


def render(data: Mapping[str, Any] | None, audit: Sequence[Any] | None, pictures: Mapping[Any, Any] | None, *, files=(), document="") -> str:
    """Return a complete offline HTML document for the supplied script data.

    ``pictures`` is deliberately treated as a mapping of asset ID to already
    embedded ``data:`` URLs.  External URLs are ignored so this renderer never
    turns a review page into a network-dependent document.
    """

    source: Mapping[str, Any] = data if isinstance(data, Mapping) else {}
    picture_map: Mapping[Any, Any] = pictures if isinstance(pictures, Mapping) else {}
    assets = _records(source.get("assets"))
    shots = _records(source.get("shots"))
    analysis = source.get("analysis")
    audits = audit if isinstance(audit, Sequence) and not isinstance(audit, (str, bytes, bytearray)) else []

    asset_by_id: dict[str, Mapping[str, Any]] = {}
    for asset in assets:
        asset_id = _text(asset.get("id"))
        if asset_id:
            asset_by_id[asset_id] = asset

    title = _text(source.get("title")) or _text(source.get("series")) or "系列腳本"
    brand = _text(source.get("brand"))
    series = _text(source.get("series"))
    language = _text(source.get("language"))

    meta = []
    for label, value in (("品牌", brand), ("系列", series), ("語言", language)):
        if value:
            meta.append(f'<div><dt>{label}</dt><dd>{_esc(value)}</dd></div>')

    narration_parts: list[str] = []
    copy_payload: dict[str, str] = {}
    rendered_shots: dict[str, list[str]] = {part_id: [] for part_id, _, _, _ in _PARTS}
    other_shots: list[str] = []
    by_shot = learning_by_shot({"shots": shots})
    knowledge_items = []

    for index, shot in enumerate(shots):
        shot_id = _text(shot.get("id")) or f"{index + 1:02d}"
        anchor_id = f"shot-{index + 1}"
        section = _text(shot.get("section"))
        start = _clock(shot.get("start"))
        end = _clock(shot.get("end"))
        time_range = f"{start} — {end}"
        visual = _text(shot.get("visual"))
        vo = _text(shot.get("vo"))
        image_prompt = _text(shot.get("image_prompt"))
        video_prompt = _text(shot.get("video_prompt"))
        ids = _asset_ids(shot)
        infos = by_shot[shot_id]
        for info in infos:
            if info.get("at") is not None:
                knowledge_items.append((info["at"], index + 1, shot_id, info.get("topic") or "知識點", info.get("lesson") or ""))

        if vo:
            narration_parts.append(vo)

        copy_lines = [f"鏡頭 {shot_id}｜{time_range}"]
        if section:
            copy_lines.append(f"段落　{section}")
        if ids:
            copy_lines.append("參考　"+"、".join(ids))
        if visual:
            copy_lines.append(f"畫面　{visual}")
        if image_prompt:
            copy_lines.append(f"圖片提示詞　{image_prompt}")
        if video_prompt:
            copy_lines.append(f"影片提示詞　{video_prompt}")
        if vo:
            copy_lines.append(f"旁白　{vo}")
        copy_payload[f"shot-{index}"] = "\n".join(copy_lines)

        copy_payload[f"image-{index}"] = image_prompt
        copy_payload[f"video-{index}"] = video_prompt
        copy_payload[f"vo-{index}"] = vo
        labels = [asset_by_id.get(k, {}).get('sku') or asset_by_id.get(k, {}).get('name') or k for k in ids]
        chips = "".join(f'<span class="asset-chip">{_esc(label)}</span>' for label in dict.fromkeys(labels))
        chip_html = f'<div class="asset-chips" aria-label="使用素材">{chips}</div>' if chips else ""
        dims=[asset_by_id.get(k,{}).get("width_mm") for k in ids if k in picture_map]
        largest=max(dims) if dims and all(dims) else None
        thumbs = "".join(
            _thumb(asset_id, asset_by_id.get(asset_id, {"id": asset_id}), picture_map,
                   asset_by_id.get(asset_id,{}).get("width_mm",largest)/largest if largest else 1)
            for asset_id in ids
        )
        thumb_html = f'<div class="thumb-strip" aria-label="原始產品縮圖">{thumbs}</div>' if thumbs else ""

        prompt_blocks = []
        if image_prompt:
            prompt_blocks.append(f'<div class="prompt"><p class="prompt-label">圖片提示詞　<button class="copy-button" type="button" data-copy-key="image-{index}">複製圖片提示</button></p><p class="prompt-text">{_esc(image_prompt)}</p></div>')
        if video_prompt:
            prompt_blocks.append(f'<div class="prompt"><p class="prompt-label">影片提示詞　<button class="copy-button" type="button" data-copy-key="video-{index}">複製影片提示</button></p><p class="prompt-text">{_esc(video_prompt)}</p></div>')
        prompt_html = (
            '<details class="prompts"><summary>圖片及影片提示詞</summary><div class="prompt-grid">'
            + "".join(prompt_blocks)
            + "</div></details>"
            if prompt_blocks
            else ""
        )
        if shot.get('refs'):
            trail = '、'.join(map(str, shot['refs']))
            prompt_html = prompt_html.replace('</div></details>', '</div><p class="ref-trail">資料位置　'+_esc(trail)+'</p></details>')
        visual_html = _esc(visual) if visual else '<span class="muted">—</span>'
        vo_html = _esc(vo) if vo else '<span class="muted">—</span>'
        brief=_text(shot.get('title'))
        info_badges, info_lessons = _info_badges(infos, index)
        shot_html = (
            f'<article class="shot" id="{_esc(anchor_id)}">'
            '<header class="shot-head">'
            f'<span class="shot-id">{_esc(shot_id)}</span>'
            '<div class="shot-info">'
            f'<span class="shot-section-label">{_esc(brief or section)}</span>'
            f'<span class="shot-time">{_esc(time_range)}</span>'
            '</div>'
            f'<button class="copy-button shot-copy" type="button" data-copy-key="shot-{index}">複製本鏡</button>'
            '</header>'
            f'{info_badges}{info_lessons}'
            '<div class="av-grid">'
            '<section class="av-cell"><p class="eyebrow">畫面</p>'
            f'<p class="visual-copy">{visual_html}</p>{chip_html}{thumb_html}</section>'
            '<section class="av-cell"><p class="eyebrow">旁白</p>'
            f'<p class="narration">{vo_html}</p><button class="copy-button" type="button" data-copy-key="vo-{index}">複製旁白</button></section>'
            '</div>'
            f'{prompt_html}</article>'
        )

        placed = False
        for part_id, part_name, _, _ in _PARTS:
            if section == part_name:
                rendered_shots[part_id].append(shot_html)
                placed = True
                break
        if not placed:
            other_shots.append(shot_html)

    copy_payload["full"] = "\n\n".join(v for k,v in copy_payload.items() if k.startswith("shot-"))
    copy_payload["narration"] = "\n\n".join(narration_parts)

    sections = []
    for index, (part_id, part_name, start, end) in enumerate(_PARTS, 1):
        body = "".join(rendered_shots[part_id]) or '<p class="empty">此段暫無鏡頭資料。</p>'
        sections.append(
            f'<section class="script-section" id="{part_id}">'
            '<header class="section-head"><div>'
            f'<p class="eyebrow">段落 {index:02d}</p><h2>{_esc(part_name)}</h2>'
            '</div>'
            f'<p class="section-time">{_clock(start)} — {_clock(end)} · {end - start} 秒</p>'
            '</header>'
            f'<div class="shot-list">{body}</div></section>'
        )
    if other_shots:
        sections.append(
            '<section class="script-section" id="part-other"><header class="section-head"><div>'
            '<p class="eyebrow">補充</p><h2>其他鏡頭</h2></div>'
            '<p class="section-time">按原始資料顯示</p></header>'
            f'<div class="shot-list">{"".join(other_shots)}</div></section>'
        )

    asset_cards = []
    for asset in assets:
        asset_id = _text(asset.get("id"))
        name = _text(asset.get("name")) or asset_id or "素材"
        need = _text(asset.get("need"))
        details = []
        for key, value in asset.items():
            if key in {"id", "name", "need", "sku", "file", "url", "display_margin", "width_mm", "detail_box"} or value is None or _text(value) == "":
                continue
            details.append(f'<dt>{_esc(key)}</dt><dd>{_esc(_value_for_meta(value))}</dd>')
        detail_html = f'<dl class="asset-meta">{"".join(details)}</dl>' if details else ""
        image_html = _thumb(asset_id, asset, picture_map)
        asset_cards.append(
            '<article class="asset-card">'
            f'<div><p class="asset-id">{_esc(asset_id)}</p><h3>{_esc(name)}</h3>'
            + (f'<p>{_esc(need)}</p>' if need else "")
            + f"</div>{image_html}{detail_html}</article>"
        )
    asset_body = "".join(asset_cards) or '<p class="empty">沒有素材清單。</p>'

    analysis_body = _field_list(analysis, "沒有分析筆記。")
    def link(name, target):
        label=_esc(name)
        try:
            url=urlsplit(_text(target))
            if url.scheme in ("http","https") and url.hostname and not url.username and not url.password:
                return f'<a target="_blank" rel="noopener noreferrer" href="{_esc(target)}">{label} ↗</a>'
        except ValueError:
            pass
        return label
    c=source.get('comparison') or {}
    if c:
        analysis_body+='<section class="comparison"><h3>同類產品對照</h3>'
        analysis_body+='<p>'+link(c.get('other'),c.get('url'))+'　'+_esc(c.get('checked'))+'</p><dl>'
        for k,label in [('selection','選擇理由'),('conditions','比較條件'),('basis','資料依據'),('limit','適用範圍')]:
            if c.get(k):
                analysis_body+='<dt>'+label+'</dt><dd>'+_esc(c[k])+'</dd>'
        analysis_body+='</dl>'
        for m in c.get('measurements',[]):
            analysis_body+='<p><strong>'+_esc(m["metric"])+'</strong>　'+_esc(m["own"])+'（'+_esc(m["own_field"])+'）／'+_esc(m["other"])+'（'+_esc(m["other_field"])+'）</p>'
        for a in c.get('alternatives',[]):
            analysis_body+='<p>其他候選　'+link(a.get('name'),a.get('url'))+'　'+_esc(a.get('reason'))+'</p>'
        if source.get("sources"):
            analysis_body+='<h3>原始資料</h3>'
            for a in source['sources']:
                analysis_body+='<p>'+link(a.get("name"),a.get("url"))+'　'+_esc(a.get("scope"))+'</p>'
        analysis_body+='</section>' 
    audit_body = _field_list(audits, "沒有內部複核筆記。")
    audit_body += trace_html(source.get('brief_trace',[]),links=True)
    if source.get("fact_checks"):
        audit_body+='<section class="comparison"><h3>事實與適用範圍</h3><dl>'
        for note in source['fact_checks']:
            audit_body+='<dt>'+_esc(note["topic"])+'</dt><dd>'+_esc(note["decision"])+'<br><small>'+_esc(note["source"])+'</small></dd>'
        audit_body+='</dl></section>' 

    menu=''
    if files:
        titles=['產品營銷分析','完整影片腳本','逐鏡分鏡表','圖片提示詞','影片提示詞','旁白文稿','素材需求清單','腳本數據','自動質量審核']
        links=[]
        for i,(path,t) in enumerate(zip(files,titles),1):
            links.append(f'<a href="{quote(path.as_posix())}"><em>{i:02d}</em><span>{t}</span><small>{path.suffix[1:].upper()}</small></a>')
        menu=('<details id="deliverables" class="deliverables"><summary>九項成果</summary>'
              '<div class="file-grid">'+''.join(links)+'</div></details>')
    word_link=('<a class="word-link" href="'+quote(document)+'" download>下載圖文 Word</a>') if document else ''
    timeline = (
        '<div class="timeline" aria-label="200 秒三段時間線">'
        + "".join(
            f'<a class="timeline-part" href="#{part_id}"><strong>{_esc(name)}</strong>'
            f'<small>{_clock(start)} — {_clock(end)} · {end - start} 秒</small></a>'
            for part_id, name, start, end in _PARTS
        )
        + '</div><div class="timeline-ticks"><span>00:00</span><span>01:00</span><span>02:20</span><span>03:20</span></div>'
    )

    knowledge_items.sort(key=lambda item: (item[0], item[1], item[2]))
    knowledge_index = ""
    if knowledge_items:
        cards = "".join(
            f'<a href="#shot-{shot_index}"><time>{_esc(_clock(at))}</time><span>鏡 {_esc(real_id)}</span><b>{_esc(topic)}</b>'
            '</a>'
            for at, shot_index, real_id, topic, lesson in knowledge_items
        )
        knowledge_index = '<section class="knowledge-index" aria-label="infoAI 知識點索引"><h3>infoAI 知識點索引</h3><div class="knowledge-grid">' + cards + '</div></section>'

    return (
        '<!doctype html><html lang="zh-Hant-HK"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{_esc(title)} · 系列腳本</title><style>{_STYLE}</style></head><body>'
        '<main class="page-shell">'
        '<header class="masthead"><div><p class="kicker">HM MALL　/　系列腳本</p>'
        f'<h1>{_esc(title)}</h1>'
        f'<p class="subtitle">{len(shots)} 鏡　／　03:20　／　靈畫製作交接稿</p>'
        '</div>'
        + (f'<dl class="meta">{"".join(meta)}</dl>' if meta else "")
        + '</header>'
        '<nav class="quick-nav" aria-label="快速導覽">'
        '<a href="#script">腳本</a><a href="#source">分析</a><a href="#assets">素材</a><a href="#audit">內部複核</a>'
        '</nav>'
        + menu + '<div class="hero-tools">' + word_link + '<button class="copy-button" type="button" data-copy-key="full">複製完整腳本</button><button class="copy-button" type="button" data-copy-key="narration">複製完整旁白</button>'
        '<span class="copy-status" data-copy-status aria-live="polite"></span></div>'
        '<section class="timeline-wrap" aria-labelledby="timeline-title"><div class="timeline-head">'
        '<div><h2 class="timeline-title" id="timeline-title">分段時間</h2></div>'
        '<p class="timeline-note">60 / 80 / 60 秒</p></div>'
        + timeline + knowledge_index
        + '</section>'
        '<section id="script" aria-label="完整分鏡腳本">'
        + "".join(sections)
        + '</section>'
        '<section class="secondary-stack" id="source" aria-label="工作資料">'
        '<details class="secondary"><summary>產品與選購分析 · ' + str(len([item for item in analysis if _text(item)]) if isinstance(analysis, Sequence) and not isinstance(analysis, (str, bytes, bytearray)) else 0) + '</summary>'
        f'<div class="secondary-body">{analysis_body}</div></details>'
        '<details class="secondary" id="assets"><summary>素材清單 · ' + str(len(assets)) + '</summary>'
        f'<div class="secondary-body"><div class="asset-grid">{asset_body}</div></div></details>'
        '<details class="secondary" id="audit"><summary>腳本檢查與人工複核 · ' + str(len([item for item in audits if _text(item)])) + '</summary>'
        f'<div class="secondary-body">{audit_body}</div></details>'
        '</section>'
        ''
        '</main><dialog id="lightbox" aria-label="產品參考圖"><p><span></span><button class="copy-button" type="button">關閉</button></p></dialog>'
        f'<script type="application/json" id="copy-payload">{_script_json(copy_payload)}</script>'
        f'<script>{_SCRIPT}</script></body></html>'
    )
