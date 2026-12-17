#!/usr/bin/env python3
"""Read-only recheck of a returned Excel and this version's unpacked script folder."""
import argparse
import io
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile,BadZipFile
from xml.etree.ElementTree import ParseError
from intake import extract
from package import export,require,review
from brief import match_points
from delivery import item_paths
from infoai import learning_summary


def compare_document(left,right):
    with ZipFile(io.BytesIO(left)) as a, ZipFile(io.BytesIO(right)) as b:
        # Core properties and zip timestamps can change on a different computer.
        def essential(doc):
            return {n for n in doc.namelist() if n != "docProps/core.xml" and not n.endswith("/")}
        return (a.testzip() is None and essential(a)==essential(b)
                and all(a.read(k)==b.read(k) for k in essential(a)))


def verify(workbook,folder,archive=None,*,require_brand_evidence=False):
    source=extract(workbook)
    folder=folder.resolve()
    current=folder/'storyboard.json'
    require(current.is_file() and not current.is_symlink(),'請先解壓並選取含 storyboard.json 的資料夾。')
    plan=json.loads(current.read_text(encoding='utf-8-sig'))
    require('source_state' in plan,'這份舊稿沒有來源記錄，請人工核對原表後用通用版另存一份。')
    review(source,plan)
    require(match_points(source,plan)==plan.get('brief_trace',[]),'企業要求的鏡頭定位已變更，請重新導出。')
    media=folder/'參考圖'
    require(not media.is_symlink(),'請使用本次輸出的圖片目錄。')
    with tempfile.TemporaryDirectory(prefix="hm-verify-") as tmp:
        rebuilt=Path(tmp)/"copy"
        export(source,plan,rebuilt,media if media.is_dir() else None)
        names={q.relative_to(rebuilt) for q in rebuilt.rglob('*') if q.is_file()}
        issues=[]
        for rel in sorted(names):
            a=folder/rel
            if not a.is_file() or a.is_symlink() or folder not in a.resolve().parents:
                issues.append("缺失或路徑不符　"+str(rel));continue
            left=a.read_bytes()
            right=(rebuilt/rel).read_bytes()
            if rel.suffix=='.docx':
                equal=compare_document(left,right)
            elif rel.suffix=='.json':
                equal=json.loads(left)==json.loads(right)
            else:
                equal=left==right
            if not equal:issues.append('輸出有差異　'+str(rel))
        for sub in ('參考圖','九項成果'):
            for artifact in (folder/sub).glob('*'):
                if artifact.is_file() and not artifact.name.startswith('.') and artifact.relative_to(folder) not in names:
                    issues.append('多餘的舊檔　'+str(artifact.relative_to(folder)))
        if archive:
            with ZipFile(archive) as z:
                if z.testzip() or len(z.namelist())!=len(names) or set(z.namelist())!={p.as_posix() for p in names}:
                    issues.append('壓縮檔的文件目錄與腳本包不一致。')
                elif not issues:
                    for rel in names:
                        if (folder/rel).read_bytes()!=z.read(rel.as_posix()):issues.append('壓縮檔內容有差異　'+str(rel))
        require(not issues,'\n'.join(issues))
    summary=learning_summary(plan)
    if require_brand_evidence and summary['internal_only']:
        reasons=summary['brand_evidence_gaps'][:]
        if plan.get('internal_only'):reasons.append('原表限內部使用')
        raise ValueError('僅可內部核對，正式送審仍需處理　'+'、'.join(reasons))
    return {'infoAI':summary,'brand':plan['brand'],'series':plan['series'],'products':len(source['products']),
            'shots':len(plan['shots']),'seconds':plan['duration_seconds'],'items':len(item_paths()),
            'located':sum(bool(row['placements']) for row in plan.get('brief_trace',[])),
            'mandatory':sum(row['priority']=='必須介紹' for row in plan.get('brief_trace',[])),
            'archive_checked':bool(archive),
            'scope':'同版資料、編排與文件一致性。仍需核實事實、原意、素材授權及試讀。'}


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('workbook',type=Path)
    ap.add_argument('folder',type=Path)
    ap.add_argument('--zip',dest='archive',type=Path)
    ap.add_argument('--require-brand-evidence',action='store_true',help='正式送審前另查品牌專屬依據和原表限用聲明')
    args=ap.parse_args()
    try:
        print(json.dumps(verify(**vars(args)),ensure_ascii=False,indent=2))
    except (ValueError,TypeError,OSError,KeyError,ImportError,BadZipFile,ParseError) as e:
        ap.exit(2,'核對未通過　'+str(e)+'\n')
