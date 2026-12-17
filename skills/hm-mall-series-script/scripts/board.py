#!/usr/bin/env python3
"""Render an exported storyboard plus art-direction layout into offline HTML."""
import argparse
import base64
import json
import math
import re
import xml.etree.ElementTree as ET
import struct
import sys
from pathlib import Path


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def read_json(path):
    def pairs(items):
        obj = {}
        for key, value in items:
            require(key not in obj, f'{path.name}: JSON 重複欄位 {key}')
            obj[key] = value
        return obj
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=pairs)


def string(value, where):
    require(isinstance(value, str) and value.strip(), f'{where} 須為非空文字')
    return value


def box_value(box, where):
    require(isinstance(box, list) and len(box) == 4, f'{where} 須為 [左,上,右,下]')
    require(all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1 for v in box), f'{where} 須為 0–1 有限數值')
    x, y, r, b = box
    require(r-x >= .01 and b-y >= .01, f'{where} 取景寬高須至少為原圖的 1%，不可倒置或空白')
    return box


def image_size(raw):
    if raw.startswith(b'\x89PNG\r\n\x1a\n') and len(raw) >= 24:
        return 'image/png', *struct.unpack('>II', raw[16:24])
    if raw[:2] == b'\xff\xd8':
        pos = 2
        while pos < len(raw):
            if raw[pos] != 255:
                pos += 1
                continue
            while pos < len(raw) and raw[pos] == 255:
                pos += 1
            if pos >= len(raw):
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xd8, 0xd9) or 0xd0 <= marker <= 0xd7 or marker == 1:
                continue
            if pos+2 > len(raw):
                break
            length = int.from_bytes(raw[pos:pos+2], 'big')
            require(length >= 2 and pos+length <= len(raw), 'JPEG 結構損壞')
            if marker in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
                height, width = struct.unpack('>HH', raw[pos+3:pos+7])
                return 'image/jpeg', width, height
            pos += length
    if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        kind = raw[12:16]
        if kind == b'VP8X' and len(raw) >= 30:
            return 'image/webp', 1+int.from_bytes(raw[24:27], 'little'), 1+int.from_bytes(raw[27:30], 'little')
        if kind == b'VP8 ' and len(raw) >= 30 and raw[23:26] == b'\x9d\x01\x2a':
            w, h = struct.unpack('<HH', raw[26:30])
            return 'image/webp', w & 0x3fff, h & 0x3fff
        if kind == b'VP8L' and len(raw) >= 25 and raw[20] == 0x2f:
            bits = int.from_bytes(raw[21:25], 'little')
            return 'image/webp', (bits & 0x3fff)+1, ((bits >> 14) & 0x3fff)+1
    raise Invalid('圖片不是可辨識的 PNG、JPEG 或 WebP')


PORTRAIT_MIME = {
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
}


def portrait_root(value):
    """Resolve the separate per-film portrait directory without following links."""
    require(value is not None, 'presenter 模式需要 --portraits <本片人物圖目錄>')
    try:
        raw = Path(value)
    except (TypeError, ValueError) as exc:
        raise Invalid('--portraits 必須是人物圖目錄') from exc
    require(not raw.is_symlink(), '--portraits 不可為符號鏈接目錄')
    try:
        root = raw.resolve(strict=False)
    except OSError as exc:
        raise Invalid(f'--portraits 目錄無法讀取：{exc}') from exc
    require(root.is_dir(), f'--portraits 人物圖目錄缺失或不可讀：{raw}')
    return root


def portrait_filename(value, where):
    """Accept one plain image filename, never a relative path."""
    filename = string(value, where)
    require(filename == filename.strip(), f'{where} 不可有前後空白')
    require('\x00' not in filename and '/' not in filename and '\\' not in filename,
            f'{where} 只可為單個 PNG/JPG/WebP 檔名，不可包含目錄')
    require(filename not in ('.', '..') and not Path(filename).is_absolute(),
            f'{where} 只可為單個 PNG/JPG/WebP 檔名')
    require(Path(filename).suffix.lower() in PORTRAIT_MIME,
            f'{where} 只接受 PNG、JPG 或 WebP 檔名')
    return filename


def read_portrait(path, where, filename):
    """Read and genuinely decode one static portrait before embedding it."""
    require(not path.is_symlink(), f'{where} 不接受符號鏈接檔案')
    require(path.is_file(), f'{where} 圖片缺失：{filename}')
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise Invalid(f'{where} 圖片無法讀取：{exc}') from exc
    try:
        mime, width, height = image_size(raw)
    except (Invalid, struct.error, ValueError) as exc:
        raise Invalid(f'{where} 圖片無法真實解碼或格式不支援：{exc}') from exc
    require(width > 0 and height > 0, f'{where} 圖片尺寸無效')
    require(mime == PORTRAIT_MIME[Path(filename).suffix.lower()],
            f'{where} 副檔名與圖片內容不符')
    try:
        from PIL import Image
    except ImportError as exc:
        raise Invalid(f'{where} 需要 Pillow 才能真實解碼；請使用候選環境的 PY，不要把空稿當人物圖') from exc
    try:
        with Image.open(path) as image:
            expected_format = {
                'image/png': 'PNG',
                'image/jpeg': 'JPEG',
                'image/webp': 'WEBP',
            }[mime]
            require(image.format == expected_format, f'{where} 圖片格式不支援')
            require(getattr(image, 'n_frames', 1) == 1, f'{where} 只接受單張靜態人物圖')
            require(image.getexif().get(274, 1) == 1,
                    f'{where} 圖片帶旋轉 EXIF，請先交付方向正確的原圖')
            image.load()
        # Re-open after load so verify() checks the complete encoded stream.
        with Image.open(path) as image:
            image.verify()
    except Invalid:
        raise
    except Exception as exc:
        raise Invalid(f'{where} 圖片無法真實解碼：{exc}') from exc
    return raw, mime, width, height


def prepare_cast(characters, portraits, known_shots, strict=False):
    """Validate cast references and return clean character records plus blobs."""
    root = portrait_root(portraits)
    clean, blobs, by_bytes, seen_ids = [], {}, {}, set()
    for index, character in enumerate(characters, 1):
        where = f'characters[{index}]'
        require(isinstance(character, dict), f'{where} 須為物件')
        cid = string(character.get('id'), f'{where}.id')
        require(cid not in seen_ids, f'重複人物 ID {cid}')
        seen_ids.add(cid)
        name = string(character.get('name'), f'{where}.name')
        description = string(character.get('description'), f'{where}.description')
        filename = portrait_filename(character.get('image'), f'{where}.image')
        if strict:
            require(Path(filename).suffix.lower() == '.png', f'{where}.image 完整交付人物圖必須為 PNG')
        shots = character.get('shots')
        require(isinstance(shots, list) and shots, f'{where}.shots 不可為空')
        shot_ids = []
        for shot in shots:
            shot_id = string(shot, f'{where}.shots')
            require(shot_id not in shot_ids, f'{where}.shots 有重複鏡號 {shot_id}')
            require(shot_id in known_shots, f'{where}.shots 有未知鏡號 {shot_id}')
            shot_ids.append(shot_id)
        path = root / filename
        # The filename check above makes this a direct child; retain the
        # resolved-parent check as a second line of defence for unusual paths.
        try:
            resolved = path.resolve(strict=False)
        except OSError as exc:
            raise Invalid(f'{where}.image 無法解析：{exc}') from exc
        require(resolved.parent == root, f'{where}.image 超出人物圖目錄')
        raw, mime, width, height = read_portrait(path, f'{where}.image', filename)
        if raw not in by_bytes:
            blob_id = f'portrait{len(blobs)+1}'
            by_bytes[raw] = blob_id
            blobs[blob_id] = {
                'src': f'data:{mime};base64,' + base64.b64encode(raw).decode('ascii'),
                'width': width,
                'height': height,
                'file': filename,
            }
        else:
            blob_id = by_bytes[raw]
        clean.append({
            'id': cid,
            'name': name,
            'description': description,
            # Keep the declared basename for auditability; the embedded data
            # is addressed by portrait so no local path leaks into the HTML.
            'image': filename,
            'portrait': blob_id,
            'shots': shot_ids,
            'aliases': character.get('aliases', []),
        })
    return clean, blobs


