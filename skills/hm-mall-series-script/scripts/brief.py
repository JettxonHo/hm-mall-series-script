"""Read business priorities, check product scope and trace required points to visible copy."""
import re
import unicodedata

FOCUS = "最想顧客記住甚麼"
MUST = "必須介紹的內容"
CORE = "必須介紹"
PREFER = "優先介紹"
OPTIONAL = "一般補充"
PRIORITIES = {CORE: CORE, PREFER: PREFER, OPTIONAL: OPTIONAL, "": OPTIONAL,
              "必须介绍": CORE, "优先介绍": PREFER, "一般补充": OPTIONAL,
              "必講": CORE, "必讲": CORE, "優先": PREFER, "优先": PREFER,
              "一般": OPTIONAL, "重點": PREFER, "是": PREFER, "否": OPTIONAL}
ALL = {"全系列","全部","全部產品","全部产品","全款","全系列產品","全系列产品","所有款式","所有產品","所有产品","全部款式","通用","全系列適用","all","全片"}
QUESTIONS = {FOCUS:(FOCUS,PREFER),MUST:(MUST,CORE),
             "最想顾客记住什么":(FOCUS,PREFER),"必须介绍的内容":(MUST,CORE)}
SHEET="系列資料"

def norm(s):
    return unicodedata.normalize("NFKC",str(s or "")).strip().casefold()

def scope_items(scope, products):
    """Only resolve real SKUs or unambiguous full product names. Never guess a range."""
    if norm(scope) in ALL:
        return [],[]
    tokens = {}
    for p in products:
        for value in (p.get("sku"),p.get("name")):
            if value and p.get("sku"):
                tokens.setdefault(norm(value),set()).add(p["sku"])
    def split(s):
        if norm(s) in tokens:return [s]
        return re.split(r"[,，、;；\n]+",s)
    matched=[]; unknown=[]
    for part in split(scope):
        if not part.strip():continue
        found=tokens.get(norm(part),set())
        if len(found)==1:
            sku=next(iter(found))
            if sku not in matched:matched.append(sku)
        else:
            unknown.append(part.strip())
    return matched,unknown

def priority_rows(rows, info, sheet=SHEET):
    """Return rows reserved for the two optional questions and repeatable table."""
    taken=set()
    table=None
    source=[]
    gaps=info.setdefault("input_issues",[])
    for n,row in sorted(rows.items()):
        key=row.get('B','').strip().rstrip("？?")
        if key in ('適用產品','适用产品') and row.get('D') in ('具體內容','具体内容'):
            if row.get("C") not in ("資料主題","资料主题") or row.get("E") not in ("介紹優先次序","介绍优先次序"):
                gaps.append(f"{sheet}!B{n}:E{n} 的補充表頭有變，請核對欄位。")
            if table is not None:gaps.append(f"{sheet}!B{n} 有重複補充表頭，請先合併同一系列。")
            table=n
            taken.add(n)
            continue
        if key in ('適用產品','适用产品') and row.get("C") in ("資料主題","资料主题"):
            gaps.append(f"{sheet}!D{n} 補充表欄名有變，請先核對「具體內容」的位置。")
            continue
        if table is not None and n>table:
            taken.add(n)
            scope,topic,value,level=[row.get(c,'').strip() for c in 'BCDE']
            if not any((scope,topic,value,level)):continue
            priority=PRIORITIES.get(level)
            if not priority:
                gaps.append(f"{sheet}!E{n} 的優先次序無法識別，請選必須介紹、優先介紹或一般補充。")
            if not value:
                gaps.append(f"{sheet}!D{n} 缺少具體內容，請補一句事實或清空這行。")
                continue
            if not scope:
                gaps.append(f"{sheet}!B{n} 缺適用範圍，請填全系列或對應貨號。")
            topic=topic or '補充資料'
        elif key in QUESTIONS:
            taken.add(n)
            value=row.get('D','').strip()
            if not value:continue
            topic,priority=QUESTIONS[key]
            scope=row.get('E','').strip() or '全片'
        else:continue
        if value in {"無","无","沒有","没有","不適用","不适用","N/A","n/a","-"}:
            if key in QUESTIONS:continue
            gaps.append(f"{sheet}!D{n} 請補充具體資料或清空此行。")
        source.append(dict(ref=f'{sheet}!D{n}',topic=topic,value=value,scope=scope,
                           priority=priority or OPTIONAL,kind='question' if table is None else 'supplement'))
    if source: info["brief"]=source
    if not gaps:info.pop('input_issues',None)
    return taken

