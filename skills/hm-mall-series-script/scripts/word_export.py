"""Create a mobile-friendly, editable Word handoff from a series plan.

The exporter intentionally stops at a Word document.  It does not generate or
upload media.  ``pictures`` has the same shape as ``package.py``'s internal
picture map: ``asset_id -> data:image/...;base64,...``.  Images that are absent
from the map are represented by a compact text placeholder so a script can be
exported from a workbook before all photography is available.

The public entry point is :func:`render_word`, which returns DOCX bytes and is
therefore convenient for callers that already write the other package files.
"""

from __future__ import annotations
from infoai import learning_by_shot
from needs import asset_action

import base64
import binascii
import io
import re
from collections import OrderedDict
from typing import Any, Mapping, Optional, Sequence

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Pt, RGBColor


__all__ = ["render_word"]


# The document is intended to be read on a phone and forwarded through WeChat.
# Points are used instead of a device-specific pixel width so Word and LibreOffice
# agree on the page geometry.
_PAGE_WIDTH = Pt(390)
_PAGE_HEIGHT = Pt(660)
_MARGIN_X = Pt(24)
_MARGIN_TOP = Pt(24)
_MARGIN_BOTTOM = Pt(33)
_CONTENT_WIDTH = Pt(342)

_COLORS = ("21577A", "155C50", "91572D")
_INK = "162F41"
_MUTED = "486070"
_PAPER = "F3F6F5"
_LINE = "C3D1D5"


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _format_time(seconds: Any) -> str:
    try:
        seconds_i = int(seconds)
    except (TypeError, ValueError):
        return ""
    return f"{seconds_i // 60:02d}:{seconds_i % 60:02d}"


def _set_run_font(run_or_style: Any, size: float = 12, color: str = _INK,
                  bold: bool = False) -> None:
    """Apply a CJK-capable font without inheriting theme-specific glyphs."""

    run_or_style.font.name = "Arial"
    run_or_style.font.size = Pt(size)
    run_or_style.font.bold = bold
    run_or_style.font.color.rgb = RGBColor.from_string(color)
    props = run_or_style._element.get_or_add_rPr()
    fonts = props.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        props.insert(0, fonts)
    for key in list(fonts.attrib):
        if "theme" in key.lower():
            del fonts.attrib[key]
    fonts.set(qn("w:ascii"), "Arial")
    fonts.set(qn("w:hAnsi"), "Arial")
    fonts.set(qn("w:eastAsia"), "Heiti TC")
    # Reusing the style can otherwise retain a language inherited from Normal.
    lang = props.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        props.append(lang)
    lang.set(qn("w:eastAsia"), "zh-HK")


def _style(doc: Document, name: str, size: float, bold: bool,
           color: str, line: float, after: float = 0,
           before: float = 0) -> Any:
    try:
        style = doc.styles[name]
    except KeyError:
        style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    _set_run_font(style, size, color, bold)
    fmt = style.paragraph_format
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    fmt.line_spacing = Pt(line)
    fmt.widow_control = False
    fmt.keep_together = False
    for border in list(style.element.xpath("./w:pPr/w:pBdr")):
        border.getparent().remove(border)
    return style


def _add_text(paragraph: Any, value: Any, color: Optional[str] = None,
              bold: Optional[bool] = None) -> Any:
    run = paragraph.add_run(_safe_text(value))
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold
    return run


def _add_tab(paragraph: Any) -> Any:
    """Insert a native Word tab run (tabs must not pass through strip())."""

    run = paragraph.add_run()
    run.add_tab()
    return run


def _paragraph(doc: Document, value: Any = "", style: str = "BodyHK",
               color: Optional[str] = None, page_break: bool = False) -> Any:
    paragraph = doc.add_paragraph(style=style)
    _add_text(paragraph, value, color)
    if page_break:
        paragraph.paragraph_format.page_break_before = True
    return paragraph


def _bookmark(paragraph: Any, bookmark_id: int, name: str) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    paragraph._p.insert(1, start)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.append(end)


