"""Nine reusable series deliverables. No remote access or media generation."""
from pathlib import Path
from infoai import learning_by_shot, learning_lines
from html import unescape
import io
import json
import zipfile
import xml.etree.ElementTree as ET

_NAMES = (
    '01 產品營銷分析.html', '02 完整影片腳本.txt', '03 逐鏡分鏡表.html',
    '04 圖片提示詞.txt', '05 影片提示詞.txt', '06 旁白文稿.txt',
    '07 素材需求清單.html', '08 storyboard.json', '09 自動質量審核.html',
)


def item_paths():
    return tuple(Path("九項成果") / name for name in _NAMES)


def _time(t):
    return f"{t//60:02d}:{t%60:02d}"


def narrative(plan):
    intro = [plan['title'], f"{plan['brand']}　{plan['series']}", f"{plan['language']}　{len(plan['shots'])} 鏡　03:20"]
    if plan.get('intro'):
        intro.extend(['',plan['intro']])
    learn=learning_by_shot(plan)
    section=None
    for shot in plan['shots']:
        if shot['section']!=section:
            section=shot['section']
            intro.extend(['','【'+section+'】'])
        intro.extend(['',f"{_time(shot['start'])}–{_time(shot['end'])}　{shot['id']}　{shot.get('title','')}".rstrip(),
                      *learning_lines(learn[shot['id']]),
                      '畫面　'+shot['visual'], '旁白　'+shot['vo']])
    return '\n'.join(intro)+'\n'


def check_files(files, plan, document):
    """Catch a stale copy or missing shot before writing any user-facing file."""
    def check(condition, name):
        if not condition:
            raise ValueError("Incomplete or inconsistent export: "+name)
    parts=['']+[files[p].decode('utf-8-sig') for p in item_paths()]
    check(all(p.strip() for p in parts[1:]),'nine files')
    check(parts[6].encode('utf8')==files[Path('旁白.txt')],'narration')
    check(parts[8].encode('utf8')==files[Path('storyboard.json')],'storyboard')
    check(json.loads(parts[8])['shots']==plan['shots'],'shot data')
    shot_list=unescape(parts[3])
    web=unescape(files[Path('index.html')].decode('utf-8'))
    with zipfile.ZipFile(io.BytesIO(files[Path(document)])) as doc:
        check(doc.testzip() is None,"Word")
        root=ET.fromstring(doc.read('word/document.xml'))
        text=''.join(t.text or '' for t in root.iterfind('.//{*}t'))
        # Word stores tabs as separate elements.
        text=''.join(text.split())
        for image in root.iterfind('.//{*}blip'):
            check(not any(k.endswith('}link') for k in image.attrib), 'embedded image')
        if any(a.get("file") for a in plan['assets']):
            check(any(f.startswith('word/media/') for f in doc.namelist()),'Word pictures')
    for s in plan['shots']:
        for key,values in [('visual',(parts[2],shot_list)),('vo',(parts[2],parts[6],shot_list)),
                           ('image_prompt',(parts[4],)),('video_prompt',(parts[5],))]:
            val=s[key].strip()
            check(all(val in body for body in (*values,web)),s['id']+' '+key)
            check(''.join(val.split()) in text,s['id']+' Word '+key)
    for sid, points in learning_by_shot(plan).items():
        for lesson in points:
            tm,topic=_time(lesson['at']),lesson['topic']
            for content, key in ((parts[2],'script'), (shot_list,'shot table'),
                                 (web,'preview'), (unescape(parts[9]),'audit')):
                check(tm in content and topic in content, f'{sid} infoAI {key}')
            check(tm in text and ''.join(topic.split()) in text, sid+' Word infoAI')
    for a in plan['assets']:
        if a.get('file'):
            check(Path('參考圖')/a['file'] in files,'material '+a['id'])
