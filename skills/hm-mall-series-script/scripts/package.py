#!/usr/bin/env python3
"""Validate one series plan and export its local script package. No network or media generation."""
import argparse, base64, datetime, json, math, re, zipfile
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError
from intake import extract
from pathlib import Path
from view import render
from items import render_items
from delivery import item_paths, check_files, narrative
from changes import source_state, voice_density
from infoai import validate_infoai, learning_by_shot, learning_lines, restricted_to_internal
from needs import asset_action, changed_input
from brief import match_points, brief_summary
from brief import editorial_instruction

PHASES = [('產品溯源',0,60), ('產品優點',60,140), ('對比優勢',140,200)]

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def required(obj, keys):
    require(isinstance(obj,dict), "Expected an object")
    for key in keys.split():
        require(isinstance(obj.get(key),str) and obj[key].strip(), 'Missing text: '+key)

def records(rows, keys):
    require(isinstance(rows,list) and rows, 'Missing rows: '+keys)
    for item in rows:
        required(item,keys)
    ids=[item['id'] for item in rows]
    require(len(set(ids))==len(ids), 'Duplicate ID: '+keys)
    return set(ids)

def clock(t):
    return f'{t//60:02d}:{t%60:02d}'

def web_link(url):
    parts=urlsplit(url)
    require(parts.scheme in ('https','http') and parts.hostname and not parts.username and not parts.password
            and not any(c.isspace() for c in url), "Use a public product page URL")

def check_comparison(plan, skus):
    c=plan.get('comparison')
    required(c,'other basis limit selection conditions asset checked url')
    web_link(c['url'])
    datetime.date.fromisoformat(c['checked'])
    other=next((a for a in plan['assets'] if a['id']==c['asset']),None)
    require(other and not other.get('sku'), 'Separate external reference required')
    require(c['other'].strip().casefold() not in {s.casefold() for s in [plan['brand'],plan['series'],*skus]},
            'Comparison must be external')
    for fact in c.get('measurements',[]):
        required(fact,"metric own other own_field other_field")
        for field in ("own_field","other_field"):
            require(not re.search(r"包裝|包装|梱包|パッケージ|物流|配送|運送|運費|gross weight|packag(?:e|ing)|shipping",fact[field],re.I),
                    "Product comparisons cannot use shipping or packaging fields")
    for item in c.get('alternatives',[]):
        required(item,'name url reason')
        web_link(item['url'])
    for item in plan.get('sources',[]):
        required(item,'name url scope')
        web_link(item['url'])