def _hyperlink(paragraph: Any, text: str, target: Any,
               color: str = _COLORS[0]) -> None:
    """Add an internal bookmark or a safe external hyperlink."""

    label = _safe_text(text)
    if not label:
        return
    link = OxmlElement("w:hyperlink")
    target_text = _safe_text(target)
    if target_text.startswith("#"):
        link.set(qn("w:anchor"), target_text[1:])
    elif re.match(r"^https?://[^\s]+$", target_text, flags=re.I):
        link.set(qn("r:id"), paragraph.part.relate_to(target_text, RT.HYPERLINK, is_external=True))
    else:
        _add_text(paragraph, label, color)
        return
    run = paragraph.add_run(label)
    run.font.color.rgb = RGBColor.from_string(color)
    run.font.underline = False
    link.append(run._r)
    paragraph._p.append(link)


def _rule(paragraph: Any, color: str = _LINE) -> None:
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("val", "single"), ("sz", "6"), ("space", "3"),
                       ("color", color)):
        bottom.set(qn("w:" + key), value)
    borders.append(bottom)
    paragraph._p.get_or_add_pPr().append(borders)


def _right(paragraph: Any, value: str) -> None:
    paragraph.paragraph_format.tab_stops.add_tab_stop(_CONTENT_WIDTH, WD_TAB_ALIGNMENT.RIGHT)
    _add_tab(paragraph)
    _add_text(paragraph, value)


def _label(doc: Document, value: str, color: str = _COLORS[0]) -> Any:
    return _paragraph(doc, value, "Heading 2", color)


def _data_uri_to_bytes(value: Any) -> tuple[Optional[bytes], Optional[str]]:
    """Decode a package.py data URI, returning bytes and the declared MIME."""

    if isinstance(value, (bytes, bytearray)):
        return bytes(value), None
    text = _safe_text(value)
    match = re.match(r"^data:([^;,\s]+)?;base64,([A-Za-z0-9+/=\s]+)$", text,
                     flags=re.I)
    if not match:
        return None, None
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", match.group(2)), validate=True)
    except (binascii.Error, ValueError):
        return None, None
    return raw, (match.group(1) or "application/octet-stream").lower()


def _image_stream(value: Any) -> Optional[io.BytesIO]:
    """Return a Word-compatible image stream, converting WebP when possible."""

    raw, mime = _data_uri_to_bytes(value)
    if not raw:
        return None
    # Some valid JPEGs have neither JFIF nor Exif headers. Word can
    # embed a lossless PNG copy while the asset directory keeps the source.
    from docx.image.image import Image as WordImage
    from docx.image.exceptions import UnrecognizedImageError
    try:
        WordImage.from_blob(raw)
        return io.BytesIO(raw)
    except (UnrecognizedImageError,ValueError,KeyError):
        from PIL import Image
        try:
            with Image.open(io.BytesIO(raw)) as original:
                converted=io.BytesIO()
                original.convert("RGBA" if (original.mode in ("RGBA","LA") or "transparency" in original.info) else "RGB").save(converted,format="PNG")
                converted.seek(0)
                return converted
        except OSError as exc:
            raise ValueError("Word 無法解碼指定的圖片，請核對檔案格式。") from exc


def _add_picture_bounded(run: Any, stream: io.BytesIO, max_width: float, margins: Sequence[float], box=None) -> Any:
    """Insert an image with a bounded portrait height while preserving ratio."""

    x, y = margins
    left,top,right,bottom=box or (x,y,1-x,1-y)
    width_pt = float(max_width)
    height_pt = width_pt
    try:
        from PIL import Image
        stream.seek(0)
        with Image.open(stream) as image:
            source_width, source_height = image.size
        if source_width and source_height:
            height_pt = width_pt * source_height * (bottom-top) / (source_width * (right-left)) if box else width_pt * source_height * (1-2*y) / (source_width * (1-2*x))
            if height_pt > 135:
                width_pt *= 135 / height_pt
                height_pt = 135
    except Exception:
        # Word can still read the stream when Pillow is unavailable.  The
        # width-only fallback preserves the behaviour of python-docx.
        stream.seek(0)
        return run.add_picture(stream, width=Pt(int(width_pt)))
    stream.seek(0)
    shape=run.add_picture(stream, width=Pt(max(1,width_pt)),height=Pt(max(1,height_pt)))
    if x or y or box:
        # Native Word layout only. The embedded photo retains the original pixels.
        fill=shape._inline.graphic.graphicData.pic.blipFill
        rect=OxmlElement("a:srcRect")
        for side,value in (("l",left),("r",1-right),("t",top),("b",1-bottom)):
            rect.set(side,str(round(value*100000)))
        fill.insert(1,rect)
    return shape


