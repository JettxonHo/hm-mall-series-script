#!/usr/bin/env python3
"""Export one local, offline brand-approval review page.

The input is a completed film directory produced by the infoAI package.  The
export is deliberately a small allow-list projection of storyboard.json and
the matching visual storyboard payload.  It never sends, collects, or logs a
review response.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import html
import json
import math
import re
import struct
import sys
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


class ReviewError(ValueError):
    """A local input or export contract error."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ReviewError(message)


class _DuplicateKey(ValueError):
    pass


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise _DuplicateKey(f"JSON 重複欄位：{key}")
        value[key] = item
    return value


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError, _DuplicateKey) as exc:
        raise ReviewError(f"無法讀取 JSON：{path.name}（{exc}）") from exc


def nonempty(value: Any, where: str) -> str:
    require(isinstance(value, str) and value.strip(), f"{where} 須為非空文字")
    require("\x00" not in value, f"{where} 含無效字元")
    return value.strip()


def plain_name(value: Any, where: str) -> str:
    name = nonempty(value, where)
    require(name == Path(name).name and name not in (".", ".."), f"{where} 只可為檔名")
    require("/" not in name and "\\" not in name and ":" not in name, f"{where} 不可包含目錄")
    return name


def resolved_dir(path: Path, where: str) -> Path:
    require(not path.is_symlink(), f"{where} 不可為符號鏈接目錄")
    try:
        value = path.resolve(strict=True)
    except OSError as exc:
        raise ReviewError(f"{where} 無法讀取：{path}") from exc
    require(value.is_dir(), f"{where} 不存在：{path}")
    return value


def safe_child(root: Path, name: str, where: str) -> Path:
    """Return a regular direct child without following a link out of root."""
    path = root / name
    require(not path.is_symlink(), f"{where} 不接受符號鏈接檔案：{name}")
    try:
        real = path.resolve(strict=True)
    except OSError as exc:
        raise ReviewError(f"{where} 圖片缺失：{name}") from exc
    require(real.parent == root, f"{where} 路徑超出本片目錄：{name}")
    require(real.is_file(), f"{where} 不是檔案：{name}")
    return real


