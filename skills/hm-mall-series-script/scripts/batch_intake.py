#!/usr/bin/env python3
"""Isolate each submitted workbook. Never combine two submissions implicitly."""
import argparse
import json
import zipfile
from pathlib import Path
from xml.etree.ElementTree import ParseError
from brief import norm
from intake import extract
from needs import preflight,checklist


def inspect_many(files,dest):
    dest.mkdir(parents=True,exist_ok=False)
    rows=[];by_key={}
    for i,f in enumerate(files,1):
        seq=f'{i:03d}'
        folder=dest/seq
        folder.mkdir()
        record={'folder':seq,'source':f.name,'brand':'','series':'','issues':[]}
        rows.append(record)
        try:
            data=extract(f,folder/'表內圖片')
        except (zipfile.BadZipFile,KeyError,IndexError,ValueError,OSError,ParseError) as exc:
            record['issues'].append(f'無法讀取，請核對是否為有效的 .xlsx 檔案（{type(exc).__name__}）。')
            record['status']='核對格式'
            continue
        (folder/'intake.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        (folder/'收表核對.txt').write_text(checklist(data),encoding='utf-8-sig')
        def field(k):
            return data['fields'].get(k,{}).get('value','')
        brand=field('品牌') or field('品牌或企業')
        series=field('系列名稱')
        issues=preflight(data)[0]
        record.update(brand=brand,series=series,issues=issues,
                      status='核對資料' if issues else '可進入選題',
                      sku_rows=len(data['products']),
                      mandatory=sum(r['priority']=='必須介紹' for r in data.get('brief',[])))
        if brand and series:
            by_key.setdefault((norm(brand),norm(series)),[]).append(record)
    for matches in by_key.values():
        if len(matches)>1:
            for row in matches:
                row['status']='核對版本'
                row['issues'].append('同一品牌與系列有多份資料，先核對版本與適用範圍，勿直接合併或覆蓋。')
    (dest/'批次索引.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['HM MALL　批次收表核對','各份資料獨立存放。此表只列收表狀況，未驗證產品事實。','']
    for row in rows:
        lines.append(f'{row["folder"]}　{row["status"]}　{row["brand"]}　{row["series"]}　{row["source"]}')
        lines.extend('　'+v for v in row['issues'])
    (dest/'批次收表核對.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    return rows


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('workbooks',nargs='+',type=Path)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    try:
        for row in inspect_many(args.workbooks,args.out):
            print(row['folder'],row['source'],row['status'])
    except FileExistsError:
        ap.exit(2,'請指定尚未使用的新目錄。\n')
