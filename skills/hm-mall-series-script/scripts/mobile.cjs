#!/usr/bin/env node
'use strict'

// Mobile PNG storyboard exporter.
//
// The input is deliberately treated as a data container, not as a webpage:
// only the JSON in <script id="payload"> is read. The input HTML is never
// navigated or evaluated. This keeps a storyboard with arbitrary host-page
// scripts harmless while retaining the original composition and reference
// images in the payload.

const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')

const VIEWPORT_WIDTH = 386
const DEVICE_SCALE_FACTOR = 2
const MAX_HEIGHT = 4096
const MAX_SHOTS = 6

const esc = (value) => String(value == null ? '' : value)
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  .replace(/'/g, '&#39;')

const text = (value) => String(value == null ? '' : value).trim()
const pad = (value, width = 2) => String(value == null ? '' : value).padStart(width, '0')

function fail(message, code = 1) {
  const error = new Error(message)
  error.exitCode = code
  throw error
}

function parseArgs(argv) {
  const args = [...argv]
  if (!args.length || args.includes('--help') || args.includes('-h')) {
    return { help: true }
  }
  const result = { input: '', out: '', prefix: 'storyboard' }
  const positionals = []
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i]
    if (arg === '--out' || arg === '-o') {
      result.out = args[++i] || ''
    } else if (arg.startsWith('--out=')) {
      result.out = arg.slice('--out='.length)
    } else if (arg === '--prefix' || arg === '-p') {
      result.prefix = args[++i] || ''
    } else if (arg.startsWith('--prefix=')) {
      result.prefix = arg.slice('--prefix='.length)
    } else if (arg.startsWith('-')) {
      fail(`未知参数：${arg}`)
    } else {
      positionals.push(arg)
    }
  }
  result.input = positionals[0] || ''
  if (!result.input) fail('缺少故事板 HTML 路径。用法：node mobile.cjs <故事板.html> --out <新目录> --prefix tea')
  if (!result.out) fail('缺少 --out 输出目录。')
  if (!/^[A-Za-z][A-Za-z0-9_-]*$/.test(result.prefix)) {
    fail('--prefix 必须是以英文字母开头的 ASCII 单词（可含数字、_、-）。')
  }
  return result
}

function printHelp() {
  process.stdout.write([
    '用法：',
    '  node mobile.cjs <已完成的視覺故事板.html> --out <全新目錄> --prefix tea',
    '',
    '输出：',
    '  tea-01.png、tea-02.png …　手機寬度 386px 的分組分鏡',
    '  tea-cast.png　　　　　角色設定（原圖 contain，不裁斷）',
    '',
    '只讀取輸入 HTML 內 <script id="payload" type="application/json"> 的 JSON。',
  ].join('\n') + '\n')
}