def _image_caption(asset: Mapping[str, Any], plan: Mapping[str, Any]) -> str:
    sku = _safe_text(asset.get("sku"))
    name = _safe_text(asset.get("name"))
    if sku and name and sku not in name:
        return sku+"  "+name
    return name or sku or "參考素材" 


def _is_image_asset(asset: Mapping[str, Any], pictures: Mapping[str, Any]) -> bool:
    """Only product/reference images belong in the visual grid.

    Props such as food, lighting, hands or a camera setup can be required for
    filming without being image files.  They stay in the text inventory and do
    not receive a misleading missing-image card.
    """

    return bool(_safe_text(asset.get("file")) or _safe_text(asset.get("mime")) or
                _safe_text(asset.get("type")).lower() in {"image", "photo", "reference"} or
                _safe_text(asset.get("id")) in pictures)


def _table(doc: Document, rows: int, cols: int) -> Any:
    table = doc.add_table(rows=rows, cols=cols)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    width = Pt(int(342 / cols))
    for column in table.columns:
        column.width = width
    for row in table.rows:
        for cell in row.cells:
            cell.width = width
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    margins = OxmlElement("w:tblCellMar")
    for key, value in (("top", 20), ("bottom", 20), ("left", 30), ("right", 30)):
        item = OxmlElement("w:" + key)
        item.set(qn("w:w"), str(value))
        item.set(qn("w:type"), "dxa")
        margins.append(item)
    table._tbl.tblPr.append(margins)
    return table


def _add_asset_group(doc: Document, asset_ids: Sequence[Any], asset_map: Mapping[str, Mapping[str, Any]],
                     pictures: Mapping[str, Any], plan: Mapping[str, Any], width: float = 126,
                     captions: bool = True) -> None:
    ids = [str(item) for item in asset_ids
           if _safe_text(item) and str(item) in asset_map and
           _is_image_asset(asset_map[str(item)], pictures)]
    if not ids:
        return
    table = _table(doc, 2 if captions else 1, len(ids))
    cell_width = min(width, 342 / max(1, len(ids)) - 8)
    comparison = plan.get("comparison") if isinstance(plan.get("comparison"), Mapping) else {}
    comparison_asset = _safe_text(comparison.get("asset"))
    widths=[asset_map[item].get("width_mm") for item in ids]
    largest=max(widths) if all(widths) else None
    for index, asset_id in enumerate(ids):
        cell = table.cell(0, index)
        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.line_spacing = 1.0
        stream = _image_stream(pictures.get(asset_id)) if isinstance(pictures, Mapping) else None
        if stream is not None:
            run = paragraph.add_run()
            margins = asset_map[asset_id].get("display_margin",(0,0))
            relative = widths[index]/largest if largest else 1
            space = min(225,342/len(ids)-10) if any(margins) else cell_width
            inline = _add_picture_bounded(run, stream, space*relative, margins, asset_map[asset_id].get("detail_box"))
            inline._inline.docPr.set("descr", _image_caption(asset_map[asset_id], plan))
        else:
            _add_text(paragraph, "未提供圖片", _MUTED)
        if captions:
            caption = table.cell(1, index).paragraphs[0]
            caption.style = "CaptionSmall"
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            asset = asset_map[asset_id]
            label = _image_caption(asset, plan)
            if len(ids)>=4: label=label.replace("  ","\n",1)
            url = _safe_text(comparison.get("url")) if comparison_asset and asset_id == comparison_asset else ""
            if url:
                _hyperlink(caption, label, url)
            else:
                _add_text(caption, label)


def _coverage_text(plan: Mapping[str, Any]) -> str:
    coverage = _as_list(plan.get("coverage"))
    if not coverage:
        return ""
    return f"涵蓋 {len(coverage)} 款"


def _plan_sections(shots: Sequence[Mapping[str, Any]]) -> list[tuple[str, list[Mapping[str, Any]]]]:
    sections: "OrderedDict[str, list[Mapping[str, Any]]]" = OrderedDict()
    for shot in shots:
        section = _safe_text(shot.get("section")) or "腳本"
        sections.setdefault(section, []).append(shot)
    return list(sections.items())