def image_mime(raw: bytes, where: str) -> tuple[str, int | None, int | None]:
    """Recognise the static formats used by the generated package."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        require(len(raw) >= 24, f"{where} PNG 結構不完整")
        width, height = struct.unpack(">II", raw[16:24])
        require(width > 0 and height > 0, f"{where} 圖片尺寸無效")
        return "image/png", width, height
    if raw.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 2 <= len(raw):
            if raw[pos] != 0xFF:
                pos += 1
                continue
            while pos < len(raw) and raw[pos] == 0xFF:
                pos += 1
            if pos >= len(raw):
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 1:
                continue
            if pos + 2 > len(raw):
                break
            length = int.from_bytes(raw[pos : pos + 2], "big")
            require(length >= 2 and pos + length <= len(raw), f"{where} JPEG 結構損壞")
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                require(pos + 7 <= len(raw), f"{where} JPEG 尺寸缺失")
                height, width = struct.unpack(">HH", raw[pos + 3 : pos + 7])
                require(width > 0 and height > 0, f"{where} 圖片尺寸無效")
                return "image/jpeg", width, height
            pos += length
        raise ReviewError(f"{where} JPEG 結構不完整")
    if raw.startswith(b"RIFF") and len(raw) >= 16 and raw[8:12] == b"WEBP":
        kind = raw[12:16]
        if kind == b"VP8X" and len(raw) >= 30:
            width = 1 + int.from_bytes(raw[24:27], "little")
            height = 1 + int.from_bytes(raw[27:30], "little")
            return "image/webp", width, height
        if kind == b"VP8 " and len(raw) >= 30 and raw[23:26] == b"\x9d\x01\x2a":
            width, height = struct.unpack("<HH", raw[26:30])
            return "image/webp", width & 0x3FFF, height & 0x3FFF
        if kind == b"VP8L" and len(raw) >= 25 and raw[20] == 0x2F:
            bits = int.from_bytes(raw[21:25], "little")
            return "image/webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        return "image/webp", None, None
    raise ReviewError(f"{where} 不是可辨識的 PNG、JPEG 或 WebP")


def data_uri(raw: bytes, mime: str) -> str:
    return "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")


def decode_raster_data(value: Any, where: str) -> tuple[bytes, str, int | None, int | None]:
    """Decode one embedded raster from the matching storyboard payload."""
    text = nonempty(value, where)
    match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", text)
    require(match is not None, f"{where} 必須是內嵌 PNG、JPEG 或 WebP")
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ReviewError(f"{where} 圖片資料無效") from exc
    mime, width, height = image_mime(raw, where)
    require(mime == match.group(1), f"{where} MIME 與圖片內容不一致")
    return raw, mime, width, height


def read_raster(root: Path, filename: str, where: str) -> tuple[bytes, str, int | None, int | None]:
    path = safe_child(root, filename, where)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReviewError(f"{where} 圖片無法讀取：{filename}") from exc
    mime, width, height = image_mime(raw, where)
    expected = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(
        path.suffix.lower()
    )
    require(expected == mime, f"{where} 副檔名與圖片內容不符：{filename}")
    return raw, mime, width, height


def read_svg_data(value: Any, where: str) -> tuple[bytes, str]:
    text = nonempty(value, where)
    prefix = "data:image/svg+xml;base64,"
    require(text.startswith(prefix), f"{where} 必須是離線 SVG 構圖")
    encoded = text[len(prefix) :]
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ReviewError(f"{where} SVG 資料無效") from exc
    require(0 < len(raw) <= 512 * 1024, f"{where} SVG 大小不符")
    require(b"<!" not in raw and b"<?" not in raw, f"{where} 不允許宣告或處理指令")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ReviewError(f"{where} SVG XML 無效") from exc
    require(root.tag.rsplit("}", 1)[-1] == "svg", f"{where} 根節點不是 SVG")
    for node in root.iter():
        require(node.tag.rsplit("}", 1)[-1] != "script", f"{where} 不允許 script")
        for attr, attr_value in node.attrib.items():
            require(not re.search(r"(?:https?|file|javascript|data):|url\s*\(", attr_value, re.I), f"{where} 不允許外部引用")
    # Canonicalise the data URI so no untrusted spelling is copied into output.
    return ET.tostring(root, encoding="utf-8"), "image/svg+xml"


def extract_payload(path: Path) -> dict[str, Any]:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ReviewError(f"無法讀取故事板：{path.name}") from exc
    match = re.search(r"<script\b[^>]*\bid=[\"']payload[\"'][^>]*>(.*?)</script>", source, re.IGNORECASE | re.DOTALL)
    require(match is not None, "故事板沒有可核對的 payload")
    try:
        payload = json.loads(match.group(1), object_pairs_hook=_unique_pairs)
    except (json.JSONDecodeError, _DuplicateKey) as exc:
        raise ReviewError("故事板 payload 不是有效 JSON") from exc
    require(isinstance(payload, dict), "故事板 payload 必須是物件")
    return payload


def locate(root_arg: Path) -> dict[str, Path | None]:
    try:
        root = root_arg.resolve(strict=True)
    except OSError as exc:
        raise ReviewError(f"找不到本片目錄：{root_arg}") from exc
    require(root.is_dir(), f"本片目錄不是資料夾：{root_arg}")
    package = root / "腳本包"
    if (package / "storyboard.json").is_file():
        script = package / "storyboard.json"
    elif (root / "storyboard.json").is_file():
        package = root
        script = root / "storyboard.json"
    else:
        raise ReviewError("本片目錄缺少 腳本包/storyboard.json")
    board = root / "視覺故事板.html"
    if not board.is_file():
        board = package / "視覺故事板.html"
    require(board.is_file(), "本片目錄缺少 視覺故事板.html")
    manifest = root / "製作對照.json"
    if not manifest.is_file():
        manifest = package / "製作對照.json"
    if not manifest.is_file():
        manifest = None
    references: Path | None = package / "參考圖"
    if not references.is_dir():
        references = root / "參考圖"
    if not references.is_dir():
        # Product-free/service scripts are valid without a reference-image
        # directory.  A declared image asset is checked and rejected later.
        references = None
    return {
        "root": root,
        "package": package,
        "script": script,
        "board": board,
        "manifest": manifest,
        "references": references,
        "portraits": root / "AI角色圖",
        "turnarounds": root / "角色三視圖",
        "scenes": root / "情境參考",
    }


def check_shot(shot: Any, index: int, asset_ids: set[str], character_ids: set[str] | None) -> dict[str, Any]:
    require(isinstance(shot, dict), f"腳本第 {index} 鏡不是物件")
    shot_id = nonempty(shot.get("id"), f"腳本第 {index} 鏡號")
    title = nonempty(shot.get("title"), f"鏡 {shot_id} 標題")
    section = nonempty(shot.get("section"), f"鏡 {shot_id} 章節")
    visual = nonempty(shot.get("visual"), f"鏡 {shot_id} 畫面")
    vo = nonempty(shot.get("vo"), f"鏡 {shot_id} 旁白")
    start, end = shot.get("start"), shot.get("end")
    require(type(start) is int and type(end) is int and end > start, f"鏡 {shot_id} 時碼無效")
    assets = shot.get("assets")
    require(isinstance(assets, list) and all(isinstance(item, str) for item in assets), f"鏡 {shot_id} assets 無效")
    require(len(set(assets)) == len(assets), f"鏡 {shot_id} assets 有重複")
    require(set(assets) <= asset_ids, f"鏡 {shot_id} 引用了未登記素材")
    roles = shot.get("roles", [])
    require(isinstance(roles, list), f"鏡 {shot_id} roles 無效")
    clean_roles: list[dict[str, str]] = []
    role_keys: set[tuple[str, str]] = set()
    for role in roles:
        require(isinstance(role, dict), f"鏡 {shot_id} 角色資料無效")
        rid, use = nonempty(role.get("id"), f"鏡 {shot_id} 角色 ID"), nonempty(role.get("use"), f"鏡 {shot_id} 角色用途")
        require(character_ids is None or rid in character_ids, f"鏡 {shot_id} 引用了未登記人物：{rid}")
        require((rid, use) not in role_keys, f"鏡 {shot_id} 有重複角色用途：{rid}")
        role_keys.add((rid, use))
        clean_roles.append({"id": rid, "use": use})
    return {
        "id": shot_id,
        "title": title,
        "section": section,
        "start": start,
        "end": end,
        "visual": visual,
        "vo": vo,
        "assets": assets[:],
        "roles": clean_roles,
    }


def read_script(script_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    script = read_json(script_path)
    require(isinstance(script, dict), "storyboard.json 必須是物件")
    brand = nonempty(script.get("brand"), "品牌")
    series = nonempty(script.get("series"), "系列")
    title = nonempty(script.get("title"), "片名")
    from infoai import validate_infoai, learning_by_shot, brand_gaps
    try:
        validate_infoai(script)
        learning = learning_by_shot(script)
    except (TypeError, KeyError, ValueError) as error:
        raise ReviewError('infoAI 送審前檢查未通過　'+str(error)) from None
    shots_raw = script.get("shots")
    assets_raw = script.get("assets")
    require(isinstance(shots_raw, list) and shots_raw, "storyboard.json 缺少 shots")
    require(isinstance(assets_raw, list), "storyboard.json 缺少 assets")
    assets: dict[str, dict[str, Any]] = {}
    for index, asset in enumerate(assets_raw, 1):
        require(isinstance(asset, dict), f"素材 {index} 不是物件")
        aid = nonempty(asset.get("id"), f"素材 {index} ID")
        require(aid not in assets, f"素材 ID 重複：{aid}")
        name = nonempty(asset.get("name"), f"素材 {aid} 名稱")
        item = {"id": aid, "name": name}
        if asset.get("file") is not None:
            item["file"] = plain_name(asset.get("file"), f"素材 {aid} 圖檔")
        assets[aid] = item
    character_ids: set[str] | None = None
    # Roles are required to be checked against the matching storyboard's cast.
    # The cast itself is loaded from that storyboard below, before shots are
    # projected.  The first pass gathers IDs without trusting descriptions.
    board_like_roles = {
        role.get("id")
        for shot in shots_raw
        if isinstance(shot, dict) and isinstance(shot.get("roles"), list)
        for role in shot["roles"]
        if isinstance(role, dict) and isinstance(role.get("id"), str)
    }
    if board_like_roles:
        character_ids = board_like_roles
    shots: list[dict[str, Any]] = []
    seen: set[str] = set()
    previous_end = 0
    for index, shot in enumerate(shots_raw, 1):
        clean = check_shot(shot, index, set(assets), character_ids)
        require(clean["id"] not in seen, f"鏡號重複：{clean['id']}")
        require(clean["start"] == previous_end, f"鏡 {clean['id']} 時碼沒有連續由 0 開始")
        previous_end = clean["end"]
        seen.add(clean["id"])
        clean["knowledge"] = learning[clean["id"]]
        shots.append(clean)
    if script.get("duration_seconds") is not None:
        require(type(script["duration_seconds"]) is int and script["duration_seconds"] == previous_end, "片長與鏡頭總時碼不一致")
    return {"brand": brand, "series": series, "title": title, "duration": previous_end,
            "brand_gaps":brand_gaps(script),"internal_only":bool(script.get("internal_only"))}, shots, assets


def role_pairs(value: Any, where: str) -> list[dict[str, str]]:
    require(isinstance(value, list), f"{where} 角色資料缺失")
    result: list[dict[str, str]] = []
    for item in value:
        require(isinstance(item, dict), f"{where} 角色資料無效")
        result.append({"id": nonempty(item.get("id"), f"{where} 角色 ID"), "use": nonempty(item.get("use"), f"{where} 角色用途")})
    return result


def check_cast(payload: dict[str, Any], frames: list[dict[str, Any]], paths: dict[str, Path | None]) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    raw_characters = payload.get("characters", [])
    require(isinstance(raw_characters, list), "故事板人物清單無效")
    frame_role_ids = {role["id"] for frame in frames for role in frame["roles"]}
    if not raw_characters:
        require(not frame_role_ids, "鏡頭有角色但故事板缺少人物清單")
        require(payload.get("cast_images", {}) in ({}, None), "故事板有未使用的人物主圖")
        return [], {}
    raw_cast_images = payload.get("cast_images")
    require(isinstance(raw_cast_images, dict), "故事板缺少人物主圖資料")
    portraits = resolved_dir(paths["portraits"], "AI角色圖")  # type: ignore[arg-type]
    turnarounds = paths["turnarounds"]
    if turnarounds.is_dir():
        turnarounds = resolved_dir(turnarounds, "角色三視圖")
    clean: list[dict[str, Any]] = []
    ids: set[str] = set()
    declared_shots: dict[str, list[str]] = {}
    for index, item in enumerate(raw_characters, 1):
        require(isinstance(item, dict), f"人物 {index} 不是物件")
        cid = nonempty(item.get("id"), f"人物 {index} ID")
        require(cid not in ids, f"人物 ID 重複：{cid}")
        ids.add(cid)
        name = nonempty(item.get("name"), f"人物 {cid} 名稱")
        description = nonempty(item.get("description"), f"人物 {cid} 設定")
        image = plain_name(item.get("image"), f"人物 {cid} 主圖")
        raw, mime, width, height = read_raster(portraits, image, f"人物 {cid} 主圖")
        require(mime == "image/png", f"人物 {cid} 主圖必須為 PNG")
        portrait_id = nonempty(item.get("portrait"), f"人物 {cid} 主圖 ID")
        payload_portrait = raw_cast_images.get(portrait_id)
        require(isinstance(payload_portrait, dict), f"人物 {cid} 缺少故事板對應主圖")
        payload_raw, payload_mime, _payload_width, _payload_height = decode_raster_data(
            payload_portrait.get("src"), f"人物 {cid} 故事板主圖"
        )
        require(payload_raw == raw and payload_mime == mime, f"人物 {cid} 主圖與故事板版本不一致")
        if payload_portrait.get("file") is not None:
            require(plain_name(payload_portrait.get("file"), f"人物 {cid} 故事板主圖檔名") == image, f"人物 {cid} 主圖檔名與故事板不一致")
        shot_list = item.get("shots")
        require(isinstance(shot_list, list) and all(isinstance(s, str) for s in shot_list), f"人物 {cid} 鏡號清單無效")
        require(len(set(shot_list)) == len(shot_list), f"人物 {cid} 鏡號清單重複")
        declared_shots[cid] = shot_list[:]
        turnaround_id: str | None = None
        turnaround_media: tuple[bytes, str, int | None, int | None] | None = None
        if item.get("turnaround") is not None:
            require(turnarounds.is_dir(), "本片有角色三視圖但缺少 角色三視圖 目錄")
            turnaround = plain_name(item.get("turnaround"), f"人物 {cid} 三視圖")
            t_raw, t_mime, t_width, t_height = read_raster(turnarounds, turnaround, f"人物 {cid} 三視圖")
            require(t_mime == "image/png", f"人物 {cid} 三視圖必須為 PNG")
            turnaround_src = item.get("turnaround_src")
            t_payload_raw, t_payload_mime, _tw, _th = decode_raster_data(turnaround_src, f"人物 {cid} 故事板三視圖")
            require(t_payload_raw == t_raw and t_payload_mime == t_mime, f"人物 {cid} 三視圖與故事板版本不一致")
            turnaround_id = turnaround
            turnaround_media = (t_raw, t_mime, t_width, t_height)
        else:
            require(item.get("turnaround_src") is None, f"人物 {cid} 故事板有未登記三視圖")
        clean.append({
            "id": cid,
            "name": name,
            "description": description,
            "image_file": image,
            "image_data": (raw, mime, width, height),
            "turnaround_file": turnaround_id,
            "turnaround_data": turnaround_media,
        })
    require(frame_role_ids <= ids, "鏡頭角色不在人物清單")
    for cid in ids:
        actual = [frame["id"] for frame in frames if any(role["id"] == cid for role in frame["roles"])]
        require(actual == declared_shots[cid], f"人物 {cid} 的鏡號清單與逐鏡角色不一致")
    return clean, declared_shots


def compare_script_and_board(script_meta: dict[str, Any], script_shots: list[dict[str, Any]], payload: dict[str, Any]) -> list[dict[str, Any]]:
    for field in ("brand", "series", "title"):
        require(nonempty(payload.get(field), f"故事板 {field}") == script_meta[field], f"腳本與故事板 {field} 不一致")
    require(payload.get("bound") is True, "故事板沒有標記為同片已綁定版本")
    raw_frames = payload.get("frames")
    require(isinstance(raw_frames, list) and len(raw_frames) == len(script_shots), "腳本與故事板鏡頭數量不一致")
    raw_images = payload.get("images")
    require(isinstance(raw_images, dict), "故事板缺少商品參考圖資料")
    frames: list[dict[str, Any]] = []
    for index, (shot, raw) in enumerate(zip(script_shots, raw_frames), 1):
        require(isinstance(raw, dict), f"故事板第 {index} 鏡不是物件")
        sid = nonempty(raw.get("id"), f"故事板第 {index} 鏡號")
        require(sid == shot["id"], f"腳本與故事板鏡號不一致：{sid}")
        require(raw.get("knowledge") == shot["knowledge"], f"鏡 {sid} 知識點與腳本不一致")
        for field in ("start", "end"):
            require(type(raw.get(field)) is int and raw[field] == shot[field], f"鏡 {sid} {field} 與腳本不一致")
        for field in ("title", "visual", "vo"):
            require(nonempty(raw.get(field), f"故事板鏡 {sid} {field}") == shot[field], f"鏡 {sid} {field} 與腳本不一致")
        require(nonempty(raw.get("section"), f"故事板鏡 {sid} 章節") == shot["section"], f"鏡 {sid} 章節與腳本不一致")
        roles = role_pairs(raw.get("roles"), f"故事板鏡 {sid}")
        require(roles == shot["roles"], f"鏡 {sid} 角色與腳本不一致")
        for field in ("scale", "angle", "move", "stage"):
            nonempty(raw.get(field), f"故事板鏡 {sid} {field}")
        composition_raw, _ = read_svg_data(raw.get("composition"), f"鏡 {sid} 構圖")
        panels = raw.get("panels")
        require(isinstance(panels, list) and panels, f"鏡 {sid} 缺少構圖素材")
        clean_panels: list[dict[str, str]] = []
        for panel in panels:
            require(isinstance(panel, dict), f"鏡 {sid} panel 無效")
            aid = nonempty(panel.get("asset"), f"鏡 {sid} panel 素材")
            require(aid in shot["assets"], f"鏡 {sid} panel 使用了未列入腳本的素材：{aid}")
            image_id = panel.get("image")
            if image_id is not None:
                image_id = nonempty(image_id, f"鏡 {sid} panel 圖片 ID")
                require(image_id in raw_images and isinstance(raw_images[image_id], dict), f"鏡 {sid} 缺少故事板對應商品圖")
            clean_panels.append({"asset": aid, "name": nonempty(panel.get("name"), f"鏡 {sid} panel 名稱"), "caption": nonempty(panel.get("caption"), f"鏡 {sid} panel 說明"), "image_id": image_id})
        still = raw.get("still")
        if still is not None:
            still = plain_name(still, f"鏡 {sid} 情境圖")
            still_raw, still_mime, still_width, still_height = decode_raster_data(raw.get("still_src"), f"鏡 {sid} 故事板情境圖")
        else:
            require(raw.get("still_src") is None, f"鏡 {sid} 故事板有未登記情境圖")
            still_raw = still_mime = still_width = still_height = None
        frames.append({
            "id": sid,
            "title": shot["title"],
            "section": shot["section"],
            "start": shot["start"],
            "end": shot["end"],
            "visual": shot["visual"],
            "vo": shot["vo"],
            "knowledge": shot["knowledge"],
            "roles": roles,
            "scale": nonempty(raw["scale"], f"鏡 {sid} 景別"),
            "angle": nonempty(raw["angle"], f"鏡 {sid} 機位"),
            "move": nonempty(raw["move"], f"鏡 {sid} 運鏡"),
            "stage": nonempty(raw["stage"], f"鏡 {sid} 舞台"),
            "panels": clean_panels,
            "composition_raw": composition_raw,
            "still": still,
            "still_data": (still_raw, still_mime, still_width, still_height) if still is not None else None,
        })
    return frames


def check_copy(paths, shots):
    folder = paths["package"]
    script = read_json(paths["script"])
    from delivery import narrative
    for name, desired in (("旁白.txt", "\n\n".join(s['vo'] for s in script['shots'])+"\n"),
                          ("九項成果/06 旁白文稿.txt", "\n\n".join(s['vo'] for s in script['shots'])+"\n"),
                          ("九項成果/02 完整影片腳本.txt", narrative(script))):
        f = folder / name
        require(f.is_file() and not f.is_symlink() and folder.resolve() in f.resolve().parents and
                f.read_text(encoding="utf-8-sig") == desired, name+" 與現有腳本有別，請重新導出。")
    copy = folder / "九項成果/08 storyboard.json"
    require(copy.is_file() and not copy.is_symlink() and folder.resolve() in copy.resolve().parents
            and read_json(copy) == script, "兩份結構化腳本不一致。")
    if paths.get("manifest"):
        manifest = read_json(paths["manifest"])
        actual = manifest.get('shots') if isinstance(manifest,dict) else None
        require(isinstance(actual,list) and len(actual)==len(shots), "製作對照與鏡頭數量不符。")
        for row, shot in zip(actual,shots):
            require(isinstance(row,dict) and all(row.get(field)==value for field,value in shot.items()),
                    '製作對照與腳本有別，請檢查鏡 '+shot['id'])


class Media:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.by_bytes: dict[tuple[str, bytes], str] = {}

    def add(self, raw: bytes, mime: str, kind: str, label: str) -> str:
        key = (mime, raw)
        if key in self.by_bytes:
            return self.by_bytes[key]
        media_id = f"m{len(self.items) + 1:03d}"
        self.by_bytes[key] = media_id
        self.items.append({"id": media_id, "src": data_uri(raw, mime), "kind": kind, "label": label})
        return media_id


def build_data(paths: dict[str, Path | None], version: str) -> dict[str, Any]:
    script_meta, script_shots, asset_map = read_script(paths["script"])  # type: ignore[arg-type]
    payload = extract_payload(paths["board"])  # type: ignore[arg-type]
    frames = compare_script_and_board(script_meta, script_shots, payload)
    # The stand-alone voice script, both exported copies and the shot map
    # must still belong to the current editorial cut.
    check_copy(paths, script_shots)
    chars, declared_shots = check_cast(payload, frames, paths)
    media = Media()

    # Composition SVGs are the only visual-board fields projected directly.
    for frame in frames:
        frame["composition_media"] = media.add(frame.pop("composition_raw"), "image/svg+xml", "composition", f"鏡 {frame['id']} 構圖")

    # Product references are selected only from assets actually named by a shot.
    used_asset_ids: list[str] = []
    for shot in script_shots:
        for aid in shot["assets"]:
            if aid not in used_asset_ids:
                used_asset_ids.append(aid)
    reference_path = paths["references"]
    has_declared_product_images = any("file" in asset_map[aid] for aid in used_asset_ids)
    if has_declared_product_images:
        require(reference_path is not None, "本片有商品參考圖但缺少 參考圖 目錄")
        references = resolved_dir(reference_path, "參考圖")
    else:
        references = None
    assets: list[dict[str, Any]] = []
    product_media: dict[str, str] = {}
    local_asset_bytes: dict[str, tuple[bytes, str, int | None, int | None]] = {}
    for aid in used_asset_ids:
        item = asset_map[aid]
        if "file" in item:
            filename = item["file"]
            raw, mime, width, height = read_raster(references, filename, f"素材 {aid}")  # type: ignore[arg-type]
            local_asset_bytes[aid] = (raw, mime, width, height)
            mid = media.add(raw, mime, "real", item["name"])
            product_media[aid] = mid
            assets.append({"id": aid, "name": item["name"], "kind": "實物參考", "media": mid})
        else:
            assets.append({"id": aid, "name": item["name"], "kind": "另備素材", "media": None})

    # Every product panel must point to the exact bytes embedded by the
    # matching visual storyboard.  This catches a replaced local file even if
    # its filename and dimensions happen to be unchanged.
    board_images = payload["images"]
    for frame in frames:
        for panel in frame["panels"]:
            aid = panel["asset"]
            if panel["image_id"] is None:
                require(aid not in local_asset_bytes, f"鏡 {frame['id']} 商品素材缺少故事板圖像：{aid}")
                continue
            require(aid in local_asset_bytes, f"鏡 {frame['id']} 商品素材缺少本機原圖：{aid}")
            board_image = board_images[panel["image_id"]]
            board_raw, board_mime, _bw, _bh = decode_raster_data(board_image.get("src"), f"鏡 {frame['id']} 故事板商品圖")
            local_raw, local_mime, _lw, _lh = local_asset_bytes[aid]
            require(board_raw == local_raw and board_mime == local_mime, f"鏡 {frame['id']} 商品原圖與故事板版本不一致：{aid}")

    # Cast images are copied from the dedicated per-film directories, not from
    # the internal HTML's cast_images payload.
    people: list[dict[str, Any]] = []
    for person in chars:
        raw, mime, _width, _height = person["image_data"]
        main_media = media.add(raw, mime, "ai-person", f"{person['id']} {person['name']} 主圖")
        turnaround_media = None
        if person["turnaround_data"] is not None:
            t_raw, t_mime, _t_width, _t_height = person["turnaround_data"]
            turnaround_media = media.add(t_raw, t_mime, "ai-turnaround", f"{person['id']} {person['name']} 三視圖")
        people.append({
            "id": person["id"],
            "name": person["name"],
            "description": person["description"],
            "main": main_media,
            "turnaround": turnaround_media,
            "shots": declared_shots[person["id"]],
        })

    # Scene references are only included for frames that declare one.
    scenes = paths["scenes"]
    scene_media: dict[str, str] = {}
    if any(frame["still"] for frame in frames):
        scenes_dir = resolved_dir(scenes, "情境參考")  # type: ignore[arg-type]
    else:
        scenes_dir = None
    scene_assets: list[dict[str, Any]] = []
    for frame in frames:
        if not frame["still"]:
            continue
        filename = frame["still"]
        if filename not in scene_media:
            raw, mime, _width, _height = read_raster(scenes_dir, filename, f"鏡 {frame['id']} 情境圖")  # type: ignore[arg-type]
            expected_raw, expected_mime, _expected_width, _expected_height = frame["still_data"]
            require(raw == expected_raw and mime == expected_mime, f"鏡 {frame['id']} 情境圖與故事板版本不一致")
            scene_media[filename] = media.add(raw, mime, "ai-scene", f"鏡 {frame['id']} 情境參考")
        frame["scene_media"] = scene_media[filename]
        existing = next((entry for entry in scene_assets if entry["media"] == frame["scene_media"]), None)
        if existing is None:
            scene_assets.append({"media": frame["scene_media"], "shots": [frame["id"]]})
        else:
            existing["shots"].append(frame["id"])

    # Project only the public-facing fields.  In particular, no source,
    # prompt, review, audit, URL, or original-table fields are copied.
    clean_frames = []
    for frame in frames:
        clean_panels = [{key: panel[key] for key in ("asset", "name", "caption")} for panel in frame["panels"]]
        clean_frame = {
            key: frame[key]
            for key in ("id", "title", "section", "start", "end", "visual", "vo", "roles", "scale", "angle", "move", "stage", "composition_media", "scene_media", "knowledge")
            if key in frame
        }
        clean_frame["panels"] = clean_panels
        clean_frames.append(clean_frame)
    return {
        "brand": script_meta["brand"],
        "series": script_meta["series"],
        "title": script_meta["title"],
        "version": version,
        "duration": script_meta["duration"],
        "brand_gaps": script_meta["brand_gaps"],
        "internal_only": script_meta["internal_only"] or bool(script_meta["brand_gaps"]),
        "frames": clean_frames,
        "assets": assets,
        "people": people,
        "scene_assets": scene_assets,
        "media": media.items,
    }


def js_json(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return encoded.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-HK">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline';script-src 'unsafe-inline';connect-src 'none';font-src 'none';base-uri 'none';form-action 'none'">
<title>__DOCUMENT_TITLE__</title>
<style>
:root{--ink:#213d35;--muted:#65736d;--paper:#f7f5ef;--card:#fffefa;--line:#dcded5;--gold:#9a6330;--soft:#e9eee7;--warn:#fff2df;color-scheme:light}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang HK","Noto Sans TC",sans-serif}a{color:inherit}header,main,footer{width:min(1120px,100%);margin:0 auto}header{padding:35px 24px 28px;border-bottom:1px solid var(--line)}.eyebrow{font:11px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.12em;color:var(--gold)}h1{font:500 clamp(27px,5vw,48px)/1.27 "Songti TC","Noto Serif TC",serif;margin:12px 0 8px;letter-spacing:.02em}h1 span{font-size:.72em;color:var(--ink)}.edition{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;color:var(--muted);font-size:13px}.badge{display:inline-block;padding:4px 10px;border:1px solid #c99458;border-radius:99px;background:var(--warn);color:#7c4a22;font-size:12px;font-weight:600;letter-spacing:.06em}.notice{margin:17px 0 0;padding:12px 14px;border-left:3px solid var(--gold);background:#eef1e9;color:#40584d;font-size:13px}.nav{position:sticky;top:0;z-index:5;background:#f7f5eff2;border-bottom:1px solid var(--line);backdrop-filter:blur(8px)}.nav-inner{width:min(1120px,100%);margin:auto;padding:9px 24px;display:flex;gap:8px;overflow-x:auto}.nav a{white-space:nowrap;text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:5px 12px;color:var(--muted);font-size:12px}.nav a:hover,.nav a:focus-visible{border-color:var(--ink);color:var(--ink);outline:none}main{padding:0 24px 46px}.section{padding-top:30px;scroll-margin-top:63px}.section-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;border-bottom:1px solid var(--line);padding-bottom:8px;margin-bottom:14px}.section-head h2{margin:0;font:500 20px/1.4 "Songti TC","Noto Serif TC",serif;letter-spacing:.08em}.section-head small{color:var(--muted);font-size:11px}.shot{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 17px;margin:0 0 14px;box-shadow:0 3px 14px #314a4010}.shot-top{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}.shot-num{font:700 18px/1 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--gold)}.shot-time{margin-left:auto;color:var(--muted);font:12px ui-monospace,SFMono-Regular,Menlo,monospace}.shot h3{margin:6px 0 12px;font-size:18px;line-height:1.45}.label{display:block;color:var(--gold);font:10px/1.3 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.08em;margin-bottom:3px}.copy{margin:0 0 12px;white-space:pre-wrap;overflow-wrap:anywhere}.vo{margin:0;border-left:3px solid #aabb9f;padding:7px 11px;background:#f3f6ef;white-space:pre-wrap;overflow-wrap:anywhere}.storyboard-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:15px}.board-card{min-width:0;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}.board-card .composition{display:block;width:100%;background:#eaeae3;border:0;border-bottom:1px solid var(--line)}.composition img{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:contain}.board-body{padding:13px 15px}.board-body h3{margin:3px 0 9px;font-size:16px;line-height:1.45}.camera{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;margin:8px 0 11px}.camera div{background:var(--soft);padding:6px 7px;min-width:0}.camera b{display:block;font-size:10px;color:var(--muted);font-weight:500}.camera span{display:block;font-size:12px;overflow-wrap:anywhere}.roles{display:flex;flex-wrap:wrap;gap:5px;margin:10px 0;color:#3e5c4d}.role{padding:3px 8px;border-radius:99px;background:#e9f0e6;border:1px solid #c7d6c3;font-size:11px}.stage{padding-top:9px;border-top:1px solid var(--line);font-size:12px;color:#52655d;white-space:pre-wrap}.scene{display:block;margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}.scene img{display:block;width:100%;max-height:400px;object-fit:contain;background:#f0eee6}.scene small{display:block;margin-top:5px;color:#86542b;font-size:11px}.panel-list{display:flex;flex-wrap:wrap;gap:5px;margin-top:12px}.panel-label{padding:3px 7px;background:#f0eee7;color:#52655d;border-radius:4px;font-size:10px}.assets-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}.asset{background:var(--card);border:1px solid var(--line);border-radius:9px;overflow:hidden;min-width:0}.asset img{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#f1efe8}.asset-copy{padding:10px 11px}.asset-copy h3{font-size:14px;line-height:1.45;margin:0 0 3px;overflow-wrap:anywhere}.asset-copy p{margin:0;color:var(--muted);font-size:11px;line-height:1.55;overflow-wrap:anywhere}.asset-kind{color:var(--gold)!important;font-size:10px!important;letter-spacing:.05em}.asset-empty{min-height:110px;padding:14px;background:#f2f0e9;display:flex;align-items:center}.reply{margin-top:32px;padding:16px 18px;background:#f0f3eb;border:1px solid #d6dfcf;border-radius:9px}.reply h2{margin:0 0 8px;font-size:17px}.reply p{margin:6px 0;font-size:13px}.reply q{quotes:"「" "」"}.final-note{margin:17px 0 0;color:var(--muted);font-size:12px}.footer{border-top:1px solid var(--line);padding:20px 24px 30px;color:var(--muted);font-size:11px;line-height:1.7}.footer p{margin:3px 0}@media(max-width:700px){body{font-size:14px}header{padding:26px 15px 22px}main{padding:0 14px 34px}.nav-inner{padding:8px 12px}.section{padding-top:24px;scroll-margin-top:58px}.section-head h2{font-size:17px}.section-head small{font-size:10px}.shot{padding:13px 13px;margin-bottom:11px;border-radius:8px}.shot h3{font-size:16px;margin-bottom:9px}.shot-time{margin-left:0;width:100%}.storyboard-grid{grid-template-columns:1fr;gap:11px}.board-body{padding:12px 13px}.camera{grid-template-columns:repeat(3,1fr)}.assets-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.asset-copy{padding:8px 9px}.asset-copy h3{font-size:12px}.asset-copy p{font-size:10px}.reply{padding:13px 14px;margin-top:24px}}@media(max-width:370px){.assets-grid{grid-template-columns:1fr}.camera{gap:3px}.camera div{padding:5px}.camera span{font-size:11px}}
.asset img{object-fit:contain}.asset-copy p,.asset-kind{font-size:12px!important}.asset-copy h3{font-size:14px}.reply p{font-size:15px}.shot-num,.shot-time{line-height:1.25}.nav-inner a{white-space:nowrap}.shot-time{width:auto;margin-left:auto}.shot-top{align-items:baseline}.shot-num{font-size:17px}.asset img{background:#f6f3ec;max-height:none;height:auto;aspect-ratio:1}.reply{scroll-margin-top:58px}.final-note{line-height:1.65}
@media(max-width:480px){.nav-inner{padding:8px;gap:5px;flex-wrap:wrap;justify-content:start}.nav-inner a{font-size:12px;padding:6px 8px}.section,.reply{scroll-margin-top:90px}.board-body .label,.asset-kind{font-size:12px!important}}
</style>
</head>
<body>
<header>
  <div class="eyebrow">HM MALL　/　品牌送審稿</div>
  <h1>__BRAND__<br><span>__SERIES__　·　__TITLE__</span></h1>
  <div class="edition"><span class="badge">供品牌方審批</span><span>版本 __VERSION__</span><span>計劃 __DURATION__ 秒</span></div>
  <p class="notice">請一併審閱這個版本的腳本、Storyboard 和資產圖。待品牌方明確同意三項內容後，製作團隊才會開始製作影片。</p>
</header>
<nav class="nav" aria-label="送審內容導航"><div class="nav-inner"><a href="#script">完整腳本</a><a href="#storyboard">Storyboard</a><a href="#assets">本片資產圖</a><a href="#reply">回覆文字範例</a></div></nav>
<main>
  <section class="section" id="script"><div class="section-head"><h2>完整腳本</h2><small>時碼 · 畫面 · 旁白</small></div><div id="script-list"></div></section>
  <section class="section" id="storyboard"><div class="section-head"><h2>Storyboard</h2><small>逐鏡構圖 · 運鏡 · 角色</small></div><div class="storyboard-grid" id="board-list"></div></section>
  <section class="section" id="assets"><div class="section-head"><h2>本片資產圖</h2><small>實物參考 · AI 角色 · AI 情境</small></div><div class="assets-grid" id="asset-list"></div></section>
  <section class="reply" id="reply"><h2>回覆文字範例</h2><p>如需修改，請註明片名、版本、鏡號或圖片名稱，並說明希望調整的地方。團隊會更新版本，再將三項材料一併送審。</p><p>如三項均無需修改，可回覆以下文字。</p><p><q>《__TITLE__》__VERSION__ 的完整腳本、Storyboard 和資產圖三項均同意，可按此版本製作影片。</q></p><p class="final-note">請直接回覆聯絡人。本頁不會自動傳送意見。</p></section>
</main>
<footer class="footer"><p>HM MALL　／　供品牌方審批　·　__VERSION__</p><p>如有修改，須重新確認新版，其他影片分開審批。</p></footer>
<script id="review-data" type="application/json">__DATA__</script>
<script>
'use strict';
const D=JSON.parse(document.getElementById('review-data').textContent),MEDIA=Object.fromEntries(D.media.map(m=>[m.id,m.src]));
const $=s=>document.querySelector(s), el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
const time=s=>String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');
const interval=f=>time(f.start)+'—'+time(f.end)+'　'+(f.end-f.start)+'秒';
function label(name,value){const d=el('div','');d.append(el('b','label',name),el('span','',value));return d;}
function image(src,alt){const n=el('img');n.src=MEDIA[src];n.alt=alt;n.loading='lazy';return n;}
function lessons(root,f){for(const p of f.knowledge||[]){root.append(label('infoAI 知識點 '+String(p.number).padStart(2,'0')+'　'+time(p.at)+'　'+p.topic, p.lesson))}}
for(const f of D.frames){
  const s=el('article','shot');const top=el('div','shot-top');top.append(el('span','shot-num',f.id),el('span','shot-time',interval(f)));s.append(top,el('h3','',f.title),label('畫面',f.visual),label('旁白',f.vo));lessons(s,f);$('#script-list').append(s);
}
const people=Object.fromEntries(D.people.map(p=>[p.id,p]));
for(const f of D.frames){
  const card=el('article','board-card'),body=el('div','board-body'),composition=el('div','composition');composition.append(image(f.composition_media,'鏡 '+f.id+' 構圖示意'));card.append(composition);body.append(el('div','shot-top',f.id+'　'+interval(f)),el('h3','',f.title));
  const camera=el('div','camera');camera.append(label('景別',f.scale),label('機位',f.angle),label('運鏡',f.move));body.append(camera);
  const roles=el('div','roles');if(f.roles.length){for(const r of f.roles){const p=people[r.id];roles.append(el('span','role',p?p.name+' · '+r.use:r.id+' · '+r.use));}}else{roles.append(el('span','role','無人物'));}body.append(roles);
  lessons(body,f);body.append(label('畫面調度',f.stage));const panels=el('div','panel-list');for(const p of f.panels)panels.append(el('span','panel-label',p.name===p.caption?p.name:p.name+' · '+p.caption));body.append(panels);
  if(f.scene_media){const scene=el('div','scene');scene.append(image(f.scene_media,'鏡 '+f.id+' AI 情境參考'),el('small','', 'AI 情境參考 · 鏡 '+f.id));body.append(scene);}card.append(body);$('#board-list').append(card);
}
const linked=new Map(),noPhoto=[];
for(const a of D.assets){if(!a.media){noPhoto.push(a.name);continue}if(!linked.has(a.media)){linked.set(a.media,{...a})}else{const prior=linked.get(a.media);if(!prior.name.includes(a.name))prior.name+=' · '+a.name}}
for(const a of linked.values()){const card=el('article','asset');if(a.media)card.append(image(a.media,a.name+' 實物參考'));const copy=el('div','asset-copy');copy.append(el('h3','',(/^[A-Z]{1,5}[0-9]+$/.test(a.id)?a.id+' · ':'')+a.name),el('p','asset-kind',a.kind));card.append(copy);$('#asset-list').append(card);}
if(noPhoto.length){const note=el('p','final-note','另備道具與圖解　'+noPhoto.join('、'));document.getElementById('assets').append(note)}
for(const p of D.people){const card=el('article','asset');card.append(image(p.main,p.name+' 角色主圖'));const copy=el('div','asset-copy');copy.append(el('h3','',p.id+' · '+p.name),el('p','asset-kind','AI 角色主圖 · 非實物'),el('p','',p.description),el('p','', '對應鏡號：'+p.shots.join('、')));card.append(copy);$('#asset-list').append(card);if(p.turnaround){const t=el('article','asset');t.append(image(p.turnaround,p.name+' 三視圖'));const tc=el('div','asset-copy');tc.append(el('h3','',p.id+' · '+p.name+' 三視圖'),el('p','asset-kind','AI 角色三視圖 · 非實物'));t.append(tc);$('#asset-list').append(t);}}
for(const s of D.scene_assets){const card=el('article','asset');card.append(image(s.media,'AI 情境參考'));const copy=el('div','asset-copy');copy.append(el('h3','', '鏡 '+s.shots.join('、')+' · AI 情境參考'),el('p','asset-kind','AI 情境圖 · 非實物'),el('p','', '按需提供的拍攝情境參考'));card.append(copy);$('#asset-list').append(card);}
</script>
</body>
</html>
'''


def render(data: dict[str, Any]) -> str:
    title = "｜".join([data["brand"], data["series"], data["title"], data["version"], "品牌送審稿"])
    replacements = {
        "__DOCUMENT_TITLE__": html.escape(title, quote=True),
        "__BRAND__": html.escape(data["brand"]),
        "__SERIES__": html.escape(data["series"]),
        "__TITLE__": html.escape(data["title"]),
        "__VERSION__": html.escape(data["version"]),
        "__DURATION__": str(data["duration"]),
        "__DATA__": js_json(data),
    }
    output = HTML_TEMPLATE
    if data.get("internal_only"):
        missing=html.escape('、'.join(data["brand_gaps"]))
        reason=(missing+'仍欠本系列直接依據。通識只解釋一般原理。') if missing else '現有資料限內部使用。'
        output=re.sub(r'<p class="notice">.*?</p>', '<p class="notice">內部核對稿　'+reason+
                      '補證及核實使用權後才可正式送審。</p>',output,count=1)
        output=output.replace('品牌送審稿','內部核對稿')
        replacements['__DOCUMENT_TITLE__']=html.escape('｜'.join([data['brand'],data['series'],data['title'],data['version'],'內部核對稿']),quote=True)
        output=re.sub(r'<section class="reply" id="reply">.*?</section>',
                      '<section class="reply" id="reply"><h2>核對事項</h2><p>請提供對應款式的來源或紀錄，並按鏡號核對說法。此稿未獲製作批准。</p></section>',output,count=1)
        output=output.replace("回覆文字範例","核對事項").replace("供品牌方審批","內部核對稿")
    return re.sub(r"__[A-Z_]+__", lambda match: replacements.get(match[0], match[0]), output)


def export(input_dir: Path, version: str, out: Path) -> dict[str, Any]:
    version = nonempty(version, "版本")
    require("\r" not in version and "\n" not in version and "\x00" not in version, "版本不可含換行或控制字元")
    require(out.suffix.lower() == ".html", "--out 須為新的 .html")
    paths = locate(input_dir)
    root = paths["root"]
    try:
        out_resolved = out.resolve(strict=False)
    except OSError as exc:
        raise ReviewError(f"輸出路徑無法解析：{out}") from exc
    require(out_resolved != root and root not in out_resolved.parents, "輸出不可寫入本片完整目錄")
    require(not out.exists() and not out.is_symlink(), f"輸出已存在，為免覆蓋請改用新檔案：{out}")
    data = build_data(paths, version)
    text = render(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    except FileExistsError as exc:
        raise ReviewError(f"輸出已存在，為免覆蓋請改用新檔案：{out}") from exc
    return {"out": str(out), "internal_only":data["internal_only"], "title": data["title"], "version": version, "frames": len(data["frames"]), "assets": len(data["assets"]), "people": len(data["people"]), "bytes": len(text.encode("utf-8"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="將同片名、同版本的完整腳本和故事板匯出為離線品牌審批預覽")
    parser.add_argument("film_dir", type=Path, help="已完成的單片完整目錄")
    parser.add_argument("--version", required=True, help="非空版本，例如 V01")
    parser.add_argument("--out", required=True, type=Path, help="新的 .html 輸出檔，不可覆蓋既有檔案")
    args = parser.parse_args(argv)
    try:
        result = export(args.film_dir, args.version, args.out)
    except (ValueError, OSError, TypeError, KeyError, struct.error) as exc:
        print("拒絕生成：" + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