def review(source, plan):
    required(plan,'brand series title language')
    require(plan.get('source')==source['source'], 'Source mismatch')
    for label,field in [('品牌','brand'),('品牌或企業','brand'),('系列名稱','series')]:
        original=source['fields'].get(label,{}).get('value')
        if original:
            require(plan[field]==original,'Check '+label+' against workbook')
    blockers=changed_input(source,plan)
    require(not blockers,"請先處理資料差異。\n"+"\n".join(blockers))
    products=source['products']
    require(all(r.get('sku') and r.get('name') for r in products), 'Incomplete product rows')
    skus=[p['sku'] for p in products if p.get('sku')]
    require(len({sku.casefold() for sku in skus})==len(skus),'Duplicate SKU in input')
    require(sorted(plan.get('coverage',[]))==sorted(skus),'Series coverage differs from workbook')
    fields=source.get('fields',{})
    require(fields.get('品牌') or fields.get('品牌或企業'), 'Missing brand')
    require(fields.get('系列名稱') and (skus or fields.get('涵蓋款式') or fields.get('產品範圍')), 'Missing series or coverage')
    refs={o['ref'] for o in [*fields.values(),*products,*source.get('brief',[])] if o.get('ref')}
    require(refs and fields, 'Insufficient series data')
    require(isinstance(plan.get('analysis'),list) and all(isinstance(x,str) and x.strip() for x in plan['analysis']) and plan['analysis'],'Missing analysis')
    require(isinstance(plan.get("review",[]),list) and all(isinstance(t,str) and t.strip() for t in plan.get("review",[])), "Invalid review notes")
    require(not any("重複欄名" in w for w in source.get("warnings",[])), "Resolve duplicate workbook fields")
    assets=records(plan.get('assets'),'id name need')
    cover=plan.get('cover_assets',[])
    require(isinstance(cover,list) and len(cover)<=3 and set(cover)<=assets, "Invalid cover asset list")
    check_comparison(plan,skus)
    require(isinstance(plan.get("fact_checks",[]),list),"Invalid fact checks")
    for fact in plan.get("fact_checks",[]):
        required(fact,"topic source decision")
    known_skus={s.casefold():s for s in skus}
    families=set()
    for sku in skus:
        m=re.fullmatch(r'([A-Za-z]+[-_]?)\d{3,}',sku)
        if m:families.add(m[1].casefold())
    for a in plan['assets']:
        if a.get('url'): web_link(a['url'])
        if 'display_margin' in a:
            m=a['display_margin']
            require(isinstance(m,list) and len(m)==2 and all(type(q) in (float,int) and 0<=q<.45 for q in m),
                    "Use fractional blank margins (horizontal, vertical)")
        if 'detail_box' in a:
            box=a['detail_box']
            require(a.get('file') and not a.get('width_mm') and not a.get('display_margin')
                    and isinstance(box,list) and len(box)==4
                    and all(type(t) in (int,float) and math.isfinite(t) for t in box)
                    and 0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1
                    and min(box[2]-box[0],box[3]-box[1])>=.03,
                    "Use valid relative boundaries for one separate detail photo")
        if 'width_mm' in a:
            require(type(a['width_mm']) in (float,int) and math.isfinite(a['width_mm']) and a['width_mm']>0,
                    "Use documented product width in mm")
        if a.get('sku'):
            require(a['sku'] in skus,'Unknown product in assets: '+a['id'])
    product_rows={x['sku']:x['ref'] for x in products}
    asset_refs={a['id']:product_rows[a['sku']] for a in plan['assets'] if a.get('sku')}
    shots=plan.get('shots')
    records(shots,'id section visual vo image_prompt video_prompt')
    # Report every mismatched source together so revisions can be checked in one pass.
    issues=[]
    for shot in shots:
        tag='鏡 '+shot['id']
        for key,allowed in [('assets',assets),('refs',refs)]:
            group=shot.get(key)
            require(isinstance(group,list) and all(isinstance(x,str) for x in group),
                    tag+' 請提供文字清單 '+key)
            if not group:
                issues.append(tag+' 缺少 '+key)
            unexpected=set(group)-allowed
            if unexpected:
                issues.append(tag+' 未登記的 '+key+'　'+'、'.join(sorted(unexpected)))
        for asset in shot['assets']:
            if asset in asset_refs and asset_refs[asset] not in shot['refs']:
                issues.append(tag+' 核對 '+asset+' 的款式出處　'+asset_refs[asset])
        reason=shot.get('spoken_code_reason')
        if not (isinstance(reason,str) and reason.strip()):
            code_words=set(re.findall(r"(?<![A-Za-z0-9])(?:[A-Za-z]{0,6}[-_]?\d{4,}|\d{3}\.\d{3}\.\d{2})(?![A-Za-z0-9])",shot['vo']))
            if any(x.casefold() in known_skus or (x in plan["comparison"]["other"] and not (x.isdigit() and len(x)==4)) for x in code_words):
                issues.append(tag+' 口播放入長貨號，請改說款名或把編號留在畫面')
    require(not issues, '\n'.join(issues))
    traces=match_points(source,plan)
    end=0
    flags=[]
    if traces:flags.append(brief_summary(traces))
    if plan.get("legacy_origin") or ("audit" in plan and not plan.get("source_state")):
        flags.append("舊稿沒有原表版本記錄。本次無法自動比對舊內容，請先核實變更。")
    if source.get('material_use',{}).get('scope') in ('不可使用','待確認'):
        for asset in plan['assets']:
            if asset.get('file'):
                require(asset.get('origin') in ('public','approved_catalog','own'),
                        f"{asset['id']} 企業補充素材不獲准使用，請改用獨立核實的來源並記錄 origin。")
                if asset['origin']=='public':required(asset,'url')
    compared=set()
    for shot in shots:
        tag='鏡 '+shot['id']
        start,stop=shot['start'],shot['end']
        require(type(start)==type(stop)==int and start==end and stop>start,tag+' 時間需連續')
        require(any(sec==shot['section'] and lo<=start<stop<=hi for sec,lo,hi in PHASES),tag+' 段落或秒數越界')
        if shot['section']==PHASES[-1][0]:
            compared.update(shot['assets'])
        for key in ['visual','vo','image_prompt','video_prompt']:
            for match in re.finditer(r'(?<![a-zA-Z0-9])([A-Za-z]+[-_]?)([0-9]{3,})(?![a-zA-Z0-9])',shot[key]):
                token=match[0].casefold()
                if match[1].casefold() in families:
                    require(token in known_skus, tag+' 未知貨號 '+match[0])
                    require(product_rows[known_skus[token]] in shot['refs'],tag+' 貨號與引用不一致 '+match[0])
        t=re.match(r'^\s*(\d+)\s*秒',shot['video_prompt'])
        if t: require(int(t[1])==stop-start,tag+' 提示詞秒數與時間碼不符')
        require(not re.search(r'^\s*\d+\s*秒\s*[。.,，；;：:]\s*\d+\s*秒',shot['video_prompt']),tag+' 開頭有兩個時長，請只留本鏡總秒數。')
        if re.search(r'同上一鏡|沿原路線|沿用前鏡|與上一鏡一致',shot['video_prompt']):
            flags.append(tag+' 提示詞依賴前鏡，請寫清產品、光線及動作。')
        if re.search(r'分兩次拍|先.{0,11}再切|鏡頭由.{1,16}移到',shot['image_prompt']):
            flags.append(tag+' 圖片提示含連續動作，請選一個靜止瞬間。')
        if editorial_instruction(shot["vo"]) or re.search(r"官方(?:網站|頁面|系列頁|網頁|資料顯示)|公開資料未|(?:我哋|本次|今次|本片).{0,8}實測|鏡頭(?:推近|拉遠|移到|由)",shot['vo']):
            flags.append(tag+' 旁白可能讀入工作說明，請改為買家聽得懂的產品描述。')
        if stop-start>12:
            flags.append(tag+' 鏡頭較長，請檢查是否應按動作拆鏡。')
        density=voice_density(shot['vo'],stop-start,plan['language'])
        if density is None:
            flags.append(tag+' 未評估此語言的字量密度，請用目標語言試讀。')
        elif density>4.2:
            flags.append(tag+' 旁白較密，試讀時先核對停頓。')
        sec=shot.get('read_seconds')
        if sec is not None:
            require(type(sec) in (int,float) and math.isfinite(sec) and sec>0,tag+' 試讀時間無效')
            if sec>stop-start:
                flags.append(tag+' 試讀超出時段，需縮短或在段內重新分配。')
        end=stop
    require(end==200,'Script must end at 03:20')
    require(plan['comparison']['asset'] in compared, "Comparison segment missing external reference")
    require(not skus or compared.intersection(asset_refs), "Comparison segment missing our product")
    notes=validate_infoai(plan,source)
    if restricted_to_internal(source):
        notes.append('企業資料只供內部核對，獲准對外使用後才可送審。')
    reads=sum(r.get('read_seconds') is not None for r in shots)
    total=len(shots)
    note=f'已登記 {reads}/{total} 鏡試讀時間。' if reads else '未錄音或試讀，秒數為腳本預算。'
    return [f'時間碼連續，共 {total} 鏡。溯源 60 秒、優點 80 秒、對比 60 秒，合計 200 秒。',
            (f'本片涵蓋 {len(skus)} 個貨號。各鏡素材編號及資料位置已對應。' if source.get('excluded') else f'全表 {len(skus)} 個貨號共用本稿。各鏡素材編號及資料位置已對應。') if skus else '按系列資料撰寫，未附逐款貨號。',
            *notes,
            note+'字量僅提示節奏，不等於實際語速。',
            '對照品　'+plan['comparison']['other']+'。已記錄來源與查閱日期 '+plan['comparison']['checked']+'。',
            *[w for w in source.get('warnings',[]) if not w.startswith('企業表未指定對照品')],*flags,*plan.get('review',[]),
            '已檢查三段內容標記、知識點時序、原句與引用對應。產品事實、圖像權限和對比條件需由負責人確認。']