SVG_NS = 'http://www.w3.org/2000/svg'
SVG_TAGS = {'g', 'path', 'ellipse', 'circle', 'rect', 'line', 'polyline', 'polygon', 'text', 'tspan'}
SVG_ATTRS = {
    'x', 'y', 'x1', 'x2', 'y1', 'y2', 'cx', 'cy', 'r', 'rx', 'ry',
    'width', 'height', 'dx', 'dy', 'd', 'points', 'transform', 'fill',
    'stroke', 'stroke-width', 'stroke-linecap', 'stroke-linejoin',
    'stroke-miterlimit', 'stroke-dasharray', 'stroke-dashoffset',
    'stroke-opacity', 'opacity', 'fill-opacity', 'fill-rule',
    'text-anchor', 'anchor', 'dominant-baseline', 'font-size',
    'font-weight', 'font-family', 'viewBox',
}
SVG_NUMBER = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'


def composition_svg(value, where):
    """Validate a tiny inert SVG subset, then serialize without unknown markup."""
    string(value, where)
    require(len(value.encode('utf-8')) <= 256 * 1024, f'{where} 不可超過 256KB')
    require('<!' not in value and '<?' not in value, f'{where} 不允許宣告、實體或處理指令')
    try:
        root = ET.fromstring(value)
    except ET.ParseError as exc:
        raise Invalid(f'{where} SVG XML 無效：{exc}') from exc
    require(root.tag == '{'+SVG_NS+'}svg', f'{where} 須為 SVG 命名空間的 svg 根節點')
    vb = root.get('viewBox', '').replace(',', ' ').split()
    require(len(vb) == 4 and all(re.fullmatch(SVG_NUMBER, n) for n in vb), f'{where} viewBox 須為 0 0 640 360')
    require([float(n) for n in vb] == [0, 0, 640, 360], f'{where} viewBox 須為 0 0 640 360')
    require(len(list(root)) > 0, f'{where} 構圖不可為空')
    for node in root.iter():
        tag = node.tag.removeprefix('{'+SVG_NS+'}')
        require(node is root or (node.tag.startswith('{'+SVG_NS+'}') and tag in SVG_TAGS), f'{where} 不允許元素 {tag}')
        for attr, value in node.attrib.items():
            require(attr in SVG_ATTRS and (attr != 'viewBox' or node is root), f'{where} 不允許屬性 {attr}')
            require(not re.search(r'url\s*\(|(?:https?|data|javascript|file)\s*:', value, re.I), f'{where} 不允許外部引用或 URL')
            if attr in ('fill', 'stroke'):
                valid = re.fullmatch(r'#[0-9a-fA-F]{3,8}|[a-zA-Z]+|(?:rgb|rgba|hsl|hsla)\([0-9.,% +\-]+\)', value)
            elif attr == 'transform':
                valid = re.fullmatch(r'\s*(?:(?:matrix|translate|scale|rotate|skewX|skewY)\([0-9eE.,+\- \t\r\n]+\)\s*)+', value)
            elif attr in ('d', 'points'):
                valid = re.fullmatch(r'[MmZzLlHhVvCcSsQqTtAa0-9eE.,+\- \t\r\n]+' if attr == 'd' else r'[0-9eE.,+\- \t\r\n]+', value)
            elif attr == 'font-family':
                valid = re.fullmatch(r"[\w ,\-'\"]+", value)
            elif attr in ('stroke-linecap', 'stroke-linejoin', 'fill-rule', 'text-anchor', 'anchor', 'dominant-baseline'):
                valid = re.fullmatch(r'[a-zA-Z-]+', value)
            elif attr == 'font-weight':
                valid = value in ('normal', 'bold', 'bolder', 'lighter') or re.fullmatch(r'[1-9][0-9]{0,3}', value)
            elif attr == 'stroke-dasharray' and value == 'none':
                valid = True
            else:
                valid = re.fullmatch(r'(?:'+SVG_NUMBER+r')(?:[ ,\t\r\n]+(?:'+SVG_NUMBER+r'))*', value)
                if valid:
                    valid = all(math.isfinite(float(n)) and abs(float(n)) <= 1e7 for n in re.split(r'[ ,\t\r\n]+', value))
            require(valid, f'{where} 屬性 {attr} 不在安全子集內')
    root.set('width', '640')
    root.set('height', '360')
    ET.register_namespace('', SVG_NS)
    clean = ET.tostring(root, encoding='utf-8')
    return 'data:image/svg+xml;base64,' + base64.b64encode(clean).decode('ascii')


