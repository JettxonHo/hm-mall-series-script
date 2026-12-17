"""Render the six separately reviewable deliverables from one series plan.

The renderer is deliberately pure and offline.  It returns UTF-8 strings and
only references pictures already declared by the plan.  The caller can write
these files below ``九項成果/`` beside ``參考圖/``.
"""

from __future__ import annotations
from infoai import learning_by_shot
from changes import voice_density
from brief import trace_html
from needs import asset_action

import html
import json
import re
from collections import OrderedDict
from urllib.parse import quote, urlsplit
from typing import Any, Mapping, Sequence

FILES = (
    "01 產品營銷分析.html",
    "03 逐鏡分鏡表.html",
    "04 圖片提示詞.txt",
    "05 影片提示詞.txt",
    "07 素材需求清單.html",
    "09 自動質量審核.html",
)

_INFO_CSS = r"""
.info-badges{display:flex;flex-wrap:wrap;gap:6px;margin:9px 0 0}.info-badge{display:inline-flex;gap:6px;align-items:baseline;padding:3px 8px;border-radius:99px;background:#f5eadb;color:var(--accent);font-size:12px;font-weight:700;line-height:1.35}.info-badge time{font-variant-numeric:tabular-nums}.info-lesson{margin:8px 0 0;padding:8px 10px;border-left:3px solid var(--accent);background:#fbf5e9;color:#4f5c55;font-size:13px;line-height:1.55}.info-index{margin:15px 0;padding:12px 14px;border:1px solid #d9c8ad;border-radius:7px;background:#fbf5e9}.info-index h3{margin:0 0 7px;font-size:16px}.info-index a{display:inline-flex;gap:7px;margin:3px 12px 3px 0;text-decoration:none}.info-index a:hover{text-decoration:underline}.info-index time{color:var(--accent);font-weight:700;font-variant-numeric:tabular-nums}.info-index small{color:var(--muted);margin-left:5px}
"""

