"""Offline cast contract for complete deliveries; wording checks are scoped hints."""
import re
import unicodedata
from pathlib import Path

USES = {'露脸', '露臉', '手部', '旁白', '对白', '對白', '背影', '主觀視角', '提及', '操作', '局部'}
VISIBLE = USES - {'旁白', '对白', '對白', '提及'}
# These are cues to review, not a claim to understand every story. In particular,
# pronouns and craft terms such as 手彩 / 手描 / 手繪 are not person detectors.
PERSON = re.compile(r'阿[\u4e00-\u9fff]|女兒|女儿|母親|母亲|父親|父亲|媽媽|妈妈|爸爸|母女|父女|母子|父子|鄰居|邻居|客人|朋友|店員|店员|主持人|主播')
ACTION = re.compile(r'敲[門门]|只(?:見|见|拍|露)(?:到)?手|手部|雙手|双手|兩手|两手|手指|手腕|伸手|左手|右手|手(?:從|从|把|將|将|送|托|提|拿|放|握|已|正|上)|[一另兩两]隻手|[一另两兩]只手|只出[聲声]|主[觀观][視视]角|第一人[稱称][視视]角|(?:客人|人物)的[視视]角')
SHOT_FIELDS = ('title', 'visual', 'vo', 'video_prompt', 'image_prompt', 'stage', 'audio', 'cut')
STORY_FIELDS = ('title', 'intro', 'analysis', 'review')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value, where):
    require(isinstance(value, str) and value.strip(), where + ' 須為非空文字')
    return value


def identity(value):
    return unicodedata.normalize('NFKC', value).strip().casefold()


def pixels(path, *, artwork=False):
    from PIL import Image
    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        im.load()
        rgba = im.convert('RGBA')
        require(rgba.getchannel('A').getbbox() is not None, f'{path.name} 不可為全透明空圖')
        if artwork:
            require(rgba.getcolors(1) is None,f'{path.name} 不能使用純色佔位圖作角色或情境參考')
        return rgba.size, rgba.tobytes()


def validate_assets(cast, portraits, product_paths):
    """Reject duplicate decoded art, renamed product originals and mixed folders."""
    if not cast:
        return
    root = Path(portraits)
    expected = {c['image'] for c in cast}
    actual = {p.name for p in root.iterdir() if p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp')}
    require(actual == expected, '人物圖目錄須只含本片清單圖片，請移除混片或未登記圖片：' + '、'.join(sorted(actual - expected)))
    product_art = [pixels(p) for p in product_paths if p.is_file()]
    seen = []
    for c in cast:
        art = pixels(root / c['image'],artwork=True)
        require(art not in seen, f"{c['id']} 多個人物不可共用相同原圖或相同像素圖片")
        require(art not in product_art, f"{c['id']} 人物圖不可重用商品參考圖")
        seen.append(art)


def validate_roles(story, layout, cast):
    text(layout.get('script_type'), 'script_type')
    require(layout.get('mode') in ('cast', 'product'), '完整交付 mode 須為 cast 或 product')
    require(layout.get('storyboard_title') == story.get('title'), '完整交付 storyboard_title 必須與本片相符')
    require(all(isinstance(f, dict) and f.get('composition') for f in layout['frames']), '完整交付必須有全套逐鏡構圖')
    by_id = {c['id']: c for c in cast}
    names = set()
    alias_ids = {}
    for c in cast:
        key = identity(c['name'])
        require(key not in names, f"重複人物姓名 {c['name']}")
        names.add(key)
        aliases = c.get('aliases', [])
        require(isinstance(aliases, list), f"{c['id']}.aliases 須為陣列")
        for alias in [c['name'], *aliases]:
            text(alias, f"{c['id']}.aliases")
            key = identity(alias)
            require(key not in alias_ids or alias_ids[key] == c['id'], f'人物稱呼重複：{alias}')
            alias_ids[key] = c['id']
    mapped = {cid: set() for cid in by_id}
    roles_by_shot = {}
    for f in layout['frames']:
        sid = f.get('id')
        roles = f.get('roles')
        require(isinstance(roles, list), f'鏡 {sid}.roles 必須明列陣列；純產品鏡頭用 []')
        seen = set()
        for role in roles:
            require(isinstance(role, dict) and set(role) == {'id', 'use'}, f'鏡 {sid}.roles 須為 id/use 物件')
            cid, use = role['id'], role['use']
            require(isinstance(cid, str) and cid in by_id, f'鏡 {sid} 引用未知人物 {cid}')
            require(isinstance(use, str) and use in USES, f'鏡 {sid} 人物用途不支援：{use}')
            require((cid, use) not in seen, f'鏡 {sid} 重複人物用途 {cid}/{use}')
            seen.add((cid, use))
            mapped[cid].add(sid)
        roles_by_shot[sid] = roles
    for c in cast:
        require(mapped[c['id']] == set(c['shots']), f"{c['id']}.shots 與逐鏡 roles 不一致，可能漏標或混片")
    require(bool(cast) == (layout['mode'] == 'cast'), 'cast 須有完整人物清單；product 須確實無人物')
    exceptions = layout.get('role_exceptions', [])
    require(isinstance(exceptions, list), 'role_exceptions 須為陣列')
    exemption = {}
    for ex in exceptions:
        require(isinstance(ex, dict) and set(ex) == {'shot', 'field', 'match', 'reason'}, '誤報豁免須含 shot/field/match/reason')
        for k in ex:
            text(ex[k], 'role_exceptions.' + k)
        key = (ex['shot'], ex['field'], ex['match'])
        require(key not in exemption, '重複的角色誤報豁免')
        exemption[key] = ex
    used = set()
    issues = []
    def scan(sid, field, value, roles):
        if isinstance(value, list):
            value = '\n'.join(v for v in value if isinstance(v, str))
        if not isinstance(value, str):
            return
        active = {r['id'] for r in roles}
        cues = [(m.group(), 'person') for m in PERSON.finditer(value)] + [(m.group(), 'action') for m in ACTION.finditer(value)]
        # Declared names/aliases also catch proper names outside the small cue list.
        cues += [(alias, 'declared') for alias in alias_ids if alias in identity(value)]
        for cue, kind in sorted(set(cues)):
            key = (sid, field, cue)
            if key in exemption:
                used.add(key)
                continue
            cid = alias_ids.get(identity(cue))
            if cid:
                ok = cid in active
            elif kind == 'action':
                ok = bool(active) if sid == '$story' or field == 'vo' else any(r['use'] in VISIBLE or ('出' in cue and r['use'] in {'旁白', '对白', '對白'}) for r in roles)
            elif cue in ('母女', '父女', '母子', '父子'):
                ok = len(active) >= 2
            else:
                ok = False
            if not ok:
                issues.append(f'{sid}.{field}「{cue}」需核對人物及用途（補 roles / 人物 aliases；誤報用精確 role_exceptions 記錄）')
    all_roles = [{'id': cid, 'use': '提及'} for cid in by_id]
    for field in STORY_FIELDS:
        scan('$story', field, story.get(field), all_roles)
    for s, f in zip(story['shots'], layout['frames']):
        for field in SHOT_FIELDS:
            scan(s['id'], field, s.get(field) if field in s else f.get(field), roles_by_shot[f['id']])
    require(not issues, '人物措辭核對提醒，完整包尚未通過：\n' + '\n'.join(dict.fromkeys(issues)))
    require(used == set(exemption), 'role_exceptions 包含未命中的鏡號、欄位或文字，禁止跨稿沿用豁免')
    return exceptions
