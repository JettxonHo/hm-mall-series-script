#!/usr/bin/env python3
"""Build the internal script and storyboard package. Brand approval is a separate step before video production."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED
from xml.etree.ElementTree import ParseError
from board import read_json, require, string
from intake import extract
from package import export
from verify_delivery import verify
from production_art import bind_plan, export_manifest, export_mobile


def fresh(path):
    require(not (path.exists() or path.is_symlink()), '請選全新輸出位置，原件不會被覆蓋：'+path.name)


def build(workbook, plan, layout, out, pictures=None, portraits=None, archive=None, supplements=None, mobile=None, prefix="story"):
    fresh(out)
    if archive:
        require(archive.suffix.lower()=='.zip', '請指定新的 .zip 壓縮檔')
        fresh(archive)
        require(out.resolve() not in archive.resolve().parents and archive.resolve() not in out.resolve().parents,
                '壓縮檔與輸出資料夾請分開放置')
    require(workbook.suffix.lower()=='.xlsx','請提供本片的 Excel 原表')
    doc=read_json(plan)
    frame_list=read_json(layout)
    require(isinstance(doc,dict) and isinstance(frame_list,dict),'請核對計劃及構圖格式')
    require(frame_list.get('storyboard_title')==doc.get('title') and doc.get('title'),'片名不一致，請核對本片編排')
    require(isinstance(frame_list.get('frames'),list) and frame_list['frames'] and
            all(isinstance(f,dict) and f.get('composition') for f in frame_list['frames']),
            '完整故事板須逐鏡提供構圖。只有商品圖時，先以 board.py 匯出參考版。')
    mode=frame_list.get('mode')
    string(frame_list.get('script_type'), 'script_type')
    require(mode in ('product','cast'),'完整交付請指定 product 或 cast')
    require(mode=='cast' or not (frame_list.get('characters') or portraits),
            '純商品稿不應附人物資料')
    require(mode=='product' or (portraits and frame_list.get('characters')),
            '人物稿需要角色設定與已生成的角色圖。可先獨立交付腳本。')
    bind_plan(doc,frame_list)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hm-story-',dir=out.parent) as wrk:
        base=Path(wrk)
        target=base/'final'
        script=target/'腳本包'
        source=extract(workbook)
        export(source,doc,script,pictures)
        qa=verify(workbook,script)
        qa.pop('archive_checked',None)  # The combined ZIP is checked below.
        visual=target/'視覺故事板.html'
        args=[sys.executable,'-B',str(Path(__file__).with_name('board.py')),str(script),
              '--layout',str(layout),'--out',str(visual),'--complete']
        if portraits: args.extend(['--portraits',str(portraits)])
        if supplements: args.extend(['--supplements',str(supplements)])
        ran=subprocess.run(args,capture_output=True,encoding='utf8',env={**os.environ,'PYTHONUTF8':'1'})
        require(ran.returncode==0 and visual.is_file(), ran.stderr.strip() or '無法匯出故事板')
        report={'script':qa,'script_type':frame_list['script_type'],'role_exceptions':frame_list.get('role_exceptions',[]),'mode':mode,'frames':len(frame_list['frames']),'characters':0,
                'notes':[s for s in ran.stdout.splitlines() if s.startswith(('待拍','提示'))]}
        report['combined_archive_checked']=False
        # A successful file check never constitutes the brand's approval.
        report['brand_review']={
            'title':doc['title'],
            'materials':['完整腳本','Storyboard','資產圖'],
            'next':'內部核對後用 brand_review.py 另存同版送審稿，由團隊交品牌方審批。',
            'condition':'只可製作品牌方明確批准三項材料的版本。內容有改動須重新送審。'
        }
        if qa['infoAI']['internal_only']:
            report['brand_review']['next']='僅限內部核對。先補品牌資料、核實授權，再重導同版的三項內容。'
        if mode=='cast':
            dest=target/'AI角色圖'
            dest.mkdir()
            for actor in frame_list['characters']:
                name=actor['image']
                file=portraits/name
                require(name==Path(name).name and not file.is_symlink() and file.is_file()
                        and file.resolve().parent==portraits.resolve(),'人物圖檔名或路徑不符')
                require(file.suffix.lower()=='.png','完整人物資產必須為 PNG')
                with (dest/name).open('xb') as handle:
                    handle.write(file.read_bytes())
                report['characters']+=1
        report.update(export_manifest(doc,frame_list,target,supplements))
        if mobile:
            report['mobile_png']=export_mobile(mobile,visual,target,prefix)
        if archive:
            archive.parent.mkdir(parents=True,exist_ok=True)
            names={q.relative_to(target).as_posix():q for q in target.rglob('*') if q.is_file()}
            temp_archive=base/'full.zip'
            with ZipFile(temp_archive,'x',ZIP_DEFLATED) as z:
                for name,src in sorted(names.items()):z.write(src,name)
            with ZipFile(temp_archive) as z:
                require(z.testzip() is None and sorted(z.namelist())==sorted(names)
                        and all(z.read(name)==src.read_bytes() for name,src in names.items()),'交接檔內容有差異')
            report['files']=len(names)
            report['combined_archive_checked']=True
        fresh(out)
        if archive:
            with archive.open('xb') as dest, temp_archive.open('rb') as src:shutil.copyfileobj(src,dest)
        target.rename(out)
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ('workbook','plan','layout'):ap.add_argument(k,type=Path)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--pictures',type=Path)
    ap.add_argument('--portraits',type=Path)
    ap.add_argument('--supplements',type=Path,help='分開放置已登記的三視圖及情境圖')
    ap.add_argument('--mobile',metavar='NODE',help='另外使用本機 Node.js 匯出手機 PNG')
    ap.add_argument('--prefix',default='story',help='手機圖檔的英文字首')
    ap.add_argument('--zip',type=Path,dest='archive')
    try:print(json.dumps(build(**vars(ap.parse_args())),ensure_ascii=False,indent=2))
    except (ValueError,KeyError,TypeError,OSError,ParseError,ImportError,BadZipFile) as exc:
        ap.exit(2,'交接檔未通過核對　'+str(exc)+'\n')


if __name__=='__main__':main()