def pictures_for(plan, root):
    images={}
    if not root:
        require(not any(a.get("file") for a in plan["assets"]), "Provide --pictures for named files")
        return images
    root=root.resolve()
    for a in plan['assets']:
        if not a.get('file'):
            continue
        require(Path(a["file"]).name==a["file"] and not any(ch in a['file'] for ch in ("\\",":")) and not a["file"].startswith("."),"Use a single local picture filename")
        f=(root/a['file']).resolve()
        require(root in f.parents, 'Reference must stay inside pictures directory')
        mime={'.jpg':'jpeg','.jpeg':'jpeg','.png':'png','.webp':'webp'}.get(f.suffix.lower())
        require(mime and f.is_file(),'Incorrect or missing reference '+a['file'])
        from PIL import Image
        with Image.open(f) as original:
            require(original.format==mime.upper(),"Check image format: "+a['file'])
            original.verify()
        images[a['id']]='data:image/'+mime+';base64,'+base64.b64encode(f.read_bytes()).decode('ascii')
    return images

def word_name(plan):
    # A WeChat attachment should still identify its series outside the folder.
    brand=re.split(r"[\s（(]",plan["brand"].strip())[0]
    series=plan["series"].strip()
    name=series if brand.casefold() in series.casefold() else brand+" "+series
    name=re.sub(r'[\x00-\x1f\\/:*?"<>|]'," ",name)
    return (" ".join(name.split())[:46].strip(" .") or "HM MALL")+"｜圖文分鏡.docx"

