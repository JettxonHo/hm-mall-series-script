"""Check the infoAI script contract without network calls or rewriting copy.

Only declared provenance, timeline placement and quoted copy can be checked
mechanically. A person must confirm teaching quality, facts, rights and footage.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

TASKS = {
    'origin': '產品來歷',
    'inputs': '原料、材質或構成',
    'process': '製作或交付過程',
    'benefit': '產品本身的優點',
    'comparison': '外部產品比較',
}
ORIGIN_TASKS = ('origin', 'inputs', 'process')
SCOPES = {'general', 'product', 'comparison', 'observation'}
PHASES = (('產品溯源', 0, 60), ('產品優點', 60, 140), ('對比優勢', 140, 200))
REQUIRED = {'tasks', 'scope', 'quote', 'show', 'sources'}
KNOWLEDGE = {'at', 'topic', 'lesson'}
_PLACEHOLDERS = {
    '-', '—', '...', '…', 'tbd', 'todo', 'n/a', 'na', 'null', 'none',
    '待定', '待確認', '待确定', '待核實', '待核实', '待補', '待补', '待填',
    '待補充', '待补充', '未提供', '不詳', '不详', '略', '示例', '範例',
    'placeholder', 'sample', 'example', '知識點', '知识点',
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _text(value, where):
    _require(isinstance(value, str) and bool(value.strip()), where + '須填實際文字。')
    normalized = unicodedata.normalize('NFKC', value).strip().casefold()
    _require(normalized not in _PLACEHOLDERS and any(c.isalnum() for c in normalized),
             where + '不能使用空白或佔位文字。')
    return value


def _norm(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    return ''.join(c for c in value if c.isalnum())


def _texts(value, where, *, empty=False):
    _require(isinstance(value, list) and (empty or bool(value)), where + '須為文字陣列。')
    for item in value:
        _text(item, where)
    _require(len(value) == len(set(value)), where + '不可重複登記。')
    return value


def _url(value, where):
    _text(value, where)
    try:
        parts = urlsplit(value)
        host = parts.hostname
        _ = parts.port
    except (ValueError, TypeError):
        raise ValueError(where + '須為有效公開 HTTP(S) 網址。') from None
    _require(parts.scheme in ('http', 'https') and bool(host)
             and not parts.username and not parts.password
             and not any(c.isspace() for c in value),
             where + '須為有效公開 HTTP(S) 網址。')
    return value


def _clock(seconds):
    return f'{seconds // 60:02d}:{seconds % 60:02d}'


def _source_index(source, plan):
    """Return factual workbook rows, declared product rows and known locations."""
    if source is None:
        state = plan.get('source_state')
        _require(isinstance(state, dict) and bool(state),
                 'infoAI 獨立復核需要 source_state；請先由 Excel 完整導出。')
        for ref, digest in state.items():
            _text(ref, 'source_state 位置')
            _text(digest, 'source_state 記錄')
        return {}, {}, set(state)
    _require(isinstance(source, dict), 'infoAI 原表資料須為物件。')
    fields = source.get('fields', {})
    _require(isinstance(fields, dict), 'infoAI 原表 fields 須為物件。')
    rows = {}
    product_rows = {}
    collections = [list(fields.values())]
    for key in ('products', 'brief', 'links', 'materials'):
        value = source.get(key, [])
        _require(isinstance(value, list), f'infoAI 原表 {key} 須為陣列。')
        collections.append(value)
    for collection in collections:
        for row in collection:
            _require(isinstance(row, dict), 'infoAI 原表資料列須為物件。')
            ref = _text(row.get('ref'), 'infoAI 原表位置')
            rows.setdefault(ref, []).append(row)
    for row in source.get('products', []):
        sku = row.get('sku')
        if sku:
            _text(sku, 'infoAI 原表貨號')
            _require(sku not in product_rows, 'infoAI 原表有重複貨號 ' + sku)
            product_rows[sku] = row['ref']
    return rows, product_rows, set(rows)


def _row_supported(rows, ref, where):
    if not rows:  # Exported package carries source_state, not raw private answers.
        return
    for row in rows.get(ref, []):
        _require(not row.get('unverified'), where + '引用了標為未核實的原表資料 ' + ref)
        values = [row[k] for k in ('value', 'name', 'url', 'text')
                  if isinstance(row.get(k), str) and row[k].strip()]
        _require(values, where + '原表位置缺少可用內容 ' + ref)
        _require(not any(re.fullmatch(r"(?:待確認|未確認|待核實|未核實|待提供|待定|待确定|未核实|待核实|缺資料|TBD)[。.!！ ]*",v.strip(),re.I) for v in values),
                 where+'原表位置只有佔位文字 '+ref)
        _require(any(unicodedata.normalize('NFKC', v).strip().casefold() not in _PLACEHOLDERS
                     for v in values), where + '原表位置只有佔位文字 ' + ref)


def _public_sources(plan):
    public = {}
    entries = plan.get('sources', [])
    _require(isinstance(entries, list), 'infoAI 公開來源 sources 須為陣列。')
    for source in entries:
        _require(isinstance(source, dict), 'infoAI 每項公開來源須為物件。')
        u = _url(source.get('url'), 'infoAI 公開來源網址')
        _text(source.get('name'), 'infoAI 公開來源名稱')
        _text(source.get('scope'), 'infoAI 公開來源適用範圍')
        # Several scopes may intentionally share the same page.
        public.setdefault(u, []).append(source)
    comp = plan.get('comparison')
    _require(isinstance(comp, dict), 'infoAI 外部比較須提供 comparison 物件。')
    u = _url(comp.get('url'), 'infoAI 對照品網址')
    _text(comp.get('other'), 'infoAI 對照品名稱')
    for key in ('basis', 'conditions', 'limit'):
        _text(comp.get(key), 'infoAI 比較 ' + key)
    return public, comp, u


def _own_context(plan, shot, assets, product_rows, where):
    """Use explicit asset identity; a prop or generic diagram is insufficient."""
    own = [assets[x] for x in shot['assets'] if assets[x].get('sku')]
    if own:
        for asset in own:
            sku = asset['sku']
            if product_rows:
                _require(sku in product_rows, where + '本方貨號不在原表 ' + sku)
                _require(product_rows[sku] in shot['refs'],
                         where + '缺少本方貨號的原表位置 ' + product_rows[sku])
        return own
    if plan.get('coverage'):
        return []
    # Services without SKUs can identify their own named offering in copy.
    names = [plan.get(k) for k in ('brand', 'series') if isinstance(plan.get(k), str)]
    text = '\n'.join(shot.get(k, '') for k in ('vo', 'visual'))
    direct = [name for name in names if name.strip() and name in text]
    named = [assets[x] for x in shot['assets']
             if assets[x].get('kind') in ('screen', 'product', 'photo')
             and assets[x]['id'] != plan['comparison']['asset']
             and any(name and name in assets[x].get('name', '') for name in names)]
    if named:
        return named
    return [{'name': name} for name in direct]


def brand_gaps(plan) -> list[str]:
    """List origin tasks with no product-specific entry in the origin chapter.

    Call validate_infoai first when accepting data from outside the current
    authoring process. This helper reports coverage, not truth or approval.
    """
    _require(isinstance(plan, dict), 'infoAI 計劃須為物件。')
    shots = plan.get('shots')
    _require(isinstance(shots, list), 'infoAI shots 須為陣列。')
    found = set()
    for shot in shots:
        _require(isinstance(shot, dict), 'infoAI 鏡頭須為物件。')
        infos = shot.get('info', [])
        _require(isinstance(infos, list), 'infoAI 每鏡 info 須為陣列。')
        for item in infos:
            _require(isinstance(item, dict), 'infoAI 每項 info 須為物件。')
            tasks = item.get('tasks')
            _require(isinstance(tasks, list) and all(isinstance(t, str) for t in tasks),
                     'infoAI tasks 須為文字陣列。')
            if shot.get('section') == '產品溯源' and item.get('scope') == 'product':
                found.update(tasks)
    return [TASKS[task] for task in ORIGIN_TASKS if task not in found]


def validate_infoai(plan, source=None) -> list[str]:
    """Validate declared teaching/evidence coverage and return review notes.

    No I/O, no mutation. Wrong or missing required data raises ValueError.
    Passing this check never grants brand approval or verifies factual truth.
    """
    _require(isinstance(plan, dict), 'infoAI 計劃須為物件。')
    rows, product_rows, known_refs = _source_index(source, plan)
    public, comparison, comparison_url = _public_sources(plan)
    raw_assets = plan.get('assets')
    _require(isinstance(raw_assets, list) and bool(raw_assets), 'infoAI 須提供素材清單。')
    assets = {}
    for asset in raw_assets:
        _require(isinstance(asset, dict), 'infoAI 素材須為物件。')
        aid = _text(asset.get('id'), 'infoAI 素材 ID')
        _require(aid not in assets, 'infoAI 重複素材 ' + aid)
        _text(asset.get('name'), 'infoAI 素材名稱')
        if asset.get('sku') is not None:
            _text(asset['sku'], 'infoAI 素材貨號')
        assets[aid] = asset
    other_id = _text(comparison.get('asset'), 'infoAI 對照素材 ID')
    _require(other_id in assets and not assets[other_id].get('sku'),
             'infoAI 對照品必須使用獨立的外部素材。')
    coverage = plan.get('coverage', [])
    _texts(coverage, 'infoAI 系列貨號 coverage', empty=True)
    shots = plan.get('shots')
    _require(isinstance(shots, list) and bool(shots), 'infoAI 缺少逐鏡腳本。')
    used_ids = set()
    keys = set()
    lessons = set()
    topics_seen = {}
    quotes = set()
    moments = []
    teaching = []
    covered = set()
    previous_end = 0
    for shot in shots:
        _require(isinstance(shot, dict), 'infoAI 鏡頭須為物件。')
        sid = _text(shot.get('id'), 'infoAI 鏡號')
        _require(sid not in used_ids, 'infoAI 重複鏡號 ' + sid)
        used_ids.add(sid)
        where = '鏡 ' + sid + ' infoAI '
        start, end = shot.get('start'), shot.get('end')
        _require(type(start) is int and type(end) is int
                 and start == previous_end and end > start,
                 where + '時碼須從 00:00 連續遞增。')
        phase = next((name for name, lo, hi in PHASES if lo <= start < end <= hi), None)
        _require(phase is not None and shot.get('section') == phase,
                 where + f'{_clock(start)}–{_clock(end)} 超出章節範圍或章節名稱有誤。')
        previous_end = end
        _text(shot.get('vo'), where + '旁白')
        _text(shot.get('visual'), where + '畫面')
        refs = _texts(shot.get('refs'), where + '原表 refs', empty=True)
        _require(set(refs) <= known_refs, where + '含未知原表位置 ' + '、'.join(sorted(set(refs) - known_refs)))
        shot_assets = _texts(shot.get('assets'), where + '素材 assets', empty=True)
        _require(set(shot_assets) <= set(assets), where + '含未知素材。')
        for aid in shot_assets:
            sku = assets[aid].get('sku')
            if sku:
                _require(sku in coverage, where + '素材貨號不在系列範圍 ' + sku)
                if source is not None:
                    _require(sku in product_rows and product_rows[sku] in refs,
                             where + '素材貨號與原表位置不一致 ' + sku)
        entries = shot.get('info', [])
        _require(isinstance(entries, list), where + 'info 須為陣列。')
        for entry_no, entry in enumerate(entries, 1):
            tag = where + f'第 {entry_no} 項'
            _require(isinstance(entry, dict), tag + '須為物件。')
            present = set(entry)
            _require(REQUIRED <= present and present <= REQUIRED | KNOWLEDGE,
                     tag + '欄位須包含 tasks、scope、quote、show、sources；知識點另填 at、topic、lesson。')
            tasks = _texts(entry.get('tasks'), tag + ' tasks', empty=True)
            _require(set(tasks) <= set(TASKS), tag + '含未知內容任務。')
            scope = entry.get('scope')
            _require(isinstance(scope, str) and scope in SCOPES, tag + '適用範圍 scope 無效。')
            has_knowledge = bool(present & KNOWLEDGE)
            _require(not has_knowledge or KNOWLEDGE <= present,
                     tag + 'at、topic、lesson 必須一起填寫。')
            _require(has_knowledge or bool(tasks), tag + '須登記內容任務或知識點。')
            quote = _text(entry.get('quote'), tag + '旁白摘句')
            show = _text(entry.get('show'), tag + '畫面摘句')
            _require(quote in shot['vo'], tag + '旁白摘句必須是本鏡 vo 的連續原句。')
            _require(show in shot['visual'], tag + '畫面摘句必須是本鏡 visual 的連續原文。')
            evidence = _texts(entry.get('sources'), tag + '依據 sources')
            raw_refs = set(evidence) & set(refs)
            urls = set(evidence) & (set(public) | {comparison_url})
            unknown = set(evidence) - raw_refs - urls
            _require(not unknown, tag + '依據未登記於本鏡原表或公開來源 ' + '、'.join(sorted(unknown)))
            for ref in raw_refs:
                _row_supported(rows, ref, tag)
            own = _own_context(plan, shot, assets, product_rows, tag)
            # A different SKU in the same workbook must not substantiate
            # a product that is not in this shot.
            if raw_refs and product_rows:
                referenced = {sku for sku, loc in product_rows.items() if loc in raw_refs}
                visible = {a.get('sku') for a in own}
                _require(referenced <= visible, tag+'引用了本鏡沒有對應的商品行。')
            own_names = [str(v) for a in own for v in (a.get('sku'), a.get('name')) if v]
            own_names += [plan[k] for k in ('brand', 'series') if isinstance(plan.get(k), str)]
            own_urls = {u for u in urls - {comparison_url}
                        if any(any(name and name in s['scope'] for name in own_names)
                               for s in public.get(u, []))}
            if scope == 'general':
                _require(bool(urls & set(public)), tag + '通識須引用具名公開來源。')
            if scope in ('product', 'observation', 'comparison'):
                _require(bool(own), tag + '須在本鏡標出本方商品或可辨認的服務。')
                _require(bool(raw_refs or own_urls), tag + '須列出本方原表依據或適用本方的具名公開來源。')
            if 'benefit' in tasks:
                _require(scope in ('product', 'observation'), tag + '產品優點須有本方特點或可觀察的示範。')
            if 'comparison' in tasks or scope == 'comparison':
                _require(scope == 'comparison', tag + '比較任務須使用 comparison 範圍。')
                _require(other_id in shot_assets and bool(own), tag + '比較須同鏡有本方與外部對照品。')
                _require(comparison_url in evidence, tag + '比較須引用外部對照品網址。')
            if has_knowledge:
                _text(entry['topic'], tag + '知識標題')
                _text(entry['lesson'], tag + '知識摘要')
                _require(type(entry['at']) is int, tag + '知識點時間須為整數秒。')
            key = (tuple(sorted(tasks)), scope, _norm(quote), _norm(show), tuple(sorted(evidence)),
                   entry.get('at'), _norm(entry.get('topic', '')), _norm(entry.get('lesson', '')))
            _require(key not in keys, tag + '重複登記同一內容。')
            keys.add(key)
            if phase == '產品溯源':
                covered.update(t for t in tasks if t in ORIGIN_TASKS)
            if phase == '產品優點' and 'benefit' in tasks:
                covered.add('benefit')
            if phase == '對比優勢' and 'comparison' in tasks:
                covered.add('comparison')
            if has_knowledge:
                at = entry['at']
                _require(type(at) is int and start <= at < end,
                         tag + f'知識點時間須位於本鏡 {_clock(start)}–{_clock(end)}，不含終點。')
                topic = _text(entry['topic'], tag + '知識標題')
                lesson = _text(entry['lesson'], tag + '知識摘要')
                _require(at not in moments, tag + '與另一知識點使用相同秒數。')
                _require(_norm(lesson) not in lessons, tag + '重複講解同一知識摘要，不能再次計數。')
                _require(_norm(quote) not in quotes, tag + '重用旁白摘句，不能充作另一知識點。')
                topics_seen.setdefault(_norm(topic), []).append(sid)
                moments.append(at)
                lessons.add(_norm(lesson))
                quotes.add(_norm(quote))
                teaching.append((at, sid, topic, lesson))
    _require(previous_end == 200, 'infoAI 全片須到 03:20，合計 200 秒。')
    missing = set(TASKS) - covered
    _require(not missing, 'infoAI 缺少章節內容　' + '、'.join(TASKS[t] for t in TASKS if t in missing))
    _require(len(teaching) >= 7, 'infoAI 200 秒至少需要 7 個獨立知識點，目前只有 ' + str(len(teaching)) + ' 個。')
    moments.sort()
    for start in range(0, 200, 30):
        end = min(start + 30, 200)
        _require(any(start <= moment < end for moment in moments),
                 f'infoAI {_clock(start)}–{_clock(end)} 缺少知識點。')
    edges = [0, *moments, 200]
    for left, right in zip(edges, edges[1:]):
        _require(right - left <= 30,
                 f'infoAI {_clock(left)}–{_clock(right)} 相隔 {right-left} 秒，超過 30 秒。')
    longest = max(right - left for left, right in zip(edges, edges[1:]))
    result = [f'infoAI 已定位 {len(teaching)} 個知識點，七個時段均有內容，首尾及相鄰間隔最長 {longest} 秒。',
              '內容任務已對應鏡頭　產品來歷、原料或構成、製作或交付過程、產品優點、外部比較。']
    result += [f'知識點 {i:02d}　{_clock(at)}　鏡 {sid}　{topic}　{lesson}'
               for i, (at, sid, topic, lesson) in enumerate(sorted(teaching), 1)]
    for ids in topics_seen.values():
        if len(ids)>1:
            result.append('鏡 '+'、'.join(ids)+' 重用知識題名，請逐句確認並非同義重複。')
    gaps = brand_gaps(plan)
    if gaps:
        result.append('僅限內部審閱，品牌專屬的' + '、'.join(gaps) + '依據仍待補，通識不能作為品牌生產事實。')
    result.append('知識內容是否有新意、同義重複、來源真偽、適用款式和影像授權，仍須人工核實。秒數為腳本安排，需按實際配音復核。')
    return result

def learning_by_shot(plan):
    """A single chronological projection for all copy, diagrams and exports.

    Raw workbook locations, research notes and authoring instructions must
    never enter the brand-facing projection.
    """
    rows = [(item['at'], shot['id'], item)
            for shot in plan['shots'] for item in shot.get('info', [])
            if 'at' in item]
    groups = {shot['id']: [] for shot in plan['shots']}
    for number, (at, sid, item) in enumerate(sorted(rows, key=lambda row: row[0]), 1):
        groups[sid].append(dict(number=number, at=at, topic=item['topic'],
                                lesson=item['lesson'], scope=item['scope']))
    return groups


def learning_lines(points):
    return [f"infoAI 知識點 {item['number']:02d}　{_clock(item['at'])}　{item['topic']}　{item['lesson']}"
            for item in points]


def restricted_to_internal(source):
    """Never turn explicit internal-only source wording into a brand sign-off."""
    fields=source.get('fields',{})
    text=' '.join(str(fields.get(k,{}).get('value','')) for k in
                  ('公開與使用限制','公开与使用限制','其他限制','使用限制'))
    return bool(re.search(r'(?:只供|僅供|只限|僅限|仅供|仅限|限於|限于).{0,6}(?:內部|内部)|不得外傳|不得外传|禁止外發|禁止外发|internal use only',text,re.I))


def learning_summary(plan):
    grouped = learning_by_shot(plan)
    times = [p['at'] for group in grouped.values() for p in group]
    gaps = brand_gaps(plan)
    return dict(count=len(times), at_seconds=times,
                max_gap_seconds=max(b-a for a,b in zip([0]+times, times+[200])),
                brand_evidence_gaps=gaps, internal_only=bool(gaps or plan.get('internal_only')),
                requires_human_review=True)
