"""Keep actor originals, character turnarounds and shot references separate."""
import base64
import json
from pathlib import Path


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def bind_plan(doc, layout):
    """Persist the actual shot assignment in the script's two JSON copies."""
    actors=layout.get('characters') or []
    check(isinstance(actors,list) and all(isinstance(a,dict) for a in actors),'請檢查人物資料')
    mode=layout['mode']
    style=layout['script_type'].strip()
    selection=layout.get('template_selection') or {}
    if selection:
        check(isinstance(selection,dict) and selection.get('name')==style, '選定模板名稱與 script_type 不符')
        check(isinstance(selection.get('selected_by'),str) and selection['selected_by'].strip(),'請記錄誰選定此講法')
        selection={k:selection[k] for k in ('name','version','selected_by') if isinstance(selection.get(k),str)}
    amap={a['id']:a['name'] for a in actors}
    doc['script_type']=style
    doc['template_selection']=selection
    doc['cast_index']=[{k:a[k] for k in ('id','name','shots','description','image','turnaround') if k in a} for a in actors]
    check(len(doc['shots'])==len(layout['frames']),'故事板和分鏡數量不一致')
    for s,f in zip(doc['shots'],layout['frames']):
        check(s.get('id')==f.get('id'),'故事板與分鏡順序不符')
        roles=f.get('roles')
        check(isinstance(roles,list),'每鏡需要 roles 陣列')
        grouped={}
        for r in roles:
            check(isinstance(r,dict) and r.get('id') in amap and isinstance(r.get('use'),str), '無效人物或用途')
            grouped.setdefault(r['id'],[]).append(r['use'])
        s['roles']=roles
        s['role_line']='　'.join(amap[i]+'（'+'、'.join(u)+'）' for i,u in grouped.items())
        if f.get('still'):
            s['still']=f['still']
        else:
            s.pop('still',None)


def supplements(data,layout,root):
    from board import portrait_filename, read_portrait
    from cast_contract import pixels
    sets=[('turnaround','characters','角色三視圖'),('still','frames','情境參考')]
    pending=[]
    for field,collection,folder in sets:
        for spec,item in zip(layout.get(collection,[]),data.get(collection,[])):
            if field not in spec:continue
            name=portrait_filename(spec[field],field)
            check(name.lower().endswith('.png') and not name.startswith('.') and ':' not in name,'補充圖僅可用 PNG 檔名')
            pending.append((name,item,field,folder))
    if not pending:
        check(root is None,'沒有宣告補充圖，請移除 --supplements')
        return
    check(root and root.is_dir() and not root.is_symlink(),'找不到本片獨立的補充圖目錄')
    expected={x[0] for x in pending}
    check(len(expected)==len(pending),'不同參考圖須各有一份檔案')
    actual={p.name for p in root.iterdir() if p.suffix.lower() in ('.png','.jpg','.jpeg','.webp')}
    check(actual==expected,'補充圖缺失或夾雜其他檔案，請核對本片圖像清單')
    used=set()
    for name,item,field,folder in pending:
        f=root/name
        check(f.is_file() and not f.is_symlink() and f.resolve().parent==root.resolve(),'補充圖路徑不符')
        raw,_,w,h=read_portrait(f,field,name)
        check(pixels(f,artwork=True)[0]==(w,h),'無效圖檔')
        check(raw not in used,'兩項補充圖請分開提供')
        used.add(raw)
        check('data:image/png;base64,'+base64.b64encode(raw).decode('ascii') not in
              {a['src'] for table in ('images','cast_images') for a in data.get(table,{}).values()},
              '請勿沿用人物主圖或商品圖片充當三視圖或情境圖')
        item[field]=name
        item[field+'_src']='data:image/png;base64,'+base64.b64encode(raw).decode('ascii')


def export_manifest(doc,layout,target,root):
    index={'title':doc['title'],'script_type':doc['script_type'],'mode':layout['mode'],
           'template_selection':doc.get('template_selection',{}),'characters':[],
           'shots':[], 'reference_scope':'AI 角色圖、情境圖及構圖只作拍攝參考，商品以實物為準。'}
    def copy_extra(folder,name):
        check(name and Path(name).name==name and '/' not in name and '\\' not in name and ':' not in name and name.lower().endswith('.png'),'補充圖檔名不符')
        f=root/name
        check(f.is_file() and not f.is_symlink() and f.resolve().parent==root.resolve(),'補充圖不在本片目錄')
        sub=target/folder
        sub.mkdir(exist_ok=True)
        with (sub/name).open('xb') as stream:
            stream.write(f.read_bytes())
        return folder+'/'+name
    for a in doc['cast_index']:
        who={**a, 'image':'AI角色圖/'+a['image']}
        if a.get('turnaround'):who['turnaround']=copy_extra('角色三視圖',a['turnaround'])
        index['characters'].append(who)
    from infoai import learning_by_shot
    by_shot=learning_by_shot(doc)
    for s,f in zip(doc['shots'],layout['frames']):
        row={k:s[k] for k in ('id','start','end','section','title','roles','assets','vo','visual')}
        row['knowledge']=by_shot[s['id']]
        row.update({k:f[k] for k in ('scale','angle','move','stage','audio','cut')})
        if f.get('still'):row['still']=copy_extra('情境參考',f['still'])
        index['shots'].append(row)
    (target/'製作對照.json').write_text(json.dumps(index,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return {'turnarounds':sum('turnaround' in a for a in index['characters']),
            'stills':sum('still' in f for f in index['shots'])}


def export_mobile(exe,board,target,prefix):
    import subprocess
    from PIL import Image
    dest=target/'手機PNG'
    run=subprocess.run([exe,str(Path(__file__).with_name('mobile.cjs')),str(board),'--out',str(dest),'--prefix',prefix],
                       capture_output=True,encoding='utf-8')
    check(run.returncode==0,run.stderr.strip() or '手機故事板輸出失敗')
    receipt=json.loads(run.stdout)
    data=json.loads((target/'製作對照.json').read_text(encoding='utf8'))
    shots=receipt['storyboard']
    check([sid for row in shots for sid in row['shots']]==[f['id'] for f in data['shots']],'手機版缺少鏡頭或順序有誤')
    check([sid for group in receipt.get('overview',[]) for sid in group['shots']]==[f['id'] for f in data['shots']],'總覽缺鏡或順序有誤')
    expected={q['filename'] for q in receipt['overview']+shots}
    if data['characters']: expected.add(prefix+'-cast.png')
    pics=sorted(dest.glob('*.png'))
    check({file.name for file in pics}==expected,'手機版清單與實際圖片不符')
    check(pics and len(pics)>=len(shots),'手機版缺少檔案')
    if data['characters']:check((dest/(prefix+'-cast.png')).is_file(),'手機版缺少人物卡')
    for path in pics:
        with Image.open(path) as im:
            check(im.format=='PNG' and im.width>0 and 0<im.height<=4096,'手機圖檔格式不符')
            im.verify()
    return len(pics)