def export(source,plan,out,root=None,archive=None):
    audit=review(source,plan)
    # Export approved plan fields only. A raw intake object may contain personal contacts.
    safe_keys={'script_type','template_selection','cast_index','source','brand','series','coverage','title','intro','language','analysis','comparison','review',
               'fact_checks','assets','cover_assets','shots','sources','omissions','requirements'}
    if plan.get("legacy_origin") or ("audit" in plan and not plan.get("source_state")):
        plan={**plan,"legacy_origin":True}
        safe_keys.add("legacy_origin")
    plan={**{k:v for k,v in plan.items() if k in safe_keys},
          "internal_only":restricted_to_internal(source),
          "brief_trace":match_points(source,plan),"source_state":source_state(source)}
    pictures=pictures_for(plan,root)
    from word_export import render_word
    selected={k for shot in plan['shots'] for k in shot['assets']}
    actions={}
    for a in plan["assets"]:
        if a['id'] in selected and a['id'] not in pictures:
            actions.setdefault(asset_action(a,plan["comparison"]),[]).append(a['name'])
    missing=actions.get("需補原圖",[])
    if missing:audit.insert(3,'未附圖的參考項目　'+'、'.join(missing)+'。須另核原圖。')
    image_count=sum(a['id'] in pictures and bool(a.get('sku')) for a in plan['assets'])
    pictured=sum(bool(set(sh['assets']) & pictures.keys()) for sh in plan["shots"])
    if not pictures and actions.get("需錄屏"):
        audit.insert(3,f'共 {len(selected)} 項素材，已列明 {len(actions["需錄屏"])} 項錄屏需求。無現成介面截圖，拍攝前按當時的版本核對。')
    else:
        audit.insert(3,f'引用 {len(selected)} 項素材，對應 {len(pictures)} 張參考圖，其中 {image_count} 項附有本系列貨號。{pictured}/{len(plan["shots"])} 鏡有參考圖。')
    lines=[plan['title'],plan['language']+'　｜　03:20','']
    last=None
    learn=learning_by_shot(plan)
    for s in plan['shots']:
        if s['section']!=last:
            last=s['section']
            lines+=['【'+last+'】','']
        lines+=[s['id']+'　'+clock(s['start'])+'–'+clock(s['end']),
            *learning_lines(learn[s['id']]),
            '畫面　'+s['visual'],'參考　'+'、'.join(s['assets']),
            '圖片提示　'+s['image_prompt'],'影片提示　'+s['video_prompt'],
            '旁白　'+s['vo'],'']
    payload={**plan,'audit':audit,'duration_seconds':200}
    document=word_name(plan)
    package={'index.html':render(plan,audit,pictures,files=item_paths(),document=document),
             '逐鏡腳本.txt':'\n'.join(lines),
             '旁白.txt':'\n\n'.join(x['vo'] for x in plan['shots'])+'\n',
             'storyboard.json':json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n'}
    require(package['index.html'].strip(),'HTML render failed')
    if (out/'storyboard.json').exists():
        prev=json.loads((out/'storyboard.json').read_text(encoding='utf-8'))
        prior_photos={a['file'] for a in prev.get('assets',[]) if a.get('file')}
        current_photos={a['file'] for a in plan['assets'] if a.get('file')}
        require(not (prior_photos-current_photos),'素材已撤換，請輸出到新目錄，避免混入已撤下的圖片。')
        require(all(prev.get(k)==plan.get(k) for k in ['brand','series','source']),'Choose separate output per series')
    elif out.exists():
        require(not any(out.iterdir()),"Output must be an empty folder or the same series")
    encoded={Path(k):v.encode("utf-8") for k,v in package.items()}
    encoded[Path(document)]=render_word(plan,audit,pictures)
    items=render_items(plan,audit,pictures)
    items.update({'02 完整影片腳本.txt':narrative(plan),
                  '06 旁白文稿.txt':package['旁白.txt'],
                  '08 storyboard.json':package['storyboard.json']})
    require(sorted(items)==[p.name for p in item_paths()], 'Incomplete set of nine items')
    for path in item_paths():
        encoded[path]=items[path.name].encode('utf-8-sig' if path.suffix=='.txt' else 'utf-8')
    for a in plan['assets']:
        if a.get('file'):
            encoded[Path('參考圖')/a['file']]=base64.b64decode(pictures[a['id']].split(',',1)[1])
    check_files(encoded,plan,document)
    if archive:
        require(archive.suffix.lower()=='.zip' and not archive.exists(),"Choose a new ZIP path")
    # Do not include stale files, unrelated materials or the enterprise workbook.
    for filename in encoded:
        dest=out/filename
        require(out.resolve() in dest.resolve().parents and not dest.is_symlink(),"Unsafe destination")
        require(not dest.exists() or dest.is_file(),"Destination is a directory")
    for filename,body in encoded.items():
        dest=out/filename
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(body)
    if archive:
        archive.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
            for filename,body in encoded.items():z.writestr(filename.as_posix(),body)
        with zipfile.ZipFile(archive) as z:
            require(z.testzip() is None and len(z.namelist())==len(encoded),'ZIP completeness check failed')
    return audit

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ('intake','plan'):
        parser.add_argument(k,type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--pictures',type=Path)
    parser.add_argument('--zip',type=Path,help="New zip archive for internal handoff")
    args=parser.parse_args()
    try:
        def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
        src=extract(args.intake) if args.intake.suffix.lower()==".xlsx" else read(args.intake)
        plan=read(args.plan)
        results=export(src,plan,args.out,args.pictures,args.zip)
        for result in results:print(result)
        if args.intake.suffix.lower()=='.xlsx':
            from verify_delivery import verify
            status=verify(args.intake,args.out,args.zip)
            print(f'已重新讀取原表並核對 {status["items"]} 項成果。')
    except (ValueError,TypeError,OSError,KeyError,ImportError,zipfile.BadZipFile,ParseError) as exc:
        parser.exit(2,'Check input: '+str(exc)+'\n')

if __name__=='__main__':
    main()