def apply_product_scope(info):
    """Only apply an exact SKU/name list. Do not infer ranges from prose."""
    products=info['products']
    entry=info['fields'].get("涵蓋款式")
    if not entry or not products:return
    text=entry['value'].strip().rstrip("。.")
    excluded=re.match(r"^(?:(?:全系列|全部款式|清單全部款式)[，,、 ]*)?(?:排除|不含|不包括|不適用於|不适用于)[：: ]*(.*)$",text)
    included=re.match(r"^(?:只限|僅限|仅限|只包括)[：: ]*(.*)$",text)
    if excluded:targets=excluded[1]
    elif included:targets=included[1]
    else:targets=text
    matched,other=scope_items(targets,products)
    if any(not x.get("sku") or not x.get("name") for x in products) or len(set(x["sku"].casefold() for x in products))!=len(products):return
    if other or not matched:
        # A range or pasted prose is not an exact list. Explicit exceptions require confirmation.
        if (excluded or included or re.search(r"排除|不含|不包括|除外|不適用|不适用",text)
                or (matched and all(re.fullmatch(r'[\w.-]+',q,flags=re.ASCII) for q in other))
                or (not matched and other and all(re.fullmatch(r'[A-Za-z0-9._-]*[0-9][A-Za-z0-9._-]*',q) for q in other))):
            info.setdefault('input_issues',[]).append(entry['ref']+' 適用範圍含未能辨認的例外或貨號，請用明確款式清單核實。')
        return
    active=set(matched)
    chosen=[x for x in products if (x["sku"] in active)!=bool(excluded)]
    if not chosen:
        info.setdefault('input_issues',[]).append(entry['ref']+' 排除後沒有適用款式。')
        return
    if len(chosen)!=len(products):
        info['excluded']=[x['sku'] for x in products if x not in chosen]
        info['products']=chosen
        info['warnings'].append(entry['ref']+f' 已按明確範圍選用 {len(chosen)} 款，另有 {len(info["excluded"])} 款不在本片範圍。')


def finish_brief(info):
    issues=info.setdefault('input_issues',[])
    for note in info.get('brief',[]):
        ref=note['ref']
        skus,missing=scope_items(note['scope'],info['products'])
        note['skus']=skus
        if missing:
            issues.append(f"{ref} 的適用產品未能對上清單　"+'、'.join(missing))
        if note['scope'] and not skus and norm(note['scope']) not in ALL and not missing:
            issues.append(f"{ref} 的適用產品無法辨認。")
        if re.search('待核實|待確定|待確認|待核实|待确定|待确认|尚未證實|尚未证实',note['value']):
            issue=f"{ref} 內容仍待核實，不能直接當作已確認事實。"
            if note["priority"]==CORE:issues.append(issue)
            else:info['warnings'].append(issue)
            note['unverified']=True
    for row in info.get('skipped',[]):
        reasons={"numeric-unit":"數字格式含未識別的單位或符號，須先核對畫面顯示值。","long-number-code":"長數字貨號可能丟失精度，請按原目錄以文字核對。",
                 "ambiguous-code-format":"貨號採用混合數值格式，請核對顯示的完整貨號。",
                 "date-format-raw-serial":"日期欄只有數值序號，請核對日期或原始文字。",
                 "shared-string-index":"無法讀取文字，請核對原表。","error-cell":"原表含錯誤值，請核實。",
                 "formula-not-read":"資料為公式，請核實當前顯示值後再作事實引用。"}
        message=row['ref']+'　'+reasons.get(row['reason'],row['reason'])
        if row['ref'].split('!')[0] in ('系列資料','選購理由','款式清單','素材授權','系列资料','选购理由','款式清单','素材授权'):
            issues.append(message)
        else:info['warnings'].append(message)
    if not issues:info.pop('input_issues',None)

def editorial_instruction(phrase):
    # Production directions can belong in a camera note, but they cannot by themselves
    # demonstrate that a required name, use condition or specification is on screen.
    return bool(re.search(
        r"(?:各自|分別|分别|逐一|逐個|逐个|請|请|務必|务必|必須|必须|應該|应该)"
        r"(?:在(?:影片|畫面|视频|画面)(?:中|內|里)?)?"
        r"(?:標明|标明|標示|标示|列出|列明|注明|註明|交代|介紹|介绍|說明|说明|突出|強調|强调)"
        r"|(?:本片|本稿|這條影片|这条视频|影片中|视频中)(?:要|需|應|須|请|請)"
        r"|(?:後期|后期)(?:加上|加入|添加|配上|列出|標示|标示)", phrase))

