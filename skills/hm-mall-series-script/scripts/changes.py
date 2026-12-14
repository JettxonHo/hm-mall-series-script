"""Detect changed evidence on re-export without copying the enterprise's raw answers into the handoff."""
import hashlib
import json
import re
import unicodedata


def source_state(src):
    # Per-location content IDs: formatting-only changes don't invalidate the script.
    # Do not include the raw contact list or unpublished answers in storyboard.json.
    rows={}
    for key,row in src.get("fields",{}).items():
        if key not in ("資料確認人","產品負責部門"):
            rows.setdefault(row["ref"],[]).append([key,row.get("value"),row.get("extra")])
    for group in ("products","brief","links","materials"):
        for row in src.get(group,[]):
            rows.setdefault(row["ref"],[]).append(row)
    if src.get("material_use"):
        row=src['material_use']
        rows.setdefault(row["ref"],[]).append(row['scope'])
    result={}
    for ref,values in rows.items():
        raw=unicodedata.normalize("NFC",json.dumps(values,sort_keys=True,ensure_ascii=False))
        result[ref]=hashlib.blake2s(raw.encode("utf-8"),digest_size=16).hexdigest()
    return result


def stale(source,plan):
    recorded=plan.get("source_state")
    if recorded is None:return []
    if not isinstance(recorded,dict):
        raise ValueError("Invalid source_state")
    now=source_state(source)
    changed=[]
    for ref in sorted(set(recorded)|set(now)):
        if now.get(ref)==recorded.get(ref):continue
        ids=[str(s.get('id','?')) for s in plan.get("shots",[]) if ref in s.get("refs",[])]
        relevant='鏡號 '+ '、'.join(ids) if ids else '請核對整體選題、商品範圍及使用權'
        changed.append(f'{ref} 原始資料已變更，{relevant}。')
    return changed


def voice_density(vo,seconds,language):
    """Only estimate a density when this language is supported. It is never a timing guarantee."""
    if not re.search(r'粵|粤|廣東|广东|中文|漢語|汉语|國語|国语|普通[話话]|Cantonese|Mandarin|Chinese|^zh(?:$|[-_])',language,re.I):
        return None
    if any(c.isalpha() and not (0x3400<=ord(c)<=0x9fff or "LATIN" in unicodedata.name(c,"")) for c in vo):return None
    words=re.findall(r'[\u3400-\u9fff]|[^\W_]+?(?=[\u3400-\u9fff]|[\W_]|$)',vo,re.UNICODE)
    return len(words)/max(1,seconds) if words else None