def _append_key_value(doc: Document, heading: str, value: Any, color: str = _COLORS[1]) -> None:
    text = _safe_text(value)
    if not text:
        return
    _label(doc, heading, color)
    _paragraph(doc, text, "BodyHK")


def _append_list(doc: Document, values: Any, color: str = _COLORS[1]) -> None:
    for value in _as_list(values):
        text = _safe_text(value)
        if text:
            _paragraph(doc, text, "BodyHK")


def _set_document_styles(doc: Document) -> None:
    _style(doc, "Normal", 12.5, False, _INK, 18)
    _style(doc, "Title", 24, True, _INK, 34, 10, 5)
    _style(doc, "Heading 1", 18, True, _INK, 26, 6, 4)
    _style(doc, "Heading 2", 11.5, True, _COLORS[0], 17, 1, 8)
    _style(doc, "Voice", 15, True, _INK, 22, 2, 1)
    _style(doc, "Head", 11, True, _MUTED, 18, 4)
    _style(doc, "CaptionSmall", 10, False, _MUTED, 14, 0, 2)
    _style(doc, "Guide", 13, True, _INK, 21, 3, 3)
    _style(doc, "BodyHK", 12.5, False, _INK, 18.5, 3)
    _style(doc, "Action", 13.3, False, _INK, 19.5, 1)
    _style(doc, "End", 9.5, False, _MUTED, 13)
    _style(doc, "Ref", 11.5, False, _INK, 16, 1)