def match_points(source,plan):
    """Resolve business requests in the actual shot copy. No inference of factual truth."""
    issues=list(source.get('input_issues',[]))
    notes={row['ref']:row for row in source.get('brief',[])}
    links={r:[] for r in notes}
    mapping={a['id']:a.get('sku') for a in plan['assets']}
    for index,shot in enumerate(plan['shots'],1):
        sid=shot["id"]
        points=shot.get("points",{})
        if not isinstance(points,dict):
            issues.append(f'鏡 {sid} 的 points 須按原表位置指向旁白或畫面原文。')
            continue
        refs=shot.get('refs') or []
        skus={mapping[a] for a in shot.get('assets',[]) if a in mapping and mapping[a]}
        for ref in points:
            if ref not in notes or ref not in refs:
                issues.append(f'鏡 {sid} 的重點 {ref} 未對應本表或本鏡引用。')
        for ref in refs:
            if ref not in notes:continue
            note=notes[ref]
            if note.get('unverified'):
                issues.append(f'鏡 {sid} 引用了未核實的補充內容 {ref}。')
            if note['skus'] and not skus.intersection(note['skus']):
                issues.append(f'鏡 {sid} 與 {ref} 的適用貨號不符，請核對 '+ '、'.join(note['skus']))
            if ref not in points:continue
            phrase=points[ref]
            if (not isinstance(phrase,str) or not phrase.strip() or
                not any(phrase in shot[k] for k in ('vo','visual'))):
                issues.append(f'鏡 {sid} 的 {ref} 摘句未見於本鏡畫面或旁白。')
                continue
            if editorial_instruction(phrase):
                issues.append(f'鏡 {sid} 的 {ref} 引用的是製作要求，請直接摘錄要呈現的名稱、角色、條件或參數。')
                continue
            if len(re.sub(r"[\W_]+","",phrase))<3 and norm(phrase)!=norm(note["value"]):
                issues.append(f'鏡 {sid} 的 {ref} 摘句過短，請引用有實質內容的原句。')
                continue
            links[ref].append({'index':index,'shot':sid,'section':shot['section'],'quote':phrase,
                               'channel':'旁白' if phrase in shot['vo'] else '畫面'})
    specs=plan.get("requirements",{})
    if not isinstance(specs,dict) or not set(specs)<=set(notes):
        issues.append('必講核對項須對應本表實際的補充位置。')
        specs={}
    for ref,note in notes.items():
        rules=specs.get(ref,[])
        if not rules and note['priority']==CORE:
            issues.append(f'{ref} 未拆分必講要求，請列出原表關鍵字及需同鏡交代的內容。')
            continue
        if not isinstance(rules,list):
            issues.append(ref+' 必講項目須逐條核實。');continue
        for rule in rules:
            if not isinstance(rule,dict):
                issues.append(ref+' 必講核對項格式錯誤。');continue
            fact=rule.get("source","")
            terms=rule.get("terms",[])
            if not isinstance(fact,str) or not fact.strip() or fact not in note['value']:
                issues.append(ref+' 指定的原文在企業表中找不到，請核對最新內容。')
            if (not isinstance(terms,list) or not terms or
                    any(not isinstance(q,str) or not q.strip() for q in terms)):
                issues.append(ref+' 需核對的畫面或旁白關鍵詞不能為空。');continue
            if not any(all(norm(q) in norm(piece["quote"]) for q in terms) for piece in links[ref]):
                issues.append(f'{ref} 未找到同時包括「'+ '、'.join(terms)+'」的畫面或旁白摘句。')
    decisions=plan.get("omissions",{})
    if not isinstance(decisions,dict) or not set(decisions)<=set(notes):
        issues.append('未採用說明必須對應本表的實際重點。')
        decisions={}
    for ref in decisions:
        if links.get(ref):issues.append(f'{ref} 已有鏡頭引用，請移除重複的未採用說明。')
    rows=[]
    for ref,note in notes.items():
        hits=links[ref]
        reason=decisions.get(ref,'')
        if not isinstance(reason,str):
            issues.append(ref+' 的未採用理由須為文字。');reason=''
        if not hits and note['priority']==CORE:
            issues.append(f'{ref}「{note["topic"]}」為必講內容。請核實並對應到具體的畫面或旁白，不能默默刪去。')
        elif not hits and note['priority']==PREFER and not reason.strip():
            issues.append(f'{ref}「{note["topic"]}」尚未編排，請採用或在 omissions 說明原因。')
        rows.append({k:note[k] for k in ('ref','topic','scope','priority')}|
                    {'placements':hits,'reason':reason.strip() if not hits else ''})
    if issues:raise ValueError('\n'.join(dict.fromkeys(issues)))
    return rows

def brief_summary(traces):
    required=[n for n in traces if n['priority']==CORE]
    used=sum(bool(n['placements']) for n in traces)
    return f'企業重點已定位 {used}/{len(traces)} 項，當中 {len(required)} 項必講內容已對應摘句。原意、角色及說法仍須人工核對。' 


def trace_html(traces,links=False):
    from html import escape
    def e(t):return escape(str(t),quote=True)
    if not traces:return ''
    rows=[]
    for row in traces:
        hits=[]
        for piece in row['placements']:
            label='鏡 '+e(piece['shot'])+'　'+e(piece['channel'])
            destination=('#' if links else '../index.html#')+'shot-'+str(piece.get("index",1))
            hits.append(f'<a href="{destination}">{label}</a>　「{e(piece["quote"])}」')
        info='<br>'.join(hits) if hits else '未採用　'+e(row.get("reason") or '未列為本片重點')
        rows.append('<li style="margin:12px 0;overflow-wrap:anywhere"><b>'+e(row['priority'])+'　'+e(row['topic'])+
                    '</b><br><small>'+e(row['scope'])+'　'+e(row['ref'])+'</small><br>'+info+'</li>')
    return '<section class="comparison"><h3>企業重點與鏡頭對照</h3><ol>'+''.join(rows)+'</ol></section>'
