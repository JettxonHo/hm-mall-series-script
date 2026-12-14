#!/usr/bin/env python3
"""Read HM MALL returned forms or a two-column series brief, without executing formulas."""
import argparse, json, posixpath, re, zipfile
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from pathlib import Path
from brief import priority_rows, finish_brief, apply_product_scope
from cell_values import styles, read_cell
from changes import source_state
from needs import checklist

def node_text(item):
    return ''.join(t.text or '' for t in item.iterfind('.//{*}t'))

def sheet_links(z, path):
    parent, name = posixpath.split(path)
    rels = posixpath.join(parent, "_rels", name+".rels")
    if rels not in z.namelist():
        return {}
    return {r.get("Id"):r for r in ET.fromstring(z.read(rels))}

def local_part(path, target):
    return posixpath.normpath(posixpath.join(posixpath.dirname(path),target)).lstrip("/")

def add_media(z, path, page, title, info, image_dir):
    # Record links as text. Never follow URLs from the workbook.
    rels=sheet_links(z,path)
    def rel(item, attr, table):
        link=next((v for k,v in item.attrib.items() if k.endswith("}"+attr)),None)
        return table.get(link)
    def link(ref,target):
        try:
            url=urlsplit(target)
            safe=url.scheme in ("http","https") and url.hostname and not url.username and not url.password
        except ValueError:
            safe=False
        if safe:
            entry={"ref":title+"!"+ref,"url":target}
            if entry not in info.setdefault("links",[]):
                info["links"].append(entry)
    for h in page.findall("{*}hyperlinks/{*}hyperlink"):
        r=rel(h,"id",rels)
        if r is not None and r.get("TargetMode")=="External":
            link(h.get("ref",""),r.get("Target",""))
    # Read static URL literals only. Ignore formulas containing computed targets.
    for cell in page.findall("{*}sheetData/{*}row/{*}c"):
        formula=cell.findtext("{*}f")
        if formula:
            m=re.fullmatch(r'\s*=?HYPERLINK\(\s*"(https?://[^"\s]+)"(?:\s*[,;]\s*"[^"]*")?\s*\)\s*',formula,re.I)
            if m:link(cell.get("r",""),m[1])
    for draw in page.findall("{*}drawing"):
        r=rel(draw,"id",rels)
        if r is None or r.get("TargetMode")=="External": continue
        xml=local_part(path,r.get("Target",""))
        if xml not in z.namelist(): continue
        imgs=sheet_links(z,xml)
        for anchor in ET.fromstring(z.read(xml)):
            for blip in anchor.findall(".//{*}pic/{*}blipFill/{*}blip"):
                item=rel(blip,"embed",imgs)
                if item is None or item.get("TargetMode")=="External":continue
                src=local_part(xml,item.get("Target",""))
                ext=Path(src).suffix.lower()
                if src not in z.namelist() or not src.startswith("xl/media/") or ext not in (".png",".jpg",".jpeg",".webp"): continue
                row=anchor.findtext("{*}from/{*}row")
                col=anchor.findtext("{*}from/{*}col")
                n=int(col)+1 if col is not None else 0
                letters=""
                while n:
                    n,mod=divmod(n-1,26)
                    letters=chr(65+mod)+letters
                index=info.setdefault("embedded_images",[])
                label=title+("!"+letters+str(int(row)+1) if row is not None else "")
                name="excel-%03d%s"%(len(index)+1,ext)
                index.append({"anchor":label,"file":name})
                if image_dir:
                    image_dir.mkdir(parents=True,exist_ok=True)
                    with (image_dir/name).open("xb") as f:
                        f.write(z.read(src))

