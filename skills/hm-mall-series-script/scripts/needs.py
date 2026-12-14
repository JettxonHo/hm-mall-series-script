"""Surface incomplete input and map non-photo assets to a production task."""
from pathlib import Path

KINDS={"screen":"需錄屏","slate":"後期字卡","shoot":"需實拍","prop":"道具準備",
       "audio":"聲音素材","diagram":"需核實圖稿","product":"需補原圖","photo":"需補原圖"}

def asset_action(asset,comparison):
    if asset.get('file'):return '已嵌入參考圖'
    if asset.get('kind') in KINDS:return KINDS[asset['kind']]
    if asset.get("sku") or asset.get("id")==comparison.get("asset"):return '需補原圖'
    return '拍攝準備'

def preflight(source):
    """Business-facing input summary; content quality and editorial readiness are separate."""
    fields=source.get('fields',{})
    issues=list(source.get('input_issues',[]))
    warnings=[v for v in source.get('warnings',[]) if v not in ('缺品牌。','缺系列名稱。','未填逐款清單，按已確認系列範圍另核實適用款。')]
    if not (fields.get('品牌') or fields.get('品牌或企業')): issues.append('請填寫商品頁使用的品牌或企業名稱。')
    if not fields.get('系列名稱'):issues.append('請提供這組產品或服務方案的名稱。')
    if not source.get('products') and not any(fields.get(k) for k in ('涵蓋款式','產品範圍')):
        issues.append('請寫明共用影片的範圍。沒有貨號，可寫服務方案及適用版本。')
    seen=set()
    for p in source.get('products',[]):
        if not p.get('sku') or not p.get('name'):
            issues.append(p['ref']+' 缺貨號或商品名，請補齊或用系列範圍說明。')
        if p.get('sku') and p['sku'].casefold() in seen:issues.append(p['ref']+' 貨號重複，請核對。')
        seen.add(p.get('sku','').casefold())
    if not any(k in fields for k in ('設計或產品由來','設計由來','關鍵工序','關鍵做法或工序','製作地點','材料、用料或技術','材料','紋樣製作')):
        warnings.append('查找產品的設計、來源或做法。補充內容和原始目錄可提供依據。')
    if not source.get('links') and not source.get('embedded_images'):
        warnings.append('未附圖或連結。先查現有目錄，再按需要列出拍攝或錄屏清單。')
    return list(dict.fromkeys(issues)),list(dict.fromkeys(warnings))

def checklist(source):
    blocks,tasks=preflight(source)
    fields=source.get("fields",{})
    title=fields.get('系列名稱',{}).get('value','商品系列')
    notes=source.get('brief',[])
    items=[title+'　資料核對',f'款式清單 {len(source["products"])} 行，企業重點 {len(notes)} 項。']
    if blocks:items+=['','先核對以下資料',*['• '+x for x in blocks]]
    if notes:
        items+=['','企業提出的內容']
        for note in notes:
            items.append(f'• {note["ref"]}　{note["priority"]}　{note["scope"]}　{note["topic"]}')
    if tasks:items+=['','由製作團隊處理',*['• '+x for x in tasks]]
    if not blocks:items+=['','基本資料可讀。撰寫前另核對產品依據、適用範圍及使用限制。']
    return '\n'.join(items)+'\n'

def changed_input(source,plan):
    from changes import stale
    return list(dict.fromkeys(preflight(source)[0]+stale(source,plan)))