function readPayload(inputPath) {
  if (!fs.existsSync(inputPath)) fail(`找不到輸入檔案：${inputPath}`)
  const source = fs.readFileSync(inputPath, 'utf8')
  const match = source.match(/<script\b[^>]*\bid\s*=\s*["']payload["'][^>]*>([\s\S]*?)<\/script\s*>/i)
  if (!match) fail('輸入 HTML 沒有可讀取的 <script id="payload"> JSON。')
  const raw = match[1].replace(/^\uFEFF/, '').trim()
  try {
    const payload = JSON.parse(raw)
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) fail('payload 必须是 JSON 对象。')
    if (!Array.isArray(payload.frames) || !payload.frames.length) fail('payload.frames 為空，無法匯出分鏡。')
    return payload
  } catch (error) {
    if (error && error.message && /payload 必须|payload\.frames/.test(error.message)) throw error
    fail(`payload JSON 解析失败：${error.message}`)
  }
}

function ensureOutputDirectory(directory) {
  const absolute = path.resolve(directory)
  if (fs.existsSync(absolute)) {
    const stat = fs.statSync(absolute)
    if (!stat.isDirectory()) fail(`--out 不是目录：${absolute}`)
    const entries = fs.readdirSync(absolute)
    if (entries.length) fail(`--out 必须是全新或空目录：${absolute}`)
  } else {
    fs.mkdirSync(absolute, { recursive: true })
  }
  return absolute
}

function imageDataUri(value) {
  const source = typeof value === 'string' ? value.trim() : ''
  // The payload contract is self-contained. Never put an arbitrary URL into
  // the generated page; otherwise a malformed payload could make a network
  // request during screenshotting.
  return /^data:image\/[a-z0-9.+-]+(?:;[^,]*)?,/i.test(source) ? source : ''
}

function finiteNumber(value, fallback = 0) {
  const number = Number(value)
  return Number.isFinite(number) ? number : fallback
}

function normalizeBox(value) {
  if (!Array.isArray(value) || value.length < 4) return [0, 0, 1, 1]
  const x1 = Math.min(1, Math.max(0, finiteNumber(value[0])))
  const y1 = Math.min(1, Math.max(0, finiteNumber(value[1])))
  const x2 = Math.min(1, Math.max(x1 + 0.0001, finiteNumber(value[2], 1)))
  const y2 = Math.min(1, Math.max(y1 + 0.0001, finiteNumber(value[3], 1)))
  return [x1, y1, x2, y2]
}

function timecode(seconds) {
  const total = Math.max(0, Math.round(finiteNumber(seconds)))
  const minutes = Math.floor(total / 60)
  return `${pad(minutes)}:${pad(total % 60)}`
}

function normalizePayload(payload) {
  const characterList = Array.isArray(payload.characters) ? payload.characters : []
  const characters = characterList.filter((item) => item && typeof item === 'object').map((item, index) => ({
    id: text(item.id) || `C${pad(index + 1)}`,
    name: text(item.name) || text(item.id) || `角色 ${index + 1}`,
    description: text(item.description),
    image: text(item.image),
    portrait: text(item.portrait),
    shots: Array.isArray(item.shots) ? item.shots.map(text).filter(Boolean) : [],
  }))
  const castImages = payload.cast_images && typeof payload.cast_images === 'object'
    ? payload.cast_images
    : {}
  const charById = new Map(characters.map((character) => [character.id, character]))
  const frames = payload.frames.map((frame, index) => ({
    ...(frame && typeof frame === 'object' ? frame : {}),
    id: text(frame && frame.id) || pad(index + 1),
    title: text(frame && frame.title) || `第 ${pad(index + 1)} 鏡`,
    section: text(frame && frame.section) || '分鏡',
    start: finiteNumber(frame && frame.start),
    end: finiteNumber(frame && frame.end, finiteNumber(frame && frame.start)),
    panels: Array.isArray(frame && frame.panels) ? frame.panels : [],
  }))
  return {
    ...payload,
    title: text(payload.title) || '視覺故事板',
    brand: text(payload.brand),
    series: text(payload.series),
    intro: text(payload.intro),
    images: payload.images && typeof payload.images === 'object' ? payload.images : {},
    characters,
    castImages,
    charById,
    frames,
  }
}

function characterImage(character, castImages) {
  if (!character) return { src: '', width: 0, height: 0, file: '' }
  const candidates = []
  if (character.portrait && castImages[character.portrait]) candidates.push(castImages[character.portrait])
  if (character.image && castImages[character.image]) candidates.push(castImages[character.image])
  for (const value of Object.values(castImages)) {
    if (value && typeof value === 'object' && character.image && text(value.file) === character.image) candidates.push(value)
  }
  if (character.image && /^data:image\//i.test(character.image)) candidates.push({ src: character.image })
  const value = candidates.find((item) => item && typeof item === 'object') || {}
  return {
    src: imageDataUri(value.src || value.data || ''),
    width: finiteNumber(value.width),
    height: finiteNumber(value.height),
    file: text(value.file),
  }
}

function resolveCharacter(id, frame, characters, charById) {
  const key = text(id)
  if (charById.has(key)) return charById.get(key)
  const frameCharacters = Array.isArray(frame.characters) ? frame.characters : []
  const fromFrame = frameCharacters.find((item) => text(item && typeof item === 'object' ? (item.id || item.character_id || item.character) : item) === key)
  if (fromFrame && typeof fromFrame === 'object') {
    const fromId = text(fromFrame.id || fromFrame.character_id || fromFrame.character)
    if (charById.has(fromId)) return charById.get(fromId)
  }
  const byName = characters.find((character) => character.name === key || character.image === key)
  return byName || null
}

function useLabel(use) {
  const raw = text(use)
  if (/旁白|旁述|voice|narrat/i.test(raw)) return '旁白'
  if (/對白|对白|dialog/i.test(raw)) return '對白'
  if (/提及|畫外|画外|口述/.test(raw)) return '提及'
  if (/主觀|主观|POV|主視|主视/i.test(raw)) return '主觀視角'
  if (/手部|手/.test(raw)) return '手部'
  if (/出鏡|出镜|露脸|全身|半身|人物/.test(raw)) return '出鏡'
  return raw || '出鏡'
}

function roleEntries(frame, D) {
  const hasRoles = Array.isArray(frame.roles)
  const input = hasRoles
    ? frame.roles
    : (Array.isArray(frame.characters) ? frame.characters : [])
  const byIdentity = new Map()
  const frameCharacterIds = Array.isArray(frame.characters)
    ? frame.characters.map((item) => text(item && typeof item === 'object' ? (item.id || item.character_id || item.character) : item))
    : []
  input.forEach((role, index) => {
    const object = role && typeof role === 'object' ? role : { id: role }
    const rawId = text(object.character_id || object.characterId || object.character || object.person || object.id)
    // Legacy drafts can supply the corresponding identity in frame.characters.
    const character = resolveCharacter(rawId, frame, D.characters, D.charById)
      || (frameCharacterIds[index] ? resolveCharacter(frameCharacterIds[index], frame, D.characters, D.charById) : null)
    const identity = character ? character.id : (rawId || `role-${index}`)
    const entry = byIdentity.get(identity) || {
      id: character ? character.id : rawId,
      name: character ? character.name : (text(object.name) || rawId || '角色參考'),
      character,
      uses: [],
    }
    const use = useLabel(object.use || object.role || object.kind || (hasRoles ? '出鏡' : '出鏡'))
    if (!entry.uses.includes(use)) entry.uses.push(use)
    byIdentity.set(identity, entry)
  })
  return [...byIdentity.values()]
}

function roleUsesForCharacter(character, D) {
  if (!character) return []
  const uses = new Set()
  for (const frame of D.frames) {
    for (const entry of roleEntries(frame, D)) {
      if (entry.character && entry.character.id === character.id) entry.uses.forEach((use) => uses.add(use))
    }
  }
  return [...uses]
}

function scriptType(value) {
  const raw = text(value)
  if (!raw) return ''
  if (/voice|旁白|vo|narrat/i.test(raw)) return '旁白'
  if (/dialog|對白|对白|dialogue/i.test(raw)) return '對白'
  if (/silent|空鏡|空镜/i.test(raw)) return '空鏡'
  return raw
}

function panelHtml(panel, D) {
  const item = panel && typeof panel === 'object' ? panel : {}
  const name = text(item.name) || text(item.caption) || '實物參考'
  const caption = text(item.caption)
  const image = item.image && D.images[item.image] && typeof D.images[item.image] === 'object'
    ? D.images[item.image]
    : null
  const src = imageDataUri(image && image.src)
  let art = '<div class="panel-missing">'+esc(item.status || '待拍畫面')+'</div>'
  if (src) {
    const width = finiteNumber(image.width)
    const height = finiteNumber(image.height)
    const box = normalizeBox(item.box)
    if (width > 0 && height > 0) {
      const x = box[0] * width
      const y = box[1] * height
      const w = Math.max(1, (box[2] - box[0]) * width)
      const h = Math.max(1, (box[3] - box[1]) * height)
      art = `<svg viewBox="${x} ${y} ${w} ${h}" preserveAspectRatio="xMidYMid meet" style="width:auto;height:100%;max-width:100%;aspect-ratio:${w} / ${h};overflow:hidden" aria-label="${esc(name)}"><image href="${esc(src)}" width="${width}" height="${height}" /></svg>`
    } else {
      art = `<img src="${esc(src)}" alt="${esc(name)}" />`
    }
  }
  return `<div class="panel"><div class="panel-art">${art}</div><div class="panel-copy"><b>${esc(name)}</b>${caption && caption !== name ? `<span>${esc(caption)}</span>` : ''}</div></div>`
}

function roleHtml(frame, D) {
  const entries = roleEntries(frame, D)
  if (!entries.length) return ''
  const cards = entries.map((entry) => {
    const info = characterImage(entry.character, D.castImages)
    const picture = info.src
      ? `<img src="${esc(info.src)}" alt="${esc(entry.name)}" />`
      : '<div class="portrait-missing">角色<br>參考</div>'
    const uses = entry.uses.map((use) => `<span class="use-tag ${use.includes('提及') ? 'mention' : use.includes('主觀') ? 'pov' : ''}">${esc(use)}</span>`).join('')
    return `<div class="role-card"><div class="role-photo">${picture}</div><div class="role-copy"><b>${esc(entry.name)}</b><div class="use-tags">${uses}</div></div></div>`
  }).join('')
  return `<div class="roles"><div class="roles-heading"><span>角色參考</span><small>AI 角色設定</small></div><div class="role-grid">${cards}</div></div>`
}

function compositionHtml(frame) {
  const src = imageDataUri(frame.composition)
  if (!src) return '<div class="composition-missing">構圖示意<br><small>未提供</small></div>'
  return `<img src="${esc(src)}" alt="鏡 ${esc(frame.id)} 構圖示意" />`
}

function shotHtml(frame, D) {
  const panels = frame.panels.filter(p=>p.image||!frame.composition||
    !['原理圖解','後期字卡','聲音設計','自備道具'].includes(p.status)).map((panel) => panelHtml(panel, D)).join('')
  const panelSection = panels
    ? `<div class="refs" style="--panel-count:${Math.min(3, Math.max(1, frame.panels.length))}">${panels}</div>`
    : ''
  const extra = imageDataUri(frame.still_src)
  const still = extra ? '<div class="scene"><img src="'+esc(extra)+'" alt="AI 情境參考"><span>AI 情境參考</span></div>' : ''
  const type = text(frame.script_type || D.script_type)
  const visual = text(frame.visual || frame.stage)
  const tips=(frame.knowledge||[]).map(p=>'<p class="tip"><b>infoAI 知識點 '+pad(p.number)+'　'+timecode(p.at)+'　'+esc(p.topic)+'</b><br>'+esc(p.lesson)+'</p>').join('')
  const sound = [text(frame.audio), text(frame.cut)].filter(Boolean).join('　／　')
  return `<article class="shot"><div class="shot-heading"><div class="shot-title"><span class="shot-id">${esc(frame.id)}</span><h2>${esc(frame.title)}</h2></div><time>${timecode(frame.start)}–${timecode(frame.end)}</time></div><div class="shot-meta"><span>${esc(frame.section)}</span>${type ? `<span>${esc(type)}</span>` : ''}</div><div class="composition">${compositionHtml(frame)}<span>構圖示意</span></div>${tips}${still}${panelSection}${roleHtml(frame, D)}<div class="lens"><b>${esc(frame.scale || '景別未註明')}</b><span>${esc(frame.angle || '機位未註明')}</span><strong>↝ ${esc(frame.move || '運鏡未註明')}</strong></div>${visual ? `<p class="visual"><b>畫面</b>${esc(visual)}</p>` : ''}<blockquote class="vo"><span>旁白</span>${esc(frame.vo || '')}</blockquote>${sound ? `<div class="sound">${esc(sound)}</div>` : ''}</article>`
}

const STYLE = `
*{box-sizing:border-box}
html,body{margin:0;padding:0;width:${VIEWPORT_WIDTH}px;background:#f1eee5;color:#1d3a34;font-family:-apple-system,BlinkMacSystemFont,"PingFang HK","PingFang TC","Noto Sans CJK TC",sans-serif;-webkit-font-smoothing:antialiased}
body{font-size:14px;line-height:1.45}
#canvas{width:${VIEWPORT_WIDTH}px;background:#fbfaf6;overflow:hidden}
.board-head{padding:18px 17px 16px;background:#173f38;color:#fffdf4}
.eyebrow{font-size:10px;letter-spacing:.16em;color:#dfc995;font-weight:700}
h1{margin:5px 0 3px;font-family:"Songti TC","STSong",serif;font-size:26px;line-height:1.26;letter-spacing:.02em;font-weight:700}
.subhead{font-size:12px;color:#d5e1d7;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.range{display:flex;justify-content:space-between;gap:8px;margin-top:13px;padding-top:9px;border-top:1px solid rgba(255,255,255,.24);font-size:11px;letter-spacing:.03em;color:#e9eddc}
.legend{padding:8px 17px;background:#e4eee7;color:#315449;font-size:11.5px;line-height:1.4}
.shot{margin:0 15px;padding:15px 0 17px;border-bottom:1px solid #cfd8cd}
.shot-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:7px}
.shot-title{display:flex;align-items:flex-start;min-width:0;gap:8px}
.shot-id{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;min-width:31px;height:25px;border-radius:4px;background:#173f38;color:#fffdf4;font:700 14px/1 Arial,sans-serif;letter-spacing:.03em}
h2{margin:1px 0 0;font-size:18px;line-height:1.3;font-weight:700;color:#173f38;letter-spacing:.01em}
time{flex:0 0 auto;margin-top:4px;color:#a05d33;font:700 12px/1.2 Arial,sans-serif;font-variant-numeric:tabular-nums;white-space:nowrap}
.shot-meta{display:flex;gap:7px;margin:6px 0 8px;padding-left:39px;color:#6c7e72;font-size:11px;line-height:1.3}
.shot-meta span{padding:2px 7px;border:1px solid #cad7ca;border-radius:10px;white-space:nowrap}
.composition{position:relative;width:100%;aspect-ratio:16/9;background:#eee9dc;border:1px solid #d5d3c6;overflow:hidden}
.composition>img{display:block;width:100%;height:100%;object-fit:contain}
.composition>span{position:absolute;left:7px;bottom:6px;padding:2px 5px;background:rgba(23,63,56,.88);color:#fffdf4;font-size:10px;letter-spacing:.04em}
.composition-missing{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#75847b;font-size:14px;line-height:1.25}.composition-missing small{font-size:11px}
.refs{display:grid;grid-template-columns:repeat(var(--panel-count),minmax(0,1fr));gap:6px;margin-top:8px}
.panel{min-width:0;border:1px solid #d7ded5;background:#f7f7f1;overflow:hidden}
.panel-art{height:84px;background:#272a27;display:flex;align-items:center;justify-content:center;overflow:hidden}.panel-art svg,.panel-art img{display:block;width:100%;height:100%;object-fit:contain}.panel-missing{width:100%;height:100%;display:flex;flex-direction:column;justify-content:center;align-items:center;color:#d9dfd6;font-size:13px;line-height:1.15;text-align:center}.panel-missing small{font-size:10px;color:#b6beb6}
.panel-copy{padding:5px 6px 6px;line-height:1.28}.panel-copy b{display:block;font-size:11.5px;color:#24483e;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.panel-copy span{display:block;margin-top:2px;color:#6c7b72;font-size:10.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.roles{margin-top:9px;padding:8px 8px 7px;border:1px solid #d9ded2;background:#f3f5ec}.roles-heading{display:flex;align-items:baseline;justify-content:space-between;gap:6px;margin-bottom:6px;color:#31574b}.roles-heading span{font-size:11.5px;font-weight:700}.roles-heading small{font-size:9.5px;color:#8a6b53}.role-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}.role-card{display:flex;min-width:0;align-items:center;gap:6px;padding:4px;border:1px solid #d6dfd3;background:#fffef9}.role-photo{flex:0 0 43px;width:43px;height:43px;overflow:hidden;border-radius:50%;background:#dfe8df}.role-photo img{display:block;width:100%;height:100%;object-fit:cover;object-position:center 24%}.portrait-missing{height:100%;display:flex;justify-content:center;align-items:center;color:#547064;font-size:9px;text-align:center;line-height:1.1}.role-copy{min-width:0}.role-copy b{display:block;color:#21463d;font-size:11.5px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.use-tags{display:flex;gap:3px;flex-wrap:wrap;margin-top:3px}.use-tag{display:inline-block;padding:1px 4px;border-radius:3px;background:#dbeadf;color:#315d4e;font-size:9.5px;line-height:1.3;white-space:nowrap}.use-tag.mention{background:#f1e4d0;color:#8a5c33}.use-tag.pov{background:#dce7f0;color:#416078}
.lens{display:flex;align-items:center;gap:8px;margin-top:10px;color:#64766c;font-size:11.5px}.lens b{color:#285043;font-weight:700}.lens strong{margin-left:auto;color:#a15b32;font-weight:700;white-space:nowrap}
.visual{margin:7px 0 0;padding-left:8px;border-left:2px solid #c9956c;color:#4d665c;font-size:12px;line-height:1.45}.visual b{display:inline-block;margin-right:5px;color:#8b5934;font-size:10.5px;letter-spacing:.08em}
.tip{font-size:14px;line-height:1.45;margin:7px 0 2px;padding:8px 10px;background:#e8f0e7;color:#1e473e;overflow-wrap:anywhere}.vo{margin:9px 0 0;padding:8px 10px 8px 11px;border-left:3px solid #a46138;background:#fbf5eb;color:#1f3833;font-size:18px;line-height:1.48;font-weight:500;letter-spacing:.01em;overflow-wrap:anywhere}.vo span{display:block;margin-bottom:3px;color:#a46138;font-size:10.5px;line-height:1;font-weight:700;letter-spacing:.12em}
.sound{margin-top:7px;color:#7b8275;font-size:10.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.board-foot{padding:12px 17px 15px;background:#f0eee5;color:#6b776d;font-size:10.5px;line-height:1.45}.board-foot b{color:#91613c;font-weight:600}
.cast-head{padding:18px 17px 16px;background:#173f38;color:#fffdf4}.cast-head h1{margin-top:6px}.cast-intro{margin:4px 0 0;color:#d5e1d7;font-size:12px;line-height:1.4}
.cast-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;padding:14px 12px}.cast-grid.three{grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;padding:12px 10px}
.cast-grid:not(.three) .cast-card:only-child{grid-column:1/-1;max-width:220px;justify-self:center;width:100%}
.cast-card{min-width:0;border:1px solid #d5ddd3;background:#fffef9;overflow:hidden}.cast-portrait{height:238px;background:#e8ebe1;display:flex;align-items:center;justify-content:center;overflow:hidden}.cast-grid.three .cast-portrait{height:208px}.cast-portrait img{display:block;width:100%;height:100%;object-fit:contain}.cast-empty{height:100%;display:flex;align-items:center;justify-content:center;color:#6f7d73;font-size:11px;text-align:center}.cast-copy{padding:8px 8px 9px}.cast-grid.three .cast-copy{padding:7px 6px 8px}.cast-copy h2{font-size:15px;line-height:1.25}.cast-grid.three .cast-copy h2{font-size:13px}.cast-copy p{margin:4px 0 0;color:#536a5e;font-size:11px;line-height:1.4;overflow-wrap:anywhere}.cast-grid.three .cast-copy p{font-size:10px}.cast-role{margin-top:6px!important;color:#9b633c!important;font-weight:600}.cast-notice{margin:0;padding:11px 17px 15px;color:#778276;font-size:10.5px;line-height:1.45;border-top:1px solid #d6ded3}.compact .composition{aspect-ratio:2/1}.compact .panel-art{height:68px}.compact .cast-portrait{height:190px}.compact .cast-grid.three .cast-portrait{height:170px}.compact .vo{font-size:16px;line-height:1.4}
 .compact .composition{aspect-ratio:2.5/1}.compact .panel-art{height:60px}.compact .shot{padding:11px 0 12px}.compact .refs{margin-top:6px}.compact .roles{margin-top:6px;padding:6px}.compact .lens{margin-top:7px}.compact .visual{margin-top:5px;font-size:11px}.compact .vo{margin-top:6px;padding:6px 8px 6px 9px;font-size:16px;line-height:1.38}
.scene{margin-top:6px;position:relative}.scene img{width:100%;height:auto;display:block}.scene span{position:absolute;bottom:6px;left:7px;padding:3px 6px;background:#163e38dc;color:#fff;font-size:10.5px}
.role-card .role-photo img{width:100%;height:auto;transform:scale(1.85);transform-origin:50% 6%}
.compact .composition{aspect-ratio:16/9}.compact .visual{font-size:13px}.compact .vo{font-size:17.4px;line-height:1.44}
.shot-meta{flex-wrap:wrap}.shot-meta span{white-space:normal;overflow-wrap:anywhere}
.cast-grid,.cast-grid.three{display:flex;flex-direction:column;gap:12px;margin:0;padding:15px}
.cast-grid .cast-card{width:100%;max-width:none!important;display:grid;grid-template-columns:43% 1fr;align-items:center}
.cast-grid .cast-portrait,.cast-grid.three .cast-portrait{height:auto;align-self:stretch}
.cast-grid .cast-portrait img{max-width:100%;height:100%;min-height:158px;object-fit:contain}
.cast-grid .cast-copy,.cast-grid.three .cast-copy{padding:10px 11px}
.cast-grid .cast-copy h2,.cast-grid.three .cast-copy h2{font-size:18px}
.cast-grid .cast-copy p,.cast-grid.three .cast-copy p{font-size:13px;line-height:1.55}
.cast-grid .cast-copy .cast-role{font-size:12px!important}
.role-grid .role-copy b{font-size:13px}
.panel-copy b,.panel-copy span,.sound{white-space:normal;overflow-wrap:anywhere;text-overflow:clip}
.panel-art svg{max-width:100%;max-height:100%}.panel-art{background:#090909}

`

function boardHtml(D, frames, index, total, compact = false) {
  const first = frames[0]
  const last = frames[frames.length - 1]
  const subhead = [D.brand, D.series].filter(Boolean).join(' / ')
  const shots = frames.map((frame) => shotHtml(frame, D)).join('')
  return `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=${VIEWPORT_WIDTH}, initial-scale=1"><style>${STYLE}</style></head><body><div id="canvas" class="${compact ? 'compact' : ''}"><header class="board-head"><div class="eyebrow">VISUAL STORYBOARD</div><h1>${esc(D.title)}</h1>${subhead ? `<div class="subhead">${esc(subhead)}</div>` : ''}<div class="range"><span>鏡 ${esc(first.id)}${first.id===last.id?'':'–'+esc(last.id)}　${timecode(first.start)}–${timecode(last.end)}</span><span>${index + 1} / ${total}</span></div></header><div class="legend">${D.characters.length?'構圖示意　／　實物參考　／　角色與用途':'構圖示意　／　原始參考　／　旁白'}</div><main>${shots}</main><footer class="board-foot">鏡位以構圖為準，商品以實物為準。　${index + 1 < total ? '下張繼續。' : '全篇完。'}</footer></div></body></html>`
}

function castHtml(D, compact = false) {
  const chars = D.characters
  const hasThree = chars.length >= 3
  const cards = chars.length ? chars.map((character) => {
    const info = characterImage(character, D.castImages)
    const picture = info.src
      ? `<img src="${esc(info.src)}" alt="${esc(character.name)}" />`
      : '<div class="cast-empty">未提供<br>角色原圖</div>'
    const uses = roleUsesForCharacter(character, D)
    const narrativeFrames = D.frames.filter((frame) => roleEntries(frame, D).some((entry) => entry.character && entry.character.id === character.id && entry.uses.includes('旁白')))
    const narratesWholeFilm = narrativeFrames.length === D.frames.length && narrativeFrames.length > 0
    const shots = narratesWholeFilm ? '' : (character.shots.length ? character.shots.join('、') : D.frames.filter((frame) => roleEntries(frame, D).some((entry) => entry.character && entry.character.id === character.id)).map((frame) => frame.id).join('、'))
    const roleText = uses.map(label=>label==='旁白'&&narratesWholeFilm?'全片旁白':label).join('、')
    const shotText = narratesWholeFilm ? '' : (shots ? `　鏡 ${esc(shots)}` : '')
    return `<article class="cast-card"><div class="cast-portrait">${picture}</div><div class="cast-copy"><h2>${esc(character.id)}　${esc(character.name)}</h2><p>${esc(character.description || '依本片鏡頭用途。')}</p><p class="cast-role">${esc(roleText)}${shotText}</p></div></article>`
  }).join('') : '<article class="cast-card"><div class="cast-empty" style="height:150px">本片沒有角色參考圖</div><div class="cast-copy"><h2>空鏡／物件為主</h2><p>各鏡已按原稿保留，不會誤標為出鏡人物。</p></div></article>'
  const subhead = [D.brand, D.series].filter(Boolean).join(' / ')
  return `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=${VIEWPORT_WIDTH}, initial-scale=1"><style>${STYLE}</style></head><body><div id="canvas" class="${compact ? 'compact' : ''}"><header class="cast-head"><div class="eyebrow">CHARACTER CAST</div><h1>角色設定</h1>${subhead ? `<div class="subhead">${esc(subhead)}</div>` : ''}<p class="cast-intro">${esc(D.title)} · 原圖完整呈現，服飾與劇情作用按分鏡標註</p></header><main class="cast-grid ${hasThree ? 'three' : ''}">${cards}</main><p class="cast-notice">AI 虛構人物僅供拍攝參考。旁白與提及不表示該鏡要露臉。</p></div></body></html>`
}



function findPlaywright() {
  const candidates = [
    process.env.PLAYWRIGHT_MODULE,
    process.env.R ? path.join(process.env.R, 'node', 'node_modules', 'playwright') : '',
    path.join(__dirname, 'node_modules', 'playwright'),
    path.join(process.cwd(), 'node_modules', 'playwright'),
    path.join(os.homedir(), '.cache', 'codex-runtimes', 'codex-primary-runtime', 'dependencies', 'node', 'node_modules', 'playwright'),
  ].filter(Boolean)
  const errors = []
  for (const candidate of candidates) {
    try {
      return require(candidate)
    } catch (error) {
      errors.push(`${candidate}: ${error.message}`)
    }
  }
  try {
    return require('playwright')
  } catch (error) {
    errors.push(`playwright: ${error.message}`)
  }
  fail(`找不到 Playwright。已嘗試本地執行時與通常 node_modules。\n${errors.join('\n')}`)
}

function chromePath() {
  const candidates = [
    process.env.CHROME_PATH,
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
    '/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ].filter(Boolean)
  return candidates.find((candidate) => fs.existsSync(candidate)) || ''
}

async function launchBrowser(chromium) {
  const common = {
    headless: true,
    args: ['--disable-background-networking', '--disable-extensions', '--no-first-run', '--no-default-browser-check'],
  }
  const executablePath = chromePath()
  try {
    return await chromium.launch(executablePath ? { ...common, executablePath } : common)
  } catch (firstError) {
    if (!executablePath) throw firstError
    // A normal local Playwright install may have a compatible bundled
    // browser even when the Chrome-for-Testing application is unavailable.
    try {
      return await chromium.launch(common)
    } catch (secondError) {
      fail(`浏览器启动失败：${firstError.message}\n备用启动也失败：${secondError.message}`)
    }
  }
}

async function waitForAssets(page) {
  await page.evaluate(async () => {
    if (document.fonts && document.fonts.ready) await document.fonts.ready
    const images = [...document.images]
    await Promise.all(images.map((image) => image.decode ? image.decode() : Promise.resolve()))
    // SVG <image> elements do not consistently expose a useful `complete`
    // flag in Chromium. Decode their hrefs directly so a large data URI is
    // ready before capture without a fixed multi-second fallback per page.
    const svgSources = [...document.querySelectorAll('svg image')]
      .map((image) => image.getAttribute('href') || image.getAttribute('xlink:href'))
      .filter(Boolean)
    await Promise.all(svgSources.map((source) => {
      const image = new Image()
      image.src = source
      return image.decode ? image.decode() : Promise.resolve()
    }))
  })
}

async function measure(page) {
  const css = await page.locator('#canvas').evaluate((element) => ({
    width: Math.ceil(element.getBoundingClientRect().width),
    height: Math.ceil(element.getBoundingClientRect().height),
  }))
  return {
    cssWidth: css.width,
    cssHeight: css.height,
    width: css.width * DEVICE_SCALE_FACTOR,
    height: css.height * DEVICE_SCALE_FACTOR,
  }
}

async function setPage(page, html) {
  await page.setContent(html, { waitUntil: 'load' })
  await waitForAssets(page)
  return measure(page)
}

async function renderBoardPages(page, D, outputDirectory, prefix) {
  const accepted = []
  const compact = DEVICE_SCALE_FACTOR > 1
  const sections=[]
  for (const f of D.frames) {
    if (sections.at(-1)?.[0]?.section !== f.section) sections.push([])
    sections.at(-1).push(f)
  }
  for (const items of sections) {
    let costs=[],padding=0
    for (let i=0;i<items.length;i+=3) {
      const set=items.slice(i,i+3)
      const full=await setPage(page,boardHtml(D,set,0,99,compact))
      const heights=await page.locator('article.shot').evaluateAll(es=>es.map(e=>e.getBoundingClientRect().height))
      padding=Math.max(padding,full.cssHeight-heights.reduce((a,b)=>a+b,0))
      costs.push(...heights)
    }
    let pos=0
    while(pos<items.length) {
      let end=pos,used=padding+2
      while(end<items.length && end-pos<MAX_SHOTS && (used+costs[end])*DEVICE_SCALE_FACTOR<=MAX_HEIGHT) {
        used+=costs[end++]
      }
      if(end===pos)fail('單鏡內容過長，請縮短重複說明後重新匯出。')
      if(items.length-end===1 && end-pos>=3 && (costs[end]+costs[end-1]+padding+2)*DEVICE_SCALE_FACTOR<=MAX_HEIGHT)end--
      accepted.push({group:items.slice(pos,end),compact})
      pos=end
    }
  }
  const files = []
  for (let i = 0; i < accepted.length; i += 1) {
    let entry = accepted[i]
    let metrics = await setPage(page, boardHtml(D, entry.group, i, accepted.length, entry.compact))
    if (metrics.height > MAX_HEIGHT && !entry.compact) {
      entry = { ...entry, compact: true }
      metrics = await setPage(page, boardHtml(D, entry.group, i, accepted.length, true))
    }
    if (metrics.height > MAX_HEIGHT) fail(`鏡 ${entry.group[0].id}–${entry.group.at(-1).id} 仍超過 ${MAX_HEIGHT}px，無法保證手機長圖長度。`)
    const filename = `${prefix}-${pad(i + 1)}.png`
    const destination = path.join(outputDirectory, filename)
    await page.locator('#canvas').screenshot({ path: destination, type: 'png', scale: 'device', animations: 'disabled' })
    const finalMetrics = await measure(page)
    files.push({ filename, width: finalMetrics.width, height: finalMetrics.height, shots: entry.group.map((frame) => frame.id) })
  }
  return files
}

async function renderCast(page, D, outputDirectory, prefix) {
  let compact = false
  let metrics = await setPage(page, castHtml(D, false))
  if (metrics.height > MAX_HEIGHT) {
    compact = true
    metrics = await setPage(page, castHtml(D, true))
  }
  if (metrics.height > MAX_HEIGHT) fail(`角色設定超過 ${MAX_HEIGHT}px，無法保證手機長圖長度。`)
  const filename = `${prefix}-cast.png`
  await page.locator('#canvas').screenshot({ path: path.join(outputDirectory, filename), type: 'png', scale: 'device', animations: 'disabled' })
  const finalMetrics = await measure(page)
  return { filename, width: finalMetrics.width, height: finalMetrics.height, characters: D.characters.length, compact }
}


function overviewHtml(D,frames,i,pages) {
  const accent= D.characters.length>2 ? '#173f5b':'#173e34'
  const cast=D.characters.length>=1 && D.characters.length<=3?`<aside>${D.characters.map(person=>{
    const image=characterImage(person,D.castImages)
    return `<div class="person"><figure>${image.src?`<img alt="${esc(person.name)}" src="${esc(image.src)}">`:''}</figure><div><small>${esc(person.id)}</small><b>${esc(person.name)}</b></div></div>`
  }).join('')}</aside>`:''
  const css=`*{box-sizing:border-box}body{margin:0;width:${VIEWPORT_WIDTH}px;font:14px/1.3 'PingFang HK','Noto Sans TC',sans-serif;background:#fffdf7;color:${accent}}#canvas{width:${VIEWPORT_WIDTH}px;background:#faf8f0}header{background:${accent};color:#fffef5;padding:13px 13px 11px}header div,aside,article div,footer{display:flex;justify-content:space-between;align-items:center;gap:4px}header b{font-weight:500;letter-spacing:.05em;color:#f3dfb9;font-size:12px}header h1{margin:6px 0 0;font-size:25px;line-height:1.3;font-family:'Songti TC',serif}header small{margin-top:7px;font-size:12px}aside{background:#eeeee5;padding:11px 13px;gap:5px}.person{display:flex;align-items:center;gap:7px;min-width:0;flex:1}.person figure{height:51px;width:44px;margin:0;overflow:hidden;flex:0 0 auto}.person img{width:100%;height:auto;transform:scale(1.65);transform-origin:50% 5%}.person b,.person small{display:block;overflow-wrap:anywhere}.person b{font-size:14px;font-weight:600}.person small{font:11px Arial;color:#805331;margin-bottom:5px}main{display:grid;grid-template-columns:1fr 1fr;gap:10px 9px;padding:12px 12px 14px}article{min-width:0}article div{background:${accent};color:white;padding:4px 7px;font-size:10.6px;font-weight:500;font-variant-numeric:tabular-nums}article b{font:700 12.5px Arial}article img{width:100%;aspect-ratio:16/9;display:block;object-fit:contain;background:#eae6da}h2{margin:4px 0 0;font-size:14px;line-height:1.38;font-weight:630;overflow-wrap:anywhere}footer{padding:9px 12px;border-top:1px solid #c4d1c8;font-size:10.8px}i{color:#835832;font-size:10px;font-style:normal;font-weight:580;float:right;margin-top:2px}`
  const pics=frames.map(f=>{
   const photo=imageDataUri(f.still_src)
   const src=photo||imageDataUri(f.composition)
   if(!src)fail('鏡 '+f.id+' 缺少可顯示構圖')
   return `<article><div><b>${esc(f.id)}</b><span>${f.knowledge?.length?'知識 '+f.knowledge.map(pt=>pad(pt.number)).join('、'):esc(f.section)}</span><time>${timecode(f.start)}</time></div><img alt="${esc(f.title)}" src="${esc(src)}"><h2>${photo?'<i>情境</i>':''}${esc(f.title)}</h2></article>`
  }).join('')
  const timing=`${timecode(frames[0].start)} – ${timecode(frames.at(-1).end)}`
  return `<!doctype html><html lang="zh-HK"><meta charset="utf-8"><style>${css}</style><body><div id="canvas"><header><div><b>${esc(D.series||D.brand)}</b><b>STORYBOARD${pages>1?'　'+(i+1)+' / '+pages:''}</b></div><div><h1>${esc(D.title)}</h1><small>${D.frames.length} 鏡　${timecode(D.frames.at(-1).end)}</small></div></header>${cast}<main>${pics}</main><footer><span>${timing}</span><span>構圖與 AI 情境示意，商品以實物為準</span></footer></div></body></html>`
}
async function renderOverview(page,D,out,prefix){
 if(!D.frames.every(f=>imageDataUri(f.composition)))return []
 const groups=[]
 for(let i=0;i<D.frames.length;i+=22)groups.push(D.frames.slice(i,i+22))
 for(let i=0;i<groups.length;i++){
   const set=groups[i]
   const m=await setPage(page,overviewHtml(D,set,i,groups.length))
   if(m.height>MAX_HEIGHT){
    if(set.length<2) fail('總覽內容過長，請縮短非必要文字')
    const n=Math.ceil(set.length/2)
    groups.splice(i,1,set.slice(0,n),set.slice(n));i--
   }
 }
 const records=[]
 for(let i=0;i<groups.length;i++){
   const set=groups[i]
   const m=await setPage(page,overviewHtml(D,set,i,groups.length))
   if(m.height>MAX_HEIGHT) fail('總覽超過長度上限')
   const filename=prefix+'-overview'+(groups.length>1?'-'+pad(i+1):'')+'.png'
   await page.locator('#canvas').screenshot({type:'png',scale:'device',animations:'disabled',path:path.join(out,filename)})
   records.push({filename,width:m.width,height:m.height,shots:set.map(f=>f.id)})
 }
 return records
}


async function main() {
  const args = parseArgs(process.argv.slice(2))
  if (args.help) return printHelp()
  const inputPath = path.resolve(args.input)
  const outputDirectory = ensureOutputDirectory(args.out)
  const D = normalizePayload(readPayload(inputPath))
  const playwright = findPlaywright()
  const browser = await launchBrowser(playwright.chromium)
  const page = await browser.newPage({ viewport: { width: VIEWPORT_WIDTH, height: 900 }, deviceScaleFactor: DEVICE_SCALE_FACTOR })
  page.setDefaultTimeout(30000)
  const networkRequests = []
  await page.route('**/*', async (route) => {
    const url = route.request().url()
    if (/^https?:/i.test(url)) {
      networkRequests.push(url)
      await route.abort()
      return
    }
    await route.continue()
  })
  try {
    const overview = await renderOverview(page, D, outputDirectory, args.prefix)
    const storyboard = await renderBoardPages(page, D, outputDirectory, args.prefix)
    const cast = D.characters.length ? await renderCast(page, D, outputDirectory, args.prefix) : null
    if (networkRequests.length) fail(`检测到意外网络请求：${networkRequests.join(', ')}`)
    process.stdout.write(JSON.stringify({
      input: inputPath,
      out: outputDirectory,
      prefix: args.prefix,
      frames: D.frames.length,
      storyboard,
      overview,
      cast,
      networkRequests: [],
    }, null, 2) + '\n')
  } finally {
    await page.close().catch(() => {})
    await browser.close().catch(() => {})
  }
}

main().catch((error) => {
  process.stderr.write(`mobile.cjs：${error.message}\n`)
  process.exitCode = Number.isInteger(error.exitCode) ? error.exitCode : 1
})