def compile_board(package, layout, portraits=None, complete=False):
    story = read_json(package / 'storyboard.json')
    require(isinstance(story, dict) and isinstance(layout, dict), 'storyboard 與 layout 須為物件')
    strict = complete or 'script_type' in layout or layout.get('mode') == 'cast'
    require(layout.get('mode') in (('product', 'cast') if strict else ('product', 'presenter')), 'mode 須為 product 或 cast（舊預覽可用 presenter）')
    from infoai import validate_infoai, learning_by_shot
    if strict or any(s.get('info') for s in story.get('shots',[]) if isinstance(s,dict)):
        validate_infoai(story)
        learning = learning_by_shot(story)
    else:
        learning = {}  # Reference-only preview of a legacy package, never a completed export.
    mode = layout['mode']
    if mode == 'product':
        require('characters' not in layout or layout['characters'] == [],
                'product 模式不可攜帶非空 characters；請移除人物設定')
        require(portraits is None,
                'product 模式不可使用 --portraits；請移除人物圖參數')
    else:
        # The optional directory is intentionally supplied by the caller for
        # this film only; it is never inferred from the product asset folder.
        require(isinstance(layout.get('characters'), list) and layout['characters'],
                'presenter 模式必須先交接非空人物設定；請提供 characters')
        require(portraits is not None,
                'presenter 模式必須先交接人物設定並提供 --portraits <本片人物圖目錄>；不可生成空稿')
    title = string(story.get('title'), 'storyboard.title')
    if 'storyboard_title' in layout:
        require(layout['storyboard_title'] == title, 'storyboard_title 不符，拒絕跨稿套用')
    shots, assets, frames = story.get('shots'), story.get('assets'), layout.get('frames')
    require(isinstance(shots, list) and shots, 'storyboard.shots 不可為空')
    require(isinstance(assets, list), 'storyboard.assets 須為陣列')
    require(isinstance(frames, list) and len(frames) == len(shots), 'frames 必須完整覆蓋全部鏡頭，數量須一致')
    cast, cast_images = ([], {})
    if mode in ('presenter', 'cast'):
        known_shots = {
            shot.get('id') for shot in shots
            if isinstance(shot, dict) and isinstance(shot.get('id'), str)
        }
        cast, cast_images = prepare_cast(layout['characters'], portraits, known_shots, strict)
    if strict:
        from cast_contract import validate_roles, validate_assets
        validate_roles(story, layout, cast)
        product_paths = [p for p in (package / '參考圖').glob('*') if p.suffix.lower() in PORTRAIT_MIME]
        validate_assets(cast, portraits, product_paths)
    cast_by_shot = {}
    for character in cast:
        for shot_id in character['shots']:
            cast_by_shot.setdefault(shot_id, []).append(character['id'])
    compositions = [isinstance(f, dict) and 'composition' in f for f in frames]
    require(all(compositions) or not any(compositions), 'composition 須每鏡全部提供或全部省略，不接受半套構圖')
    amap = {}
    for a in assets:
        require(isinstance(a, dict), 'asset 須為物件')
        aid = string(a.get('id'), 'asset.id')
        require(aid not in amap, f'重複素材 {aid}')
        string(a.get('name'), f'{aid}.name')
        if 'detail_box' in a:
            box_value(a['detail_box'], f'{aid}.detail_box')
        amap[aid] = a
    seen, result, blobs, by_bytes, warnings = set(), [], {}, {}, []
    refdir = (package / '參考圖').resolve()
    image_cache = {}
    last_end = 0
    previous_section, used_sections = None, set()
    for i, (s, f) in enumerate(zip(shots, frames)):
        require(isinstance(s, dict) and isinstance(f, dict), 'shot / frame 須為物件')
        sid = string(s.get('id'), 'shot.id')
        require(sid not in seen, f'重複鏡號 {sid}')
        seen.add(sid)
        require(f.get('id') == sid, f'第 {i+1} 鏡 id 不符：須為 {sid}，不接受重排或跨稿引用')
        start, end = s.get('start'), s.get('end')
        require(type(start) is int and type(end) is int and start == last_end and end > start, f'鏡 {sid} 時碼須為連續正整數秒，且由 0 開始')
        last_end = end
        for k in ('start', 'end'):
            if k in f:
                require(type(f[k]) is int and f[k] == s[k], f'鏡 {sid} 的 {k} 與原稿時碼不符')
        for key in ('title', 'section', 'visual', 'vo', 'video_prompt', 'image_prompt'):
            string(s.get(key), f'鏡 {sid}.{key}')
        section = s['section']
        require(section == previous_section or section not in used_sections, f'鏡 {sid} 章節重返前段，會破壞連續瀏覽順序')
        previous_section = section
        used_sections.add(section)
        ids = s.get('assets')
        require(isinstance(ids, list) and all(isinstance(a, str) and a in amap for a in ids) and len(set(ids)) == len(ids), f'鏡 {sid}.assets 有無效或重複引用')
        for key in ('scale', 'angle', 'move', 'stage', 'audio', 'cut'):
            string(f.get(key), f'鏡 {sid}.{key}')
        panels = f.get('panels')
        require(isinstance(panels, list) and 1 <= len(panels) <= 3, f'鏡 {sid}.panels 須有 1–3 項')
        clean_panels, seen_panels = [], set()
        for p in panels:
            require(isinstance(p, dict), f'鏡 {sid} panel 須為物件')
            aid = string(p.get('asset'), f'鏡 {sid}.panel.asset')
            require(aid in ids, f'鏡 {sid} 不可引用本鏡 assets 以外的 {aid}')
            caption = string(p.get('caption'), f'鏡 {sid}.{aid}.caption')
            a = amap[aid]
            box = box_value(p.get('box', a.get('detail_box', [0, 0, 1, 1])), f'鏡 {sid}.{aid}.box')
            key = (aid, tuple(box))
            require(key not in seen_panels, f'鏡 {sid} 重複 panel：{aid} 及同一取景')
            seen_panels.add(key)
            if aid not in image_cache:
                info = None
                filename = a.get('file')
                if filename is not None:
                    require(isinstance(filename, str) and filename and '/' not in filename and '\\' not in filename and filename not in ('.', '..'), f'{aid}.file 只可為檔名')
                    path = (refdir / filename).resolve()
                    require(path.parent == refdir, f'{aid}.file 超出參考圖目錄')
                    require(path.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'), f'{aid} 圖片格式不支援')
                    if path.is_file():
                        raw = path.read_bytes()
                        try:
                            mime, width, height = image_size(raw)
                            require(width > 0 and height > 0, '圖片尺寸無效')
                            try:
                                from PIL import Image
                            except ImportError:
                                require(not strict, '完整交付需要 Pillow 校驗原圖')
                            else:
                                with Image.open(path) as im:
                                    require(getattr(im, 'n_frames', 1) == 1, '只接受靜態參考圖')
                                    # Orientation metadata changes how browsers render. Reject
                                    # rather than crop different pixels from the intended view.
                                    require(im.getexif().get(274, 1) == 1, '圖片帶旋轉 EXIF，請先交付方向正確的原圖')
                                with Image.open(path) as im:
                                    im.load()
                                with Image.open(path) as im:
                                    im.verify()
                        except Exception as exc:
                            raise Invalid(f'{aid} 圖片校驗失敗：{exc}') from exc
                        if raw not in by_bytes:
                            bid = f'image{len(blobs)+1}'
                            by_bytes[raw] = bid
                            blobs[bid] = {'src': f'data:{mime};base64,'+base64.b64encode(raw).decode('ascii'), 'width': width, 'height': height}
                        info = by_bytes[raw]
                    else:
                        warnings.append(f'{aid}：檔案缺失，顯示待拍畫面')
                elif a.get('kind') not in ('prop','diagram','slate','audio','screen','shoot'):
                    warnings.append(f'{aid}：未提供圖片，顯示待拍畫面')
                image_cache[aid] = info
            clean_panels.append({'asset': aid, 'name': a['name'], 'caption': caption, 'box': box, 'image': image_cache[aid], 'need': a.get('need', ''), 'sku': a.get('sku', ''),
                                 'status': {'prop':'自備道具','diagram':'原理圖解','slate':'後期字卡','audio':'聲音設計','screen':'需錄屏','shoot':'需實拍'}.get(a.get('kind'),'待拍畫面')})
        frame = {**{k:s[k] for k in ('id','title','section','start','end','visual','vo','video_prompt','image_prompt')}, **{k:f[k] for k in ('scale','angle','move','stage','audio','cut')}, 'panels': clean_panels, 'composition': composition_svg(f['composition'], f'鏡 {sid}.composition') if all(compositions) else None}
        frame['knowledge'] = learning.get(sid, [])
        frame['roles'] = f.get('roles', [{'id': cid, 'use': '露脸'} for cid in cast_by_shot.get(sid, [])])
        frame['characters'] = list(dict.fromkeys(r['id'] for r in frame['roles']))
        result.append(frame)
    if 'duration_seconds' in story:
        require(type(story['duration_seconds']) is int and story['duration_seconds'] == last_end, 'duration_seconds 與鏡頭總時碼不符')
    data = {'title': title, 'brand': story.get('brand', ''), 'series': story.get('series', ''), 'intro': story.get('intro', ''), 'frames': result, 'images': blobs, 'warnings': warnings, 'bound': 'storyboard_title' in layout}
    data.update({'mode': mode, 'script_type': layout.get('script_type', ''), 'characters': cast, 'cast_images': cast_images, 'role_exceptions': layout.get('role_exceptions', [])})
    return data


HTML = r'''<!doctype html>
<html lang="zh-HK"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; font-src 'none'"><title>視覺故事板</title><style>
:root{--paper:#f3f0e7;--ink:#183c32;--muted:#627168;--line:#d6d8ca;--gold:#ac7439}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.6 -apple-system,BlinkMacSystemFont,"PingFang HK","Noto Sans TC",sans-serif}button{font:inherit;cursor:pointer}button:focus-visible,summary:focus-visible{outline:3px solid #cf9447;outline-offset:3px}header{max-width:1640px;margin:auto;padding:42px 38px 24px;display:grid;grid-template-columns:1fr auto;gap:24px;border-bottom:1px solid var(--line)}.eyebrow{font:11px/1.5 ui-monospace,monospace;letter-spacing:2px}.brand{margin-top:10px;color:var(--muted);font-size:12px}h1{font:500 clamp(30px,4vw,54px)/1.25 "Songti TC",serif;letter-spacing:.02em;margin:12px 0 14px}.intro{max-width:770px;color:var(--muted);margin:0}.edition{text-align:right;align-self:end}.edition strong{font:36px/1 ui-monospace,monospace}.edition small{display:block;margin-top:8px;color:var(--muted)}.toolbar{position:sticky;top:0;z-index:5;background:#f3f0e7f7;backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}.tools{max-width:1640px;margin:auto;padding:12px 38px;display:flex;gap:12px;align-items:center;justify-content:space-between}.tabs{display:flex;flex-wrap:wrap;gap:6px}.tab,.print{border:1px solid var(--line);border-radius:30px;padding:6px 13px;background:transparent;color:var(--ink);font-size:12px}.tab[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:#fff}.print{white-space:nowrap}.key{max-width:1640px;margin:0 auto;padding:16px 38px 2px;display:flex;flex-wrap:wrap;gap:18px;color:var(--muted);font-size:11px}.key b{font-weight:500;color:var(--ink)}main{max-width:1640px;margin:auto;padding:12px 38px 44px}.chapter{padding-top:20px}.chapter-head{display:flex;align-items:baseline;justify-content:space-between;gap:15px;margin:0 0 14px;border-bottom:1px solid var(--line);padding-bottom:8px}.chapter-head h2{font-size:15px;font-weight:500;margin:0;letter-spacing:.1em}.chapter-head span{font:11px ui-monospace,monospace;color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:26px 20px}.card{min-width:0;break-inside:avoid}.slate{background:var(--ink);color:#f8f5eb;display:flex;align-items:center;gap:10px;padding:7px 10px;border-radius:3px 3px 0 0;font:11px ui-monospace,monospace}.slate b{font-size:16px;font-weight:500}.slate .time{margin-left:auto;color:#dce3d4;white-space:nowrap}.frame{height:auto;aspect-ratio:16/10;background:#e9e6dc;padding:12px 9px 8px;position:relative;border:1px solid #c9cdbf;border-top:0;display:grid;gap:5px;overflow:hidden}.frame:before{content:'';position:absolute;top:4px;left:9px;right:9px;height:3px;background:repeating-linear-gradient(90deg,#809083 0 9px,transparent 9px 17px);opacity:.35}.panel{position:relative;min-width:0;min-height:0;display:flex;flex-direction:column;background:#fff;border:0;padding:0;color:var(--ink);text-align:left;overflow:hidden}.panel:hover .panel-label{background:#e0e8dc}.panel-art{display:block;flex:1;width:100%;min-height:0;overflow:hidden;background:white}.panel svg{display:block;width:100%;height:100%}.panel-label{display:flex;justify-content:space-between;gap:5px;padding:5px 6px;background:#f6f6f0;font-size:10px;line-height:1.3;min-height:34px;align-items:center}.panel-label i{font-style:normal;color:var(--gold);font-size:9px;white-space:nowrap}.missing{height:100%;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;padding:12px;background:linear-gradient(45deg,transparent 49.8%,#cbd1c5 50%,transparent 50.2%),linear-gradient(-45deg,transparent 49.8%,#cbd1c5 50%,transparent 50.2%),#e9ede3;color:#586d5b}.missing strong{font-size:14px;letter-spacing:.12em;background:#e9ede3;padding:2px 5px}.missing small{font-size:10px;background:#e9ede3;max-width:100%}.lens{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 8px;border:1px solid #c9cdbf;border-top:0;font-size:10px;line-height:1.4;background:#e7eadf}.lens b{font-weight:500}.movement{color:#6b764f;text-align:right}.card h3{margin:12px 0 7px;font-size:15px;line-height:1.5;font-weight:600}.stage{font-size:12px;line-height:1.65;margin:0;color:#43584b;min-height:40px}.tag{font:9px ui-monospace,monospace;letter-spacing:1px;color:var(--gold);margin-right:6px}.action{font-size:11px;line-height:1.65;margin:8px 0;color:#43584b}.action:before{content:'動作起落';font-size:9px;color:var(--gold);margin-right:7px}.vo{border-left:2px solid #a6b093;margin:10px 0 9px;padding:1px 0 1px 10px;font-size:12px;line-height:1.75}.vo:before{content:'旁白';font-size:9px;color:var(--muted);margin-right:8px}.sound{display:grid;grid-template-columns:1fr 1fr;gap:12px;font-size:10px;line-height:1.5;color:var(--muted);padding-top:8px;border-top:1px solid var(--line)}.sound span{display:block;color:var(--ink);margin-top:3px}.card details{margin-top:10px;font-size:11px}.card summary{cursor:pointer;color:var(--muted);list-style:none;border-bottom:1px solid var(--line);padding-bottom:6px}.card summary:after{content:'＋';float:right}.card details[open] summary:after{content:'−'}.detail-row{margin-top:9px;overflow-wrap:anywhere}.detail-row b{display:block;font-size:10px;font-weight:500;color:var(--gold);margin-bottom:2px}footer{max-width:1640px;padding:24px 38px 35px;margin:auto;border-top:1px solid var(--line);font-size:11px;color:var(--muted);display:flex;gap:24px;justify-content:space-between}dialog{width:min(1120px,94vw);max-height:92vh;padding:0;border:0;border-radius:6px;color:var(--ink);background:var(--paper);box-shadow:0 20px 100px #0004}dialog::backdrop{background:#0b201ce0;backdrop-filter:blur(4px)}.dialog-bar{display:flex;align-items:center;gap:15px;justify-content:space-between;padding:14px 20px;border-bottom:1px solid var(--line)}.dialog-bar b{font-size:14px}.close{border:1px solid var(--line);background:transparent;border-radius:50%;font-size:24px;line-height:1;width:34px;height:34px;flex-shrink:0;color:var(--ink)}.dialog-body{display:grid;grid-template-columns:1.3fr 1fr}.original{background:white;min-height:320px;display:flex;align-items:center;justify-content:center;padding:18px}.original img{max-width:100%;max-height:67vh;object-fit:contain}.notes{padding:18px 22px;overflow-wrap:anywhere}.notes h3{margin:0 0 10px;font-size:18px}.notes .detail-row{font-size:12px}.notice{font-size:11px;color:var(--muted);margin-top:18px}.hidden{display:none!important}body.overview .missing{padding:3px}body.overview .missing strong{font-size:10px;letter-spacing:0;white-space:nowrap}body.overview .missing small{display:none}body.overview .stage,body.overview .action,body.overview .vo,body.overview .sound,body.overview .card details{display:none}body.overview .grid{grid-template-columns:repeat(4,minmax(0,1fr))}body.overview .card h3{font-size:13px}.view-actions{display:flex;gap:5px}@media(min-width:1600px){.grid{grid-template-columns:repeat(4,minmax(0,1fr))}}@media(max-width:1000px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}header,.tools,main{padding-left:24px;padding-right:24px}.key{padding-left:24px;padding-right:24px}}@media(max-width:600px){body.overview .grid{grid-template-columns:repeat(2,minmax(0,1fr))}body.overview .slate{padding:6px 5px;gap:4px;font-size:8px}body.overview .slate b{font-size:12px}body.overview .slate>span:not(.time){display:none}body.overview .frame{padding:10px 4px 4px;aspect-ratio:4/3}body.overview .panel-label{font-size:8px;min-height:28px;padding:3px}body.overview .panel-label i{display:none}body.overview .lens{font-size:9px;padding:5px;display:block}body.overview .movement{display:block;text-align:left}body.overview .card h3{font-size:12px}.tools{flex-wrap:wrap}.view-actions{margin-left:auto}header{padding:27px 16px 20px;gap:8px}.edition strong{font-size:24px}.edition small{font-size:9px}.intro{font-size:12px}.brand{font-size:10px}.eyebrow{font-size:9px;letter-spacing:1.5px}h1{font-size:31px}.tools{padding:10px 12px;gap:5px;align-items:flex-start}.tabs{gap:4px}.tab,.print{padding:5px 8px;font-size:10px}.key{padding:12px 14px 0;gap:7px 13px;font-size:10px}main{padding:0 14px 28px}.grid{gap:24px 12px;grid-template-columns:1fr}.chapter-head h2{font-size:13px}.chapter-head span{font-size:10px}.frame{aspect-ratio:16/9}.card h3{font-size:16px}.stage,.vo{font-size:13px}.stage{min-height:0}.sound{font-size:11px}.dialog-body{grid-template-columns:1fr}.original{min-height:180px;max-height:45vh}.original img{max-height:39vh}.notes{padding:16px}.dialog-bar{padding:10px 14px}footer{padding:18px 14px;display:block}footer span{display:block;margin-top:7px}}@media print{@page{size:A4 landscape;margin:10mm}body{font-size:10px;background:white}.toolbar,.key,.print,dialog{display:none!important}body.overview .grid{grid-template-columns:repeat(3,minmax(0,1fr))}body.overview .stage,body.overview .action,body.overview .vo,body.overview .sound{display:block}header{padding:0 0 10px}h1{font-size:24px;margin:6px 0}.edition strong{font-size:20px}.intro{font-size:10px}main{padding:0}.grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:18px 12px}.chapter{display:block!important}.chapter-head{margin-top:12px;break-after:avoid}.card{break-inside:avoid}.card h3{font-size:12px}.stage,.vo{font-size:10px;min-height:0}.sound{font-size:9px}.frame{aspect-ratio:16/10}.slate,.lens,.panel-label{-webkit-print-color-adjust:exact;print-color-adjust:exact}.card details{display:block}.card details>summary{display:none}.card details>.detail-row{display:block;font-size:9px}.card details>.prompt{display:none}footer{padding:12px 0}.slate{background:#183c32!important;color:white!important}}

.composition-block{display:none;border:1px solid #c9cdbf;border-top:0;background:#eeeade;padding:9px 8px 0;width:100%;color:var(--ink);text-align:left}.composition-block img{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:contain;background:#f3f0e7}.composition-label{display:flex;justify-content:space-between;gap:8px;padding:5px 2px;font-size:10px;color:var(--muted)}.composition-label b{font-weight:500;color:var(--gold)}.reference-heading{display:none;font-size:9px;letter-spacing:.1em;color:var(--muted);padding:6px 2px 2px}.visual-switch{display:flex;gap:3px;padding:2px;background:#e3e8dd;border-radius:25px}.visual-switch button{border:0;background:transparent;border-radius:20px;color:var(--ink);font-size:11px;padding:5px 10px;white-space:nowrap}.visual-switch button[aria-pressed=true]{background:var(--ink);color:white}.tools,.view-actions{flex-wrap:wrap}.composition-mode .composition-block{display:block}.composition-mode .reference-heading{display:block}.composition-mode .reference-frame{height:98px;aspect-ratio:auto;padding:4px;gap:5px;border-top:1px solid #c9cdbf}.composition-mode .reference-frame:before{display:none}.composition-mode .reference-frame .panel-label{font-size:9px;min-height:23px;padding:3px 4px}.composition-mode .reference-frame .missing{padding:3px}.composition-mode .reference-frame .missing strong{font-size:11px;letter-spacing:0}.composition-mode .reference-frame .missing small{display:none}.composition-mode.overview .reference-frame,.composition-mode.overview .reference-heading{display:none}.composition-mode.overview .composition-block{padding:5px 4px 0}.composition-mode.overview .composition-label{font-size:9px}.composition-mode.overview .composition-label span{display:none}
@media(max-width:600px){.visual-switch button{font-size:10px;padding:5px 8px}.composition-mode .reference-frame{height:88px}.composition-mode .reference-frame .panel-label{font-size:8px}.composition-mode .reference-frame .panel-label i{font-size:8px}.composition-mode .composition-label{font-size:9px}.composition-mode.overview .composition-label{font-size:8px}.composition-mode.overview .composition-block img{aspect-ratio:16/9}}
@media print{.composition-mode header{padding:0 0 7px;gap:8px}.composition-mode header .intro{display:none}.composition-mode header h1{font-size:20px;margin:3px 0}.composition-mode header .brand{margin-top:2px;font-size:9px}.composition-mode header .eyebrow{font-size:8px}.composition-mode .edition small{margin-top:2px;font-size:8px}.composition-mode .chapter{padding-top:8px}.composition-mode .chapter-head{margin:0 0 8px;padding-bottom:4px}.visual-switch{display:none}.composition-block{break-inside:avoid}.composition-mode .reference-frame,.composition-mode.overview .reference-frame{display:grid;height:78px;padding:3px;aspect-ratio:auto}.composition-mode .reference-heading,.composition-mode.overview .reference-heading{display:block}.composition-mode .composition-block,.composition-mode.overview .composition-block{display:block;padding:5px 4px 0}.composition-mode .composition-block img{width:100%;height:auto;aspect-ratio:16/9;object-fit:contain}.composition-label{font-size:9px}.composition-mode .action{font-size:9px;line-height:1.5}.composition-mode .stage,.composition-mode .vo{font-size:9px;line-height:1.5}.composition-mode .card details{display:none}.composition-mode .card{break-inside:avoid;page-break-inside:avoid}.composition-mode .card h3{margin:6px 0}.composition-mode .sound{font-size:8px}.composition-mode .lens{font-size:9px}}
.missing.briefOnly{background:#f2efe5;color:#314f45}.missing.briefOnly strong,.missing.briefOnly small{color:inherit}.composition-mode .card.supporting .reference-frame,.composition-mode .card.supporting .reference-heading{display:none}.infoai{margin:10px 12px 0;padding:10px;color:#704622;background:#fbf0df;border-left:3px solid #a46138;font-size:14px;overflow-wrap:anywhere}.overview .infoai{display:none}
</style></head><body><header><div><div class="eyebrow">VISUAL STORYBOARD / 視覺分鏡</div><div class="brand" id="brand"></div><h1 id="title"></h1><p class="intro" id="intro"></p></div><div class="edition"><strong id="total"></strong><small id="count"></small><small>商品實物參考 · 導演編排稿</small></div></header><div class="toolbar"><div class="tools"><nav class="tabs" aria-label="章節"></nav><div class="view-actions"><div class="visual-switch hidden" id="visual-switch" role="group" aria-label="主要畫格"><button id="show-composition" aria-pressed="true">構圖示意</button><button id="show-products" aria-pressed="false">商品原圖</button></div><button class="print" id="overview" aria-pressed="false">畫格總覽</button><button class="print" id="print">列印 ↗</button></div></div></div><div class="key"><span><b>01</b> 鏡號 ／ 原稿時碼</span><span><b>↗</b> 點畫格看完整原圖</span><span><b>局部</b> 只調整觀看窗口</span><span>場景與動作依文字待拍</span></div><main id="board"></main><footer><span>真實參考圖只用於辨識商品；畫格為構圖參考，不等於實拍成片或使用授權。</span><span id="status"></span></footer><dialog id="viewer" aria-labelledby="viewer-title"><div class="dialog-bar"><b id="viewer-title"></b><button class="close" aria-label="關閉大圖">×</button></div><div class="dialog-body"><div class="original" id="original"></div><div class="notes" id="notes"></div></div></dialog><script id="payload" type="application/json">__DATA__</script><script>
'use strict';
const D=JSON.parse(document.getElementById('payload').textContent), $=s=>document.querySelector(s), NS='http://www.w3.org/2000/svg';
const el=(t,c,txt)=>{const e=document.createElement(t);if(c)e.className=c;if(txt!==undefined)e.textContent=txt;return e;};
const tc=s=>String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');
const interval=f=>`${tc(f.start)}—${tc(f.end)} · ${f.end-f.start}″`;
if(D.script_type)document.querySelector('.eyebrow').textContent='STORYBOARD　/　'+D.script_type;$('#title').textContent=D.title;document.title=D.title+'｜視覺故事板';$('#brand').textContent=[D.brand,D.series].filter(Boolean).join(' / ');$('#intro').textContent=D.intro;$('#total').textContent=D.frames.at(-1).end+'″';$('#count').textContent=`${String(D.frames.length).padStart(2,'0')} 個鏡頭 / ${Object.keys(D.images).length} 張原圖`;
$('#status').textContent=(D.bound?'片名已匹配':'按鏡號與素材匹配')+' · 完全離線';
function row(label,text,cls=''){const r=el('div','detail-row '+cls);r.append(el('b','',label),document.createTextNode(text));return r;}
function placeholder(p){const e=el('div','missing'+(p.status&&p.status!=='待拍畫面'?' briefOnly':''));e.append(el('strong','',p.status||'待拍畫面'),el('small','',p.name));return e;}
let cropNumber=0;
function preview(p){if(!p.image)return placeholder(p);const i=D.images[p.image],b=p.box,s=document.createElementNS(NS,'svg');s.setAttribute('viewBox',`${b[0]*i.width} ${b[1]*i.height} ${(b[2]-b[0])*i.width} ${(b[3]-b[1])*i.height}`);s.setAttribute('preserveAspectRatio','xMidYMid meet');s.setAttribute('role','img');s.setAttribute('aria-label',p.caption);const im=document.createElementNS(NS,'image');im.setAttribute('width',i.width);im.setAttribute('height',i.height);im.setAttribute('href',i.src);const clip=document.createElementNS(NS,'clipPath'),rect=document.createElementNS(NS,'rect'),cid='crop'+(++cropNumber);clip.id=cid;rect.setAttribute('x',b[0]*i.width);rect.setAttribute('y',b[1]*i.height);rect.setAttribute('width',(b[2]-b[0])*i.width);rect.setAttribute('height',(b[3]-b[1])*i.height);clip.append(rect);s.append(clip);im.setAttribute('clip-path','url(#'+cid+')');s.append(im);return s;}
function openPanel(p,f){const dialog=$('#viewer');$('#viewer-title').textContent=`鏡 ${f.id} / ${interval(f)}`;$('#original').replaceChildren();if(p.image){const im=el('img');im.src=D.images[p.image].src;im.alt=p.name+' — 完整原圖';$('#original').append(im);}else{$('#original').append(placeholder(p));}const notes=$('#notes');notes.replaceChildren(el('h3','',p.name));notes.append(row('參考圖',`${p.asset}${p.sku&&p.sku!==p.asset?' · '+p.sku:''} / ${p.image?'完整原圖，未剪改':'未提供可用圖片'}`),row('景別 · 機位 · 運動',`${f.scale} / ${f.angle} / ${f.move}`),row('舞台設計',f.stage),row('畫面與動作',f.visual),row('動作起落 · 影片提示',f.video_prompt),row('擬音 / 接剪',f.audio+' / '+f.cut),row('旁白',f.vo),row('素材用途',p.need||'依原稿安排'),el('p','notice','構圖窗口：['+p.box.join(', ')+']。這裏保留完整原圖；現場佈景、光線及動作仍需另拍。'));dialog.showModal();}
function showAsset(title,src,description,credit){const dialog=$('#viewer');$('#viewer-title').textContent=title;const image=el('img');image.src=src;image.alt=title;$('#original').replaceChildren(image);$('#notes').replaceChildren(el('h3','',title),row('用途',description),el('p','notice',credit));dialog.showModal()}
function addPhoto(container,src,cls,text,label,description){const btn=el('button',cls);btn.type='button';const im=el('img');im.src=src;im.alt=label;im.loading='lazy';btn.append(im,el('span','',text+'　↗'));btn.addEventListener('click',()=>showAsset(label,src,description,'AI 生成的製作參考。實物顏色、尺寸與紋樣以商品原圖為準。'));container.append(btn)}
function card(f){const a=el('article','card');if(f.panels.every(p=>!p.image&&['原理圖解','後期字卡','聲音設計','自備道具'].includes(p.status)))a.classList.add('supporting');a.dataset.shot=f.id;a.id='shot-'+encodeURIComponent(f.id);const slate=el('div','slate');slate.append(el('b','',f.id),el('span','','TAKE / 鏡'),el('span','time',interval(f)));const frame=el('div','frame');frame.style.gridTemplateColumns=`repeat(${f.panels.length},minmax(0,1fr))`;for(const p of f.panels){const btn=el('button','panel');btn.setAttribute('aria-label',`鏡 ${f.id} ${p.caption}：查看原圖與鏡頭細節`);const art=el('span','panel-art');art.append(preview(p));const cap=el('span','panel-label');cap.append(el('span','',p.caption),el('i','',p.image?(p.box.some((v,i)=>v!==[0,0,1,1][i])?'局部 ↗':'原圖 ↗'):(p.status||'待拍')));btn.append(art,cap);btn.addEventListener('click',()=>openPanel(p,f));frame.append(btn);}const lens=el('div','lens');lens.append(el('b','',f.scale+' / '+f.angle),el('span','movement','↝ '+f.move));const stage=el('p','stage');stage.append(el('span','tag','STAGE'),document.createTextNode(f.stage));const sound=el('div','sound');for(const [label,text] of [['擬音 / SOUND',f.audio],['接剪 / CUT',f.cut]]){const x=el('div','',label);x.append(el('span','',text));sound.append(x);}const det=el('details');det.append(el('summary','','畫面與圖片提示'),row('畫面與動作',f.visual),row('圖片提示',f.image_prompt,'prompt'));a.append(slate);if(f.composition){const composition=el('button','composition-block');composition.setAttribute('aria-label',`鏡 ${f.id}：放大鏡位示意`);const image=el('img');image.src=f.composition;image.alt=`鏡 ${f.id} 鏡位示意`;image.width=640;image.height=360;const label=el('span','composition-label');label.append(el('b','','鏡位示意'),el('span','','構圖圖解 · 非實物照片 ↗'));composition.append(image,label);composition.addEventListener('click',()=>openComposition(f));a.append(composition,el('div','reference-heading','實物參考 / 點圖查看原片'));frame.classList.add('reference-frame');}a.append(frame,lens,el('h3','',f.title));for(const pt of f.knowledge||[]){a.append(el('div','infoai', 'infoAI 知識點 '+String(pt.number).padStart(2,'0')+'　'+tc(pt.at)+'　'+pt.topic+'　'+pt.lesson))}a.append(stage,el('p','action',f.video_prompt),el('blockquote','vo',f.vo),sound,det);if(f.still_src&&typeof addPhoto==='function'){addPhoto(a,f.still_src,'scene-preview','AI 情境參考','鏡 '+f.id+'　'+f.title,f.visual)} return a;}
function openComposition(f){$('#viewer-title').textContent=`鏡 ${f.id} / ${interval(f)}`;const image=el('img');image.src=f.composition;image.alt=`鏡 ${f.id} 鏡位示意`;$('#original').replaceChildren(image);$('#notes').replaceChildren(el('h3','',f.title),row('鏡位示意','構圖圖解，非實物照片；商品辨識請切回原圖或點下方參考縮圖。'),row('景別 · 機位 · 運動',`${f.scale} / ${f.angle} / ${f.move}`),row('舞台設計',f.stage),row('動作起落',f.video_prompt),row('旁白',f.vo),row('擬音 / 接剪',f.audio+' / '+f.cut));$('#viewer').showModal();}
if(D.frames.every(f=>f.composition)){$('#visual-switch').classList.remove('hidden');document.body.classList.add('composition-mode');for(const [id,on] of [['show-composition',true],['show-products',false]])$('#'+id).addEventListener('click',()=>{document.body.classList.toggle('composition-mode',on);$('#show-composition').setAttribute('aria-pressed',on);$('#show-products').setAttribute('aria-pressed',!on);});}
const sections=[...new Set(D.frames.map(f=>f.section))];for(const [idx,name] of sections.entries()){const fs=D.frames.filter(f=>f.section===name),sec=el('section','chapter');sec.dataset.section=name;const h=el('div','chapter-head');h.append(el('h2','',String(idx+1).padStart(2,'0')+' / '+name),el('span','',`${tc(fs[0].start)}—${tc(fs.at(-1).end)} / ${fs.length} 鏡`));const grid=el('div','grid');fs.forEach(f=>grid.append(card(f)));sec.append(h,grid);$('#board').append(sec);}
for(const name of ['全部鏡頭',...sections]){const b=el('button','tab',name);b.setAttribute('aria-pressed',name==='全部鏡頭');b.addEventListener('click',()=>{document.querySelectorAll('.tab').forEach(t=>t.setAttribute('aria-pressed',t===b));document.querySelectorAll('.chapter').forEach(s=>s.classList.toggle('hidden',name!=='全部鏡頭'&&s.dataset.section!==name));});$('.tabs').append(b);}
$('.close').addEventListener('click',()=>$('#viewer').close());$('#viewer').addEventListener('click',e=>{if(e.target===$('#viewer')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});$('#print').addEventListener('click',()=>window.print());
$('#overview').addEventListener('click',()=>{const on=document.body.classList.toggle('overview');$('#overview').setAttribute('aria-pressed',on);$('#overview').textContent=on?'展開聲畫':'畫格總覽';});
let printOpen=[];window.addEventListener('beforeprint',()=>{printOpen=[...document.querySelectorAll('.card details')].map(e=>[e,e.open]);printOpen.forEach(([e])=>e.open=true);});window.addEventListener('afterprint',()=>printOpen.forEach(([e,open])=>e.open=open));
</script></body></html>'''


def presenter_html():
    """Add the presenter-only cast surface without changing product HTML."""
    css = r'''
.turn-preview,.scene-preview{display:flex;align-items:center;gap:15px;justify-content:flex-start;width:100%;border:0;border-top:1px solid var(--line);background:#faf8f0;color:var(--ink);padding:9px 12px;font-size:12px;text-align:left}.turn-preview:hover,.scene-preview:hover{background:#e9eee5}.turn-preview img{width:120px;max-width:48%;height:auto}.scene-preview img{width:50%;height:auto}.card{scroll-margin-top:78px}.overview .scene-preview{display:none}.cast-card-open{min-height:140px} .cast-strip .cast-card-open img{object-position:50% 20%;width:94px;height:119px}.cast-strip .cast-card-open{grid-template-columns:94px minmax(0,1fr)}.cast-card-open p{overflow-wrap:anywhere}@media print{.scene-preview,.turn-preview{display:none}}.cast-strip{max-width:1640px;margin:auto;padding:18px 38px 4px;border-bottom:1px solid var(--line)}.cast-strip h2{font-size:15px;font-weight:500;letter-spacing:.1em;margin:0 0 10px}.cast-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px}.cast-card{min-width:0;border:1px solid var(--line);background:#fbfaf4}.cast-card-open{display:grid;grid-template-columns:84px 1fr;gap:12px;width:100%;border:0;padding:9px;background:transparent;color:var(--ink);text-align:left}.cast-card-open:hover{background:#e9eee5}.cast-card-open img{width:84px;height:84px;object-fit:cover;background:#e9e6dc}.cast-card-open h3{font-size:14px;margin:0 0 3px}.cast-card-open p{font-size:11px;line-height:1.45;color:var(--muted);margin:0}.cast-disclaimer{display:block;color:var(--gold)!important;font-size:10px!important;margin-top:5px!important}.cast-tags{display:flex;flex-wrap:wrap;align-items:center;gap:5px;padding:6px 8px;border:1px solid #c9cdbf;border-top:0;background:#f5f5ed;min-height:28px}.cast-tags:empty{display:none}.cast-label{font-size:9px;color:var(--gold);letter-spacing:.08em;margin-right:2px}.cast-tag{border:1px solid #b8c1b3;border-radius:20px;background:#edf1e8;color:var(--ink);font-size:10px;padding:2px 8px}.cast-tag:hover{background:#dce8d8}@media(max-width:600px){.cast-strip{padding:13px 14px 2px}.cast-strip h2{font-size:13px}.cast-cards{grid-template-columns:1fr}.cast-card-open{grid-template-columns:66px 1fr;padding:7px}.cast-card-open img{width:66px;height:66px}.cast-tags{padding:5px 6px}.cast-tag{font-size:9px;padding:2px 6px}}@media print{.cast-strip{padding:5px 0 2px}.cast-strip h2{font-size:11px;margin-bottom:4px}.cast-cards{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}.cast-card-open{grid-template-columns:44px 1fr;gap:6px;padding:4px}.cast-card-open img{width:44px;height:44px}.cast-card-open h3{font-size:10px}.cast-card-open p{font-size:8px}.cast-disclaimer{font-size:7px!important}.cast-tags{padding:3px 5px}.cast-tag{font-size:8px;padding:1px 5px}}
'''
    html = HTML.replace('</style></head>', css + '</style></head>', 1)
    html = html.replace(
        '<main id="board"></main>',
        '<section class="cast-strip" id="cast-board"><h2>人物清單 / AI 虛構角色</h2><div class="cast-cards" id="cast-cards"></div></section><main id="board"></main>',
        1,
    )
    html = html.replace(
        '場景與動作依文字待拍',
        '場景與動作依文字待拍；人物標記可點開核對設定',
        1,
    )
    html = html.replace(
        '真實參考圖只用於辨識商品；畫格為構圖參考，不等於實拍成片或使用授權。',
        '商品參考圖只用於辨識；人物資產圖為 AI 虛構角色設定，不等於客戶證言或實拍成片。',
        1,
    )
    cast_js = r'''
function castById(id){return D.characters.find(c=>c.id===id)}
function characterUses(c){const map=new Map();for(const f of D.frames){for(const r of f.roles||[]){if(r.id!==c.id)continue;if(!map.has(r.use))map.set(r.use,[]);map.get(r.use).push(f.id)}}return [...map].map(([use,ids])=>use+' '+(ids.length===D.frames.length?'全片':ids.join('、'))).join('　')}
function openCharacter(c){const dialog=$('#viewer'),info=D.cast_images[c.portrait];$('#viewer-title').textContent=`人物 ${c.id} / ${c.name}`;const image=el('img');image.src=info.src;image.alt='AI 虛構角色：'+c.name;$('#original').replaceChildren(image);const notes=$('#notes');notes.replaceChildren(el('h3','',c.name),row('人物身份','AI 虛構角色 · 非客戶證言'),row('人物設定',c.description),row('相關鏡號與用途',characterUses(c)),row('原圖檔名',c.image),el('p','notice','本圖為供本片分鏡核對的角色設定圖，不代表客戶、員工或真實人物。'));dialog.showModal();}
function castTags(f){const wrap=el('div','cast-tags');if(!f.roles.length)return wrap;wrap.append(el('span','cast-label','相關人物'));for(const role of f.roles){const c=castById(role.id);if(!c)continue;const button=el('button','cast-tag',`${c.id} · ${c.name} · ${role.use}`);button.setAttribute('aria-label',`鏡 ${f.id}：${role.use}，查看 ${c.name} 的 AI 虛構角色設定`);button.addEventListener('click',()=>openCharacter(c));wrap.append(button);}return wrap;}
const castGrid=$('#cast-cards');for(const c of D.characters){const info=D.cast_images[c.portrait],article=el('article','cast-card'),button=el('button','cast-card-open'),image=el('img');image.src=info.src;image.alt='AI 虛構角色：'+c.name;const copy=el('span');copy.append(el('h3','',`${c.id} · ${c.name}`),el('p','',c.description),el('p','',characterUses(c)),el('p','cast-disclaimer','AI 虛構角色 · 非客戶證言'));button.append(image,copy);button.addEventListener('click',()=>openCharacter(c));article.append(button);if(c.turnaround_src)addPhoto(article,c.turnaround_src,'turn-preview','正面・側面・背面',c.id+' '+c.name+'　角色三視圖',c.description);castGrid.append(article);}
'''
    html = html.replace('function card(f){', cast_js + 'function card(f){', 1)
    html = html.replace('a.append(frame,lens,', 'a.append(frame,castTags(f),lens,', 1)
    return html


PRESENTER_HTML = presenter_html()


def main():
    parser = argparse.ArgumentParser(description='將既有腳本包及逐鏡美術編排轉為單檔離線視覺故事板')
    parser.add_argument('package', type=Path)
    parser.add_argument('--layout', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--supplements',type=Path,help='三視圖及情境圖資料夾')
    parser.add_argument('--portraits', type=Path, help='cast 或舊 presenter 預覽的本片人物圖目錄')
    parser.add_argument('--complete', action='store_true', help='強制完整新版交付規則')
    args = parser.parse_args()
    try:
        package = args.package.resolve()
        output = args.out.resolve()
        require(output.suffix.lower() == '.html', '--out 須為 .html')
        require(output != args.layout.resolve(), '輸出不可覆寫輸入')
        layout = read_json(args.layout)
        data = compile_board(package, layout, args.portraits, args.complete)
        from production_art import supplements
        supplements(data,layout,args.supplements)
        encoded = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
        output.parent.mkdir(parents=True, exist_ok=True)
        template = PRESENTER_HTML if data.get('mode') in ('presenter', 'cast') else HTML
        output.write_text(template.replace('__DATA__', encoded), encoding='utf-8')
        print(f'已生成：{output}\n{len(data["frames"])} 鏡 / {len(data["images"])} 張去重原圖 / {len(data["warnings"])} 項缺圖')
        for warning in data['warnings']:
            print('待拍：'+warning)
        if not data['bound']:
            print('提示：layout 未提供 storyboard_title；相同鏡號的異稿須由編排者核對。')
        return 0
    except (Invalid, OSError, ValueError, TypeError, KeyError, struct.error) as exc:
        print('拒絕生成：'+str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