def worksheets(z,info=None,image_dir=None):
    formats=styles(z)
    shared=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        shared=[node_text(el) for el in ET.fromstring(z.read('xl/sharedStrings.xml'))]
    paths={e.get('Id'): e.get('Target') for e in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')) if e.get('TargetMode')!='External'}
    book=ET.fromstring(z.read('xl/workbook.xml'))
    for sheet in book.findall('{*}sheets/{*}sheet'):
        rid=next(v for k,v in sheet.attrib.items() if k.endswith('}id'))
        path=posixpath.normpath(posixpath.join('xl',paths[rid])).lstrip('/')
        page=ET.fromstring(z.read(path))
        if info is not None:
            add_media(z,path,page,sheet.get('name'),info,image_dir)
        rows={}
        for row in page.findall('{*}sheetData/{*}row'):
            cells={}
            for c in row.findall('{*}c'):
                x=read_cell(c,shared,formats,sheet.get('name'),info)
                if x.strip():
                    cells[re.sub('[0-9]','',c.get('r'))]=x.strip()
            if cells:
                rows[int(row.get('r'))]=cells
        yield sheet.get('name'), rows

SHEETS={'系列資料':'系列资料','選購理由':'选购理由','款式清單':'款式清单','素材授權':'素材授权'}
LABELS={
    '品牌或企业':'品牌或企業','系列名称':'系列名稱','涵盖款式':'涵蓋款式','产品范围':'產品範圍',
    '材料、用料或技术':'材料、用料或技術','设计或产品由来':'設計或產品由來',
    '关键做法或工序':'關鍵做法或工序','资料确认人':'資料確認人','产品负责部门':'產品負責部門',
    '补充素材（选填）':'補充素材（選填）','补充素材(选填)':'補充素材（選填）',
    '项目':'項目','已列货号行数':'已列貨號行數','顾客的其他选择':'顧客的其他選擇','对照产品':'對照產品',
    '规格及随货组合':'規格及隨貨組合','规格及组合':'規格及組合','装饰工艺':'裝飾工藝','设计、工艺或特色':'設計、工藝或特色',
    '可用于商品页影片':'可用於商品頁影片','只供内部核对':'只供內部核對','待确认':'待確認',
}

def extract(file,image_dir=None):
    info={'source':file.name,'fields':{},'products':[],'warnings':[]}
    warn=info['warnings'].append
    with zipfile.ZipFile(file) as z:
        sheets=dict(worksheets(z,info,image_dir))
    names={}
    for common,alias in SHEETS.items():
        found=[n for n in sheets if n.strip() in (common,alias)]
        if len(found)>1:
            info.setdefault('input_issues',[]).append(f'同一表格有多個版本的「{common}」，請先核實使用哪一份。')
        names[common]=found[0] if found else common
    for common in ['系列資料','選購理由']:
        title=names[common]
        if title not in sheets:
            warn('未找到工作表 '+title)
            continue
        rows=sheets[title]
        reserved=priority_rows(rows,info,title) if common=='系列資料' else set()
        form=any(c.get('C') in ('填寫提示','填写提示') for c in rows.values())
        if not form and any(c.get('D') and c.get('B') in ('項目','项目') for c in rows.values()):
            info.setdefault('input_issues',[]).append(f'{title} 的填寫提示欄或企業填寫欄有變，請先映射欄位。')
        if common=='系列資料' and any(c.get('B') in ('適用產品','适用产品') for c in rows.values()):
            if not any(c.get('D') in ('具體內容','具体内容') for c in rows.values()):
                info.setdefault('input_issues',[]).append('補充內容表頭已移動，請核對資料主題、內容和優先次序。')
        column='D' if form else 'C'
        for number,row in sorted(rows.items()):
            if number in reserved:continue
            key=LABELS.get(row.get('B',''),row.get('B',''))
            value=row.get(column)
            if form and key=='補充素材（選填）':
                right=LABELS.get(row.get('E',''),row.get('E',''))
                if right:
                    info['material_use']={'ref':f'{title}!E{number}', 'scope':right}
                if right=='只供內部核對':
                    warn('企業表的補充素材只供內部核對，不可直接用於公開影片。')
                elif right=='不可使用':
                    warn('企業表的補充素材不可使用，請排除該批檔案。')
                elif right=='待確認' or (value and right!='可用於商品頁影片'):
                    warn('補充素材的權限尚未確認。')
            if number<5 or not key or key in {'項目','已列貨號行數'} or not value:
                continue
            if key in info['fields']:
                warn(f'{title}!B{number} 重複欄名 {key}，請核對。')
                key+=f'（{number}）'
            info['fields'][key]={'value':value,'ref':f'{title}!{column}{number}','extra':row.get('E','') if form else ''}
            if re.search('待核實|待確定|待確認',value):
                warn(f'{title}!{column}{number} 有未核實內容。')
    detail=names['款式清單']
    rows=sheets.get(detail,{})
    head=next((r for r,d in rows.items() if d.get('B') in ('貨號','货号','SKU') and d.get('C') in ('商品名稱','商品名称')),None)
    seen=set()
    if head:
        headers={column:LABELS.get(t,t) for column,t in rows[head].items()}
        for n,row in sorted(rows.items()):
            if n<=head or not (row.get('B') or row.get('C')):
                continue
            sku=row.get('B','')
            name=row.get('C','')
            if not sku or not name:
                warn(f'款式清單第 {n} 行缺貨號或名稱。')
            elif sku.casefold() in seen:
                warn('貨號重複 '+sku)
            seen.add(sku.casefold())
            rest={field:row[col] for col,field in headers.items() if col not in ('B','C') and col in row}
            info['products'].append({'sku':sku,'name':name,'spec':rest.get('規格及組合',rest.get('規格及隨貨組合','')),
                'craft':rest.get('裝飾工藝',rest.get('設計、工藝或特色','')),'ref':f'{detail}!B{n}:H{n}','details':rest})
    if rows and not head:
        info.setdefault("input_issues",[]).append('無法辨認款式清單表頭，請先核對貨號和商品名稱的位置。')
    if not info['products'] and not any(info['fields'].get(f) for f in ('涵蓋款式','產品範圍')):
        warn('未填逐款清單，按已確認系列範圍另核實適用款。')
    if not any(k in info['fields'] for k in ('品牌','品牌或企業')): warn('缺品牌。')
    if not info['fields'].get('系列名稱'): warn('缺系列名稱。')
    if not any(e['ref'].startswith(names['選購理由']+'!') for e in info['fields'].values()): warn('缺產品優點和比較依據。')
    if not any(k in info['fields'] for k in ('對照產品','顧客的其他選擇')):warn('企業表未指定對照品。按相同用途另查資料。')
    if info.get("embedded_images"):
        warn("表內圖片須按貨號人工核對，錨點不代表商品歸屬或使用授權。")
    if names['素材授權'] in sheets:
        info['materials']=[dict(row,ref='素材授權!B%d:H%d'%(n,n)) for n,row in sheets[names['素材授權']].items() if n>8]
        if any(row.get('G')!='可用於商品頁影片' for row in info['materials']):warn('部分素材僅供內部核對或尚未確認權限。')
    apply_product_scope(info)
    finish_brief(info)
    info['source_state']=source_state(info)
    return info

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workbook",type=Path)
    ap.add_argument("--extract-images",type=Path,help="New directory for embedded floating pictures (optional)")
    ap.add_argument('--checklist',type=Path,help="Optional new internal TXT listing missing data and follow-up")
    args=ap.parse_args()
    try:
        data=extract(args.workbook,args.extract_images)
        if args.checklist:
            args.checklist.parent.mkdir(parents=True,exist_ok=True)
            with args.checklist.open('x',encoding='utf-8-sig') as output:output.write(checklist(data))
        print(json.dumps(data,ensure_ascii=False,indent=2))
    except (zipfile.BadZipFile,KeyError,ValueError,OSError,ET.ParseError) as exc:
        ap.exit(2,"Cannot read workbook: "+str(exc)+"\n")