_CSS = r"""
:root{--ink:#153d38;--muted:#65736e;--line:#d9e1dc;--paper:#fffefb;--wash:#edf4f0;--accent:#8b592d}
*{box-sizing:border-box}html{color-scheme:light;scroll-behavior:smooth}body{margin:0;background:#f7f6f1;color:#263b37;font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang HK","Noto Sans CJK TC","Microsoft JhengHei",sans-serif}main{width:min(1100px,100%);margin:auto;padding:22px 22px 62px}a{color:#145d50;text-underline-offset:3px}a:hover{color:var(--accent)}header{display:flex;justify-content:space-between;gap:18px;align-items:flex-start;border-bottom:1px solid var(--ink);padding:10px 0 17px;margin-bottom:27px}h1,h2,h3,p{margin:0}h1,h2{font-family:"Songti TC","Noto Serif CJK TC",serif;color:var(--ink);line-height:1.3}h1{font-size:clamp(25px,4vw,38px)}h2{font-size:24px;margin:30px 0 12px}h3{font-size:16px;color:var(--ink);margin-bottom:5px}.brand{font-weight:750;letter-spacing:.08em;color:var(--ink)}.back{font-size:13px;color:var(--muted);white-space:nowrap}.meta{margin-top:9px;color:var(--muted)}.kicker{margin-bottom:9px;color:var(--accent);font-size:13px;font-weight:700;letter-spacing:.08em}.card{background:var(--paper);border:1px solid var(--line);border-radius:7px;padding:16px 18px;margin:12px 0;overflow-wrap:anywhere}.label{color:var(--accent);font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}.list{padding-left:1.25rem;margin:7px 0}.list li{margin:5px 0}.pair{display:grid;grid-template-columns:150px minmax(0,1fr);gap:14px;padding:10px 0;border-top:1px solid var(--line)}.pair:last-child{border-bottom:1px solid var(--line)}.pair b{color:var(--ink)}.table-wrap{overflow:auto}.shot{background:var(--paper);border:1px solid var(--line);border-radius:7px;padding:14px;margin:11px 0}.shot-head{display:flex;gap:10px;justify-content:space-between;align-items:baseline;border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:10px}.shot-title{font-weight:750;color:var(--ink)}.time{font-variant-numeric:tabular-nums;color:var(--accent);white-space:nowrap}.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}.cell{min-width:0}.cell+.cell{border-left:1px solid var(--line);padding-left:16px}.cell p{white-space:pre-wrap;overflow-wrap:anywhere}.thumbs{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.thumb{width:110px;margin:0}.thumb img{display:block;width:110px;height:92px;object-fit:contain;background:#fff;border:1px solid var(--line);border-radius:4px}.thumb figcaption{font-size:11px;color:var(--muted);line-height:1.35;margin-top:3px;overflow-wrap:anywhere}.small{font-size:13px;color:var(--muted)}code{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;overflow-wrap:anywhere}.status{padding:7px 10px;border-left:3px solid var(--accent);background:var(--wash);margin-top:8px}.ok{color:#1f6b57}.warning{color:#8b4b2c}.matrix{width:100%;border-collapse:collapse;min-width:650px;background:var(--paper)}.matrix th,.matrix td{border:1px solid var(--line);padding:8px 9px;vertical-align:top;text-align:left;overflow-wrap:anywhere}.matrix th{background:var(--wash);color:var(--ink);font-weight:700}.matrix td:first-child,.matrix th:first-child{white-space:nowrap}.asset-file{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;overflow-wrap:anywhere}.print-note{margin-top:28px;font-size:12px;color:var(--muted)}footer{margin-top:35px;border-top:1px solid var(--line);padding-top:12px;font-size:12px;color:var(--muted)}@media(max-width:680px){main{padding:14px 13px 42px}header{flex-direction:column;gap:5px;margin-bottom:18px}.grid,.two{grid-template-columns:1fr}.cell+.cell{border-left:0;border-top:1px solid var(--line);padding:12px 0 0}.pair{grid-template-columns:1fr;gap:2px}.thumb{width:92px}.thumb img{width:92px;height:80px}}@media print{body{background:white}main{max-width:none;padding:0}.back{display:none}.card,.shot{break-inside:avoid;box-shadow:none}.shot{margin:8px 0}a{text-decoration:none}.matrix{font-size:10px}}
.mat{display:grid;grid-template-columns:108px minmax(0,1fr);align-items:center;gap:15px;padding:13px;background:var(--paper);border:1px solid var(--line);border-radius:6px;overflow-wrap:anywhere}.notes{display:block}.sample img{display:block;width:108px;height:108px;object-fit:contain;background:white;border-radius:4px}.small{margin-top:5px;color:#515f5d}.fact{list-style:none;padding-left:0}.fact li+li{border-top:1px solid var(--line);padding-top:12px;margin-top:12px}.shot-head{flex-wrap:wrap}.matrix{min-width:0;table-layout:fixed;margin-top:10px;font-size:14px}.matrix td:first-child,.matrix th:first-child{white-space:normal}.matrix th:nth-child(1){width:21%}.matrix th:nth-child(2){width:40%}.matrix th:nth-child(3),.matrix th:nth-child(4){width:10%}.mat,.matrix tr{break-inside:avoid}.brand{font-size:14px;margin-bottom:14px}.kicker{margin-bottom:5px}.pair:first-child{border-top:0}.pair:last-child{border-bottom:0}h2{font-size:21px}header .meta{font-size:14px}.grid{grid-template-columns:repeat(auto-fit,minmax(min(400px,100%),1fr))}
@media(max-width:760px){.matrix,.matrix tbody,.matrix tr,.matrix td{display:block;width:100%}.matrix thead{display:none}.matrix tr{margin:12px 0;border:1px solid var(--line)}.matrix td{border:none;border-bottom:1px solid var(--line)}.matrix td:before{content:attr(data-label);display:block;color:var(--accent);font-size:12px}.matrix td:first-child{background:var(--wash)}.table-wrap{overflow:visible}.mat{grid-template-columns:86px minmax(0,1fr);gap:10px}.sample img{width:86px;height:86px}.thumb img{width:100%}.thumb{width:min(106px,46%)}.time{white-space:normal}.shot-head{display:block}.time{display:block}.card{padding:12px}.shot{padding:12px}}
"""