def render_word(plan: Mapping[str, Any], audit: Any = None,
                pictures: Optional[Mapping[str, Any]] = None) -> bytes:
    """Render a reusable editable DOCX handoff and return its bytes.

    ``plan`` is the same JSON object passed to ``package.py``.  It may have any
    number of shots and any section names.  ``audit`` can be a list of strings,
    and is normally the result returned by ``package.review``.  The exporter
    accepts missing pictures and produces a readable text-only document.
    """

    if not isinstance(plan, Mapping):
        raise TypeError("plan must be a mapping")
    shots = [shot for shot in _as_list(plan.get("shots")) if isinstance(shot, Mapping)]
    pictures = pictures if isinstance(pictures, Mapping) else {}
    asset_map: dict[str, Mapping[str, Any]] = {
        _safe_text(item.get("id")): item
        for item in _as_list(plan.get("assets"))
        if isinstance(item, Mapping) and _safe_text(item.get("id"))
    }
    sections = _plan_sections(shots)
    title = _safe_text(plan.get("title")) or _safe_text(plan.get("series")) or "商品系列影片腳本"
    brand = _safe_text(plan.get("brand"))
    series = _safe_text(plan.get("series"))
    language = _safe_text(plan.get("language"))
    duration = shots[-1].get('end') if shots else plan.get('duration_seconds')
    duration_label = _format_time(duration) if duration is not None else ""

    doc = Document()
    section = doc.sections[0]
    section.page_width = _PAGE_WIDTH
    section.page_height = _PAGE_HEIGHT
    section.left_margin = section.right_margin = _MARGIN_X
    section.top_margin = _MARGIN_TOP
    section.bottom_margin = _MARGIN_BOTTOM
    section.header_distance = Pt(8)
    section.footer_distance = Pt(12)
    _set_document_styles(doc)

    footer = section.footer.paragraphs[0]
    footer.style = "End"
    footer_label = series or brand
    _hyperlink(footer, footer_label or "封面", "#cover", _MUTED)
    footer.paragraph_format.tab_stops.add_tab_stop(_CONTENT_WIDTH, WD_TAB_ALIGNMENT.RIGHT)
    _add_tab(footer)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)

    # Cover and linked chapter index.
    head = _paragraph(doc, brand or "商品系列", "Head", _INK)
    _right(head, "製作資料")
    _rule(head)
    _bookmark(head, 0, "cover")
    _paragraph(doc, title, "Title")
    meta = "　".join(item for item in (series, language, f"{len(shots)} 鏡" if shots else "") if item)
    if duration_label:
        meta += ("　" if meta else "") + duration_label
    if meta:
        _paragraph(doc, meta, "Guide", _COLORS[1])
    intro = _safe_text(plan.get("intro"))
    if intro:
        _paragraph(doc, intro, "BodyHK", _MUTED)

    learning=learning_by_shot({'shots':shots})

    # Show two actual product/reference images on the cover.  Shooting props
    # stay in the shot text and are not presented as missing product images.
    lead_ids: list[str] = []
    for shot in shots:
        for item in _as_list(shot.get("assets")):
            item_id = _safe_text(item)
            if (item_id in asset_map and item_id not in lead_ids and
                    _is_image_asset(asset_map[item_id], pictures)):
                lead_ids.append(item_id)
            if len(lead_ids) >= 2:
                break
        if len(lead_ids) >= 2:
            break
    if plan.get("cover_assets"):
        picks=[k for k in plan["cover_assets"] if k in pictures and k in asset_map]
        if picks: lead_ids=picks
    if not pictures and any(a.get("kind")=="screen" for a in asset_map.values()):
        _paragraph(doc,"錄屏腳本　畫面按產品實際版本錄製","Guide",_COLORS[1])
    if lead_ids:
        _add_asset_group(doc, lead_ids, asset_map, pictures, plan, width=145, captions=False)

    if sections:
        _label(doc, "分段目錄", _MUTED)
        global_section_offset = 0
        for index, (section_name, section_shots) in enumerate(sections):
            first_id = _safe_text(section_shots[0].get("id"))
            bookmark_name = f"shot_{global_section_offset}_" + re.sub(r"[^A-Za-z0-9_]", "_", first_id or str(index))
            paragraph = doc.add_paragraph(style="Guide")
            _hyperlink(paragraph, f"{index + 1:02d}　{section_name}", "#" + bookmark_name,
                       _COLORS[index % len(_COLORS)])
            start = section_shots[0].get("start")
            end = section_shots[-1].get("end")
            _right(paragraph, f"{_format_time(start)} – {_format_time(end)}")
            global_section_offset += len(section_shots)

    # Keep the review material reachable from the first page when the DOCX is
    # forwarded as a single WeChat attachment.
    index_targets: list[tuple[str, str]] = []
    if plan.get("analysis") or plan.get("comparison"):
        index_targets.append(("產品分析與比較", "#analysis"))
    if audit or plan.get("review") or plan.get("sources"):
        index_targets.append(("腳本檢查與來源", "#checks"))
    if asset_map:
        index_targets.append(("素材清單", "#assets"))
    if index_targets:
        _label(doc, "製作資料索引", _MUTED)
        for index_label, target in index_targets:
            paragraph = doc.add_paragraph(style="Guide")
            _hyperlink(paragraph, index_label, target, _COLORS[0])

    if any(learning.values()):
        _paragraph(doc, "infoAI 知識點時間表", "Heading 1", _COLORS[1], page_break=True)
        for index, (sid, items) in enumerate(learning.items()):
            for pt in items:
                p=doc.add_paragraph(style='Guide')
                target=f"shot_{index}_"+re.sub(r"[^A-Za-z0-9_]","_",sid)
                _hyperlink(p,f"{_format_time(pt['at'])}　鏡 {sid}　{pt['topic']}",'#'+target,_COLORS[0])
                _paragraph(doc,pt['lesson'],'BodyHK',_MUTED)

    # Add each shot as a page-level unit.  A new page makes a Word document
    # readable when forwarded on a phone and keeps one shot easy to reference.
    bookmark_number = 10
    shot_index = 0
    for section_index, (section_name, section_shots) in enumerate(sections):
        color = _COLORS[section_index % len(_COLORS)]
        for shot in section_shots:
            shot_index += 1
            shot_id = _safe_text(shot.get("id")) or str(shot_index)
            bookmark_name = f"shot_{shot_index - 1}_" + re.sub(r"[^A-Za-z0-9_]", "_", shot_id)
            header = _paragraph(doc, f"{section_name}    /    {shot.get('end', 0) - shot.get('start', 0)} 秒",
                                "Head", color, page_break=True)
            _right(header, f"{_format_time(shot.get('start'))} – {_format_time(shot.get('end'))}")
            _rule(header)
            heading = _paragraph(doc, f"{shot_id}   {_safe_text(shot.get('title')) or '分鏡 ' + shot_id}", "Heading 1")
            _bookmark(heading, bookmark_number, bookmark_name)
            bookmark_number += 1
            info_items = learning[shot_id]
            for info in info_items:
                label = f"infoAI 知識點 {info['number']:02d}　{_format_time(info['at'])}　{info['topic']}"
                _paragraph(doc, label, "Guide", color)

            shot_assets = [str(value) for value in _as_list(shot.get("assets")) if str(value) in asset_map]
            _add_asset_group(doc, shot_assets, asset_map, pictures, plan, width=136)
            if shot.get("role_line"):
                _paragraph(doc, shot["role_line"], "CaptionSmall", color)
            _label(doc, "旁白", color)
            _paragraph(doc, shot.get("vo"), "Voice")
            _label(doc, "畫面", color)
            _paragraph(doc, shot.get("visual"), "Action")
            _label(doc, "圖片提示詞", color)
            _paragraph(doc, shot.get("image_prompt"), "BodyHK")
            _label(doc, "影片提示詞", color)
            _paragraph(doc, shot.get("video_prompt"), "BodyHK")

    # Analysis and comparison are separate from the audit page so a long audit
    # cannot split the commercial reasoning in the middle of a section.
    if plan.get("analysis") or plan.get("comparison"):
        head = _paragraph(doc, "產品分析與比較", "Heading 1", page_break=True)
        _bookmark(head, 1001, "analysis")
        for item in _as_list(plan.get("analysis")):
            text = _safe_text(item)
            if not text:
                continue
            if "　" in text:
                key, value = text.split("　", 1)
                _append_key_value(doc, key, value)
            else:
                _paragraph(doc, text, "BodyHK")
        comparison = plan.get("comparison")
        if isinstance(comparison, Mapping):
            other = _safe_text(comparison.get("other"))
            if other:
                _label(doc, "對照產品", _COLORS[1])
                paragraph = doc.add_paragraph(style="BodyHK")
                url = _safe_text(comparison.get("url"))
                if url:
                    _hyperlink(paragraph, other, url)
                else:
                    _add_text(paragraph, other)
            for key, label in (("basis", "比較依據"), ("limit", "適用範圍"),
                               ("selection", "選擇理由"), ("conditions", "比較條件")):
                if _safe_text(comparison.get(key)):
                    _append_key_value(doc, label, comparison[key])

    checks = []
    seen_checks = set()
    for item in _as_list(audit) + _as_list(plan.get("review")):
        check_text = _safe_text(item)
        if check_text and check_text not in seen_checks:
            seen_checks.add(check_text)
            checks.append(check_text)
    sources = _as_list(plan.get("sources"))
    if checks or sources:
        head = _paragraph(doc, "腳本檢查與來源", "Heading 1", page_break=True)
        _bookmark(head, 1002, "checks")
        if checks:
            _label(doc, "檢查結果", _COLORS[1])
            _append_list(doc, checks)
        if sources:
            _label(doc, "參考來源", _COLORS[1])
            for source in sources:
                if isinstance(source, Mapping):
                    source_name = _safe_text(source.get("name")) or _safe_text(source.get("title")) or "參考來源"
                    source_url = _safe_text(source.get("url"))
                    scope = _safe_text(source.get("scope"))
                    paragraph = doc.add_paragraph(style="BodyHK")
                    if source_url:
                        _hyperlink(paragraph, source_name, source_url)
                    else:
                        _add_text(paragraph, source_name)
                    if scope:
                        _add_text(paragraph, "。"+scope, _MUTED)
                else:
                    _paragraph(doc, source, "BodyHK")

    if asset_map:
        head = _paragraph(doc, "素材清單", "Heading 1", page_break=True)
        _bookmark(head, 1003, "assets")
        _paragraph(doc, "按實際用途核對圖片、拍攝安排和素材使用權。", "BodyHK", _MUTED)
        groups: "OrderedDict[str, list[tuple[str, Mapping[str, Any]]]]" = OrderedDict()
        for asset_id, asset in asset_map.items():
            need = _safe_text(asset.get("need")) or "其他素材"
            groups.setdefault(need, []).append((asset_id, asset))
        for need, entries in groups.items():
            _label(doc, need, _COLORS[1])
            for asset_id, asset in entries:
                label = _image_caption(asset, plan)
                status=asset_action(asset,plan.get("comparison",{}))
                _paragraph(doc, f"{label}　{status}", "CaptionSmall", _INK)

    doc.core_properties.title = title
    doc.core_properties.subject = series or title
    doc.core_properties.author = "HM MALL"
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()