def _s(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _info_html(records) -> tuple[str, str]:
    badges = []
    lessons = []
    for info in records:
        if info["at"] is None:
            continue
        topic = info["topic"] or "知識點"
        badges.append(f'<span class="info-badge"><time>{_esc(_clock(info["at"]))}</time><span>infoAI 知識點 {info["number"]:02d}</span><b>{_esc(topic)}</b></span>')
        if info["lesson"]:
            lessons.append(f'<span>{_esc(info["lesson"])}</span>')
    badge = '<div class="info-badges" aria-label="infoAI 知識點">' + "".join(badges) + '</div>' if badges else ""
    lesson = '<div class="info-lesson" aria-label="知識點摘要">' + '<br>'.join(lessons) + '</div>' if lessons else ""
    return badge, lesson


def _esc(value: Any) -> str:
    return html.escape(_s(value), quote=True)


def _items(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _clock(value: Any) -> str:
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return "—"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _safe_url(value: Any) -> str:
    value = _s(value)
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password and not any(c.isspace() for c in value):
            return value
    except ValueError:
        pass
    return ""


def _link(label: Any, target: Any) -> str:
    url = _safe_url(target)
    text = _esc(label)
    return f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{text} ↗</a>' if url else text


def _assets(plan: Mapping[str, Any]) -> OrderedDict[str, Mapping[str, Any]]:
    result: OrderedDict[str, Mapping[str, Any]] = OrderedDict()
    for asset in _items(plan.get("assets")):
        if isinstance(asset, Mapping) and _s(asset.get("id")):
            result[_s(asset["id"])] = asset
    return result


def _asset_name(asset_id: Any, assets: Mapping[str, Mapping[str, Any]]) -> str:
    asset = assets.get(_s(asset_id), {})
    sku = _s(asset.get("sku"))
    name = _s(asset.get("name"))
    if sku and name and sku not in name:
        return f"{sku} {name}"
    return name or sku or _s(asset_id)


def _asset_path(asset_id: Any, assets: Mapping[str, Mapping[str, Any]], pictures: Mapping[Any, Any]) -> str:
    aid = _s(asset_id)
    asset = assets.get(aid, {})
    filename = _s(asset.get("file"))
    if not filename or aid not in pictures:
        return ""
    # The package writer places referenced pictures next to 九項成果/.
    return "../參考圖/" + quote(filename, safe="-_.~")


def detail_image(asset, src, label, side=102):
    """Use the same reference window as Word, without changing the source."""
    import base64, io
    from PIL import Image
    left,top,right,bottom=asset["detail_box"]
    image=src if isinstance(src,str) else src[0]
    href=image if isinstance(src,str) else src[1]
    with Image.open(io.BytesIO(base64.b64decode(image.partition(',')[2]))) as im:
        width,height=im.size
    scale=side/max((right-left)*width,(bottom-top)*height)
    ww,hh=scale*width,scale*height
    x=side/2-ww*(left+right)/2
    y=side/2-hh*(top+bottom)/2
    container=f"display:block;overflow:hidden;position:relative;width:{side}px;height:{side}px;border-radius:4px;background:#fff"
    css=f"position:absolute;left:{x:.3f}px;top:{y:.3f}px;width:{ww:.3f}px;height:{hh:.3f}px;max-width:none;border:0;border-radius:0"
    return f'<span style="{container}"><img src="{_esc(href)}" loading="lazy" style="{css}" alt="{_esc(label)}"></span>'

def _thumbs(ids: Sequence[Any], assets: Mapping[str, Mapping[str, Any]], pictures: Mapping[Any, Any]) -> str:
    bits = []
    for aid in ids:
        path = _asset_path(aid, assets, pictures)
        if not path:
            continue
        label = _asset_name(aid, assets)
        if assets[aid].get("detail_box"):
            snippet=detail_image(assets[aid],(pictures[aid],path),label,99)
            bits.append(f'<figure class="thumb"><a href="{_esc(path)}">{snippet}</a><figcaption>{_esc(label)}</figcaption></figure>')
            continue
        bits.append(f'<figure class="thumb"><img src="{_esc(path)}" alt="{_esc(label)}"><figcaption>{_esc(label)}</figcaption></figure>')
    return '<div class="thumbs">' + ''.join(bits) + '</div>' if bits else ''


def _header(plan: Mapping[str, Any], title: str, subtitle: str) -> str:
    brand = _s(plan.get("brand")) or "HM MALL"
    series = _s(plan.get("series"))
    return f'<header><div><p class="brand">{_esc(brand)}　／　{_esc(series)}</p><p class="kicker">{_esc(plan.get("title"))}</p><h1>{_esc(title)}</h1><p class="meta">{_esc(subtitle)}</p></div><a class="back" href="../index.html">返回完整腳本 ↗</a></header>'


def _page(plan: Mapping[str, Any], title: str, subtitle: str, body: str) -> str:
    return '<!doctype html><html lang="zh-Hant-HK"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + _esc(title) + ' · HM MALL</title><style>' + _CSS + _INFO_CSS + '</style></head><body><main>' + _header(plan, title, subtitle) + body + '<footer>HM MALL　系列影片製作資料　只供內部審閱與靈畫交接</footer></main></body></html>'


def _analysis(plan: Mapping[str, Any], pictures: Mapping[Any, Any]) -> str:
    blocks = []
    for item in _items(plan.get("analysis")):
        text = _s(item)
        if not text:
            continue
        if "　" in text:
            key, value = text.split("　", 1)
            blocks.append(f'<div class="pair"><b>{_esc(key)}</b><span>{_esc(value)}</span></div>')
        else:
            blocks.append(f'<p class="card">{_esc(text)}</p>')
    comparison = plan.get("comparison") if isinstance(plan.get("comparison"), Mapping) else {}
    rows = []
    if comparison:
        if comparison.get("checked"):
            rows.append(("查閱日期",_esc(comparison["checked"])))
        rows.extend([
            ("對照產品", _link(comparison.get("other"), comparison.get("url"))),
            ("選擇理由", _esc(comparison.get("selection"))),
            ("比較條件", _esc(comparison.get("conditions"))),
            ("雙方依據", _esc(comparison.get("basis"))),
            ("適用邊界", _esc(comparison.get("limit"))),
        ])
        measures = _items(comparison.get("measurements"))
        if measures:
            rows.append(("量化記錄", '<br>'.join(f'{_esc(m.get("metric"))}：{_esc(m.get("own"))}／{_esc(m.get("other"))}（雙方原始欄目已記錄）' for m in measures if isinstance(m, Mapping))))
        alternatives = _items(comparison.get("alternatives"))
        if alternatives:
            rows.append(("其餘候選", '<br>'.join(_link(a.get("name"), a.get("url")) + '，' + _esc(a.get("reason")) for a in alternatives if isinstance(a, Mapping))))
    sources = _items(plan.get("sources"))
    source_html = ''.join(f'<li>{_link(x.get("name"), x.get("url"))}，{_esc(x.get("scope"))}</li>' for x in sources if isinstance(x, Mapping))
    review = ''.join(f'<li>{_esc(x)}</li>' for x in _items(plan.get("review")) if _s(x))
    body = '<section><h2>產品與選購分析</h2><div class="card">' + ''.join(blocks) + '</div></section>'
    if rows:
        body += '<section><h2>比較依據與選擇理由</h2><div class="card">' + ''.join(f'<div class="pair"><b>{k}</b><span>{v}</span></div>' for k, v in rows) + '</div></section>'
    body += trace_html(plan.get('brief_trace',[]))
    if source_html:
        body += '<section><h2>資料來源</h2><div class="card"><ul class="list">' + source_html + '</ul></div></section>'
    if review:
        body += '<section><h2>製作前核對</h2><div class="card"><ul class="list">' + review + '</ul></div></section>'
    return _page(plan, "01 產品營銷分析", "買家問題、產品價值、競品選擇與限制", body)


def _shot_rows(plan: Mapping[str, Any], assets: Mapping[str, Mapping[str, Any]], pictures: Mapping[Any, Any], mode: str) -> str:
    rows = []
    by_shot = learning_by_shot(plan)
    for index, shot in enumerate(_items(plan.get("shots")), 1):
        if not isinstance(shot, Mapping):
            continue
        aid = _items(shot.get("assets"))
        names = '、'.join(_asset_name(x, assets) for x in aid) or '未指定素材'
        thumbs = _thumbs(aid, assets, pictures)
        title = _s(shot.get("title")) or f"鏡頭 {shot.get('id', index)}"
        info_badges, info_lesson = _info_html(by_shot[shot["id"]])
        head = f'<div class="shot-head"><span class="shot-title">{_esc(shot.get("id") or f"{index:02d}")}　{_esc(title)}</span><span class="time">{_clock(shot.get("start"))}–{_clock(shot.get("end"))}　{_esc(shot.get("section"))}</span></div>'
        if mode == "table":
            rows.append(f'<article class="shot" id="shot-{index}">{head}{info_badges}{info_lesson}{thumbs}<div class="two"><div class="cell"><p class="label">畫面</p><p>{_esc(shot.get("visual"))}</p></div><div class="cell"><p class="label">旁白</p><p>{_esc(shot.get("vo"))}</p></div></div><p class="small" style="margin-top:10px"><b>所需素材</b>　{_esc(names)}</p></article>')
        else:
            key = "image_prompt" if mode == "image" else "video_prompt"
            rows.append(f'<article class="shot" id="shot-{index}">{head}{info_badges}{info_lesson}{thumbs}<p class="small"><b>素材</b>　{_esc(names)}</p><p style="white-space:pre-wrap;margin-top:8px">{_esc(shot.get(key))}</p></article>')
    return ''.join(rows)


def _storyboard(plan: Mapping[str, Any], assets: Mapping[str, Mapping[str, Any]], pictures: Mapping[Any, Any]) -> str:
    points = learning_by_shot(plan)
    links = "".join(
        f'<a href="#shot-{i}"><time>{_esc(_clock(point["at"]))}</time><span>鏡 {_esc(sid)}</span><b>{_esc(point["topic"])}</b></a>'
        for i, (sid, group) in enumerate(points.items(), 1) for point in group)
    index_html = '<section class="info-index"><h3>infoAI 知識點索引</h3>' + links + '</section>' if links else ''
    body = index_html + '<section>' + _shot_rows(plan, assets, pictures, "table") + '</section>'
    return _page(plan, "03 逐鏡分鏡表", f'{len(_items(plan.get("shots")))} 鏡　／　{_s(plan.get("language"))}　／　計劃 200 秒', body)


def _prompt_text(plan: Mapping[str, Any], assets: Mapping[str, Mapping[str, Any]], key: str, heading: str) -> str:
    lines = [f"{_s(plan.get('brand'))}｜{heading}", ""]
    for index, shot in enumerate(_items(plan.get("shots")), 1):
        if not isinstance(shot, Mapping):
            continue
        names = '、'.join(_asset_name(x, assets) for x in _items(shot.get("assets"))) or '未指定素材'
        paths = [_s(assets.get(aid,{}).get("file")) for aid in _items(shot.get("assets"))]
        paths = [f for f in paths if f]
        if paths:
            names+="\n參考圖　"+"、".join(paths)
        sid=_s(shot.get("id")) or f"{index:02d}"
        lines.extend([f"{sid}　{_s(shot.get('title')) or '鏡頭 '+str(shot.get('id', index))}　{_clock(shot.get('start'))}–{_clock(shot.get('end'))}", f"素材　{names}", _s(shot.get(key)), ""])
    return '\n'.join(lines).rstrip() + '\n'


def _materials(plan, assets, pictures):
    positions = {aid: [] for aid in assets}
    for i,shot in enumerate(plan.get("shots",[]),1):
        for aid in shot["assets"]:
            if aid in positions:
                positions[aid].append(_s(shot.get("id")) or f"{i:02d}")
    pictured, shoot = [], []
    for aid, asset in assets.items():
        filename = _s(asset.get("file"))
        href = _asset_path(aid,assets,pictures)
        ref = _link('查閱來源',asset.get('url')) if asset.get('url') else ''
        label = _esc(_asset_name(aid,assets))
        detail = f'<h3>{label}</h3><p>{_esc(asset.get("need"))}</p><p class="small">鏡號　{_esc("、".join(positions[aid]) or "備用")}</p>'
        if href:
            photo = f'<a class="sample" href="{_esc(href)}"><img src="{_esc(href)}" alt="{label}"></a>'
            go = f'<p class="small"><a href="{_esc(href)}">{_esc(filename)}</a>　{ref}</p>'
            pictured.append(f'<article class="mat">{photo}<div>{detail}{go}</div></article>')
        else:
            status = asset_action(asset,plan.get('comparison',{}))
            shoot.append(f'<article class="mat notes"><div><span class="label">{status}</span>{detail}{ref}</div></article>')
    body='<p class="status">原圖供辨認款式。請按企業及品牌授權範圍使用，未獲准的圖片不可直接放入商品頁影片。</p>'
    for title, group in [('待準備的素材',shoot),('圖片與使用位置',pictured)]:
        if group:body+=f'<section><h2>{title}</h2><div class="grid">{"".join(group)}</div></section>'
    return _page(plan,'07 素材需求清單',f'{len(assets)} 項素材　／　{len(pictured)} 張參考圖　／　{len(shoot)} 項另備',body)


def _audit(plan, audit, assets):
    review = _items(plan.get('review'))
    automatic = ''.join(f'<li>{_esc(x)}</li>' for x in audit if _s(x) and x not in review)
    manual = ''.join(f'<li>{_esc(x)}</li>' for x in review if _s(x))
    fact = ''.join(f'<li><b>{_esc(x.get("topic"))}</b>　{_esc(x.get("decision"))}<br><span class="small">依據　{_esc(x.get("source"))}</span></li>' for x in _items(plan.get("fact_checks")) if isinstance(x,Mapping))
    per=[]
    head=['鏡號與時間','原表位置與依據','字量／秒','試讀','自動提示']
    for i,s in enumerate(_items(plan.get('shots')),1):
        tag=_s(s.get('id')) or f'{i:02d}'
        length=s['end']-s['start']
        density=voice_density(s["vo"],length,plan.get("language",""))
        notes=[n.split(" ",2)[-1] for n in audit if n.startswith('鏡 '+tag+' ')]
        secs=s.get('read_seconds')
        read=f'{secs:g} 秒' if secs is not None else '未實讀'
        risk='　'.join(notes) or '無預警'
        ev='<br><span class="small">'+_esc(s.get('evidence'))+'</span>' if s.get("evidence") else ''
        cells=[f'<b>{_esc(tag)}　{_esc(s.get("title"))}</b><br>{_clock(s["start"])}–{_clock(s["end"])}',
               _esc('、'.join(s['refs']))+ev, (f'{density:.1f}' if density is not None else '未評估'),read,
               '<span class="'+('warning' if notes else 'ok')+'">'+_esc(risk)+'</span>']
        per.append('<tr>'+''.join(f'<td data-label="{k}">{cell}</td>' for k,cell in zip(head,cells))+'</tr>')
    table='<div class="table-wrap"><table class="matrix"><thead><tr>'+''.join('<th>'+k+'</th>' for k in head)+'</tr></thead><tbody>'+''.join(per)+'</tbody></table></div>'
    body='<section><h2>自動檢查結果</h2><div class="card"><ul class="list">'+automatic+'</ul></div></section>'
    from infoai import TASKS
    scope_names={'general':'行業通識','product':'本方資料','observation':'可見觀察','comparison':'外部比較'}
    refnames={x['url']:x['name'] for x in plan.get('sources',[])}
    refnames[plan['comparison']['url']]=plan['comparison']['other']
    lines=[]
    for shot in plan['shots']:
        for item in shot.get('info',[]):
            scope=scope_names[item['scope']]
            task='、'.join(TASKS[k] for k in item['tasks'])
            label=(_clock(item['at'])+'　'+item['topic']) if 'at' in item else task
            refs='、'.join(_link(refnames[v], v) if v in refnames else _esc(v) for v in item['sources'])
            heading=f"鏡 {shot['id']}　{scope}　{label}"
            lines.append('<li><b>'+_esc(heading)+'</b><br>旁白　'+_esc(item['quote'])+
                         '<br>畫面　'+_esc(item['show'])+'<br><span class="small">依據　'+refs+'</span></li>')
    if lines:
        body+='<section><h2>知識與內容依據</h2><div class="card"><ol class="list fact">'+''.join(lines)+'</ol></div></section>'
    body+=trace_html(plan.get('brief_trace',[]))
    if fact:
        body+='<section><h2>事實複核記錄</h2><div class="card"><ul class="list fact">'+fact+'</ul></div></section>'
    if manual:
        body+='<section><h2>製作前人工核對</h2><div class="card"><ul class="list">'+manual+'</ul></div></section>'
    body+='<section><h2>逐鏡核對</h2><p class="small">中文以漢字及連續英數字組估算，每秒超過 4.2 個單位會提示試讀。其他語言不套用中文門檻，均須自然試讀。</p>'+table+'</section>'
    return _page(plan,"09 自動質量審核","時間與引用檢查、證據範圍及試讀狀態",body)


def render_items(plan: Mapping[str, Any], audit: Sequence[Any] | None = None, pictures: Mapping[Any, Any] | None = None) -> dict[str, str]:
    """Return the six requested artifacts as filename-to-UTF8-text mappings."""
    if not isinstance(plan, Mapping):
        raise TypeError("plan must be a mapping")
    assets = _assets(plan)
    audit_items = _items(audit)
    picture_map = pictures if isinstance(pictures, Mapping) else {}
    result = {
        FILES[0]: _analysis(plan, picture_map),
        FILES[1]: _storyboard(plan, assets, picture_map),
        FILES[2]: _prompt_text(plan, assets, "image_prompt", "圖片提示詞"),
        FILES[3]: _prompt_text(plan, assets, "video_prompt", "影片提示詞"),
        FILES[4]: _materials(plan, assets, picture_map),
        FILES[5]: _audit(plan, audit_items, assets),
    }
    if set(result) != set(FILES):
        raise AssertionError("unexpected item artifact names")
    return result


__all__ = ["FILES", "render_items"]
