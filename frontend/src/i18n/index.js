import { ref, computed } from 'vue'
import zhMessages from './messages.zh'
import enMessages from './messages.en'
import {
  ZH_DATA_MAP,
  EN_DATA_MAP,
  DATA_EN_MAP,
  FACET_CODE_EN,
  ALGO_NAME_EN,
  ALGO_DESC_EN,
} from './dataMap'

export { EN_DATA_MAP, DATA_EN_MAP }

const STORAGE_KEY = 'museflow_lang'

function getInitialLocale() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'en' || saved === 'zh') return saved
  } catch {
    // ignore storage errors
  }
  return 'zh'
}

export const locale = ref(getInitialLocale())

export function setLocale(lang) {
  const next = lang === 'en' ? 'en' : 'zh'
  locale.value = next
  try {
    localStorage.setItem(STORAGE_KEY, next)
    if (typeof document !== 'undefined') {
      document.documentElement.setAttribute('lang', next === 'en' ? 'en' : 'zh-CN')
    }
  } catch {
    // ignore storage errors
  }
}

export function toggleLocale() {
  setLocale(locale.value === 'zh' ? 'en' : 'zh')
}

const MESSAGES = {
  zh: zhMessages,
  en: enMessages,
}

export function t(key, params = {}) {
  const dict = MESSAGES[locale.value] || MESSAGES.zh
  let str = dict[key] ?? MESSAGES.zh[key] ?? key
  if (params && typeof str === 'string') {
    for (const [k, v] of Object.entries(params)) {
      str = str.replaceAll(`{${k}}`, String(v ?? ''))
    }
    if (locale.value === 'en') {
      str = str.replace(
        /\b1 (files|tracks|items|works|units|tags|views|episodes|videos|artworks|collections|actions|operations)\b/gi,
        (_, word) => `1 ${word.slice(0, -1)}`
      )
    }
  }
  return str
}

export function tData(str) {
  if (!str) return str
  const cleaned =
    typeof str === 'string'
      ? str.replace(/^[\p{Emoji_Presentation}\p{Extended_Pictographic}\uFE0F]+\s*/u, '').replaceAll('\u2794', '->')
      : str
  if (locale.value === 'zh') {
    if (ZH_DATA_MAP[cleaned]) return ZH_DATA_MAP[cleaned]
    return cleaned
  }
  if (EN_DATA_MAP[cleaned]) return EN_DATA_MAP[cleaned]
  if (typeof cleaned === 'string') {
    str = cleaned
    if (/^修改文件夹时间为官方发布日期[：:]\s*/.test(str)) {
      return str.replace(/^修改文件夹时间为官方发布日期[：:]\s*/, 'Sync folder timestamp to release date: ')
    }
    if (/^标准化重命名[：:]\s*/.test(str)) {
      return str.replace(/^标准化重命名[：:]\s*/, 'Standardized rename: ')
    }
    if (/^创建分流归档子目录[：:]\s*/.test(str)) {
      return str.replace(/^创建分流归档子目录[：:]\s*(.*)$/, (_, folder) => {
        const trimmed = folder.trim()
        return `Create workflow triage folder: ${EN_DATA_MAP[trimmed] || trimmed}`
      })
    }
    if (/^创建目标拓扑目录[：:]\s*/.test(str)) {
      return str.replace(/^创建目标拓扑目录[：:]\s*/, 'Create target topology folder: ')
    }
    if (/^归档散落文件[：:]\s*/.test(str)) {
      return str.replace(/^归档散落文件[：:]\s*/, 'Archive loose file: ')
    }
    if (/^按工作流规则移入子目录[：:]\s*/.test(str)) {
      return str.replace(/^按工作流规则移入子目录[：:]\s*/, 'Move item to workflow staging folder: ')
    }
    const planSummaryMatch = str.match(
      /^在作用域「(.+?)」内对\s*(\d+)\s*个作品执行物理整理(?:[（(]预演模式[：:]\s*(.+?)[）)])?$/
    )
    if (planSummaryMatch) {
      const [, scope, count, mode] = planSummaryMatch
      const enScope = EN_DATA_MAP[scope] || scope
      return mode
        ? `Dry-run physical organization across ${count} works in scope "${enScope}" (dry_run: ${mode})`
        : `Physical organization across ${count} works in scope "${enScope}"`
    }
    const normSummaryMatch = str.match(
      /^在作用域「(.+?)」内对\s*(\d+)\s*个作品执行物理整理：共计规划\s*(\d+)\s*项目录规范重命名，以及\s*(\d+)\s*项发布时间对齐。$/
    )
    if (normSummaryMatch) {
      const [, scope, works, renames, mtimes] = normSummaryMatch
      const enScope = EN_DATA_MAP[scope] || scope
      return `Physical organization across ${works} works in "${enScope}": ${renames} folder renames and ${mtimes} release date alignments planned.`
    }
    const isoSummaryMatch = str.match(
      /^在作用域「(.+?)」内执行条件分流：发现\s*(\d+)\s*项操作，拟将匹配项归入「(.+?)」子目录。$/
    )
    if (isoSummaryMatch) {
      const [, scope, count, sub] = isoSummaryMatch
      const enScope = EN_DATA_MAP[scope] || scope
      return `Workflow triage in "${enScope}": ${count} actions planned into "${sub}".`
    }
    if (str.includes('文本命中「')) {
      return str.replace(/文本命中「([^」]+)」/g, (_, kw) => `Matched text "${EN_DATA_MAP[kw] || kw}"`)
    }
    if (str.includes(' / ')) {
      return str
        .split(' / ')
        .map(part => EN_DATA_MAP[part.trim()] || part.trim())
        .join(' / ')
    }
  }
  return str
}

export function tFacet(code, fallbackName = '') {
  if (locale.value === 'en') {
    if (code && FACET_CODE_EN[code]) return FACET_CODE_EN[code]
    if (fallbackName && EN_DATA_MAP[fallbackName]) return EN_DATA_MAP[fallbackName]
  }
  return fallbackName || code
}

export function tAlgo(name, fallbackDisplay = '') {
  if (locale.value === 'en' && name && ALGO_NAME_EN[name]) {
    return ALGO_NAME_EN[name]
  }
  return tData(fallbackDisplay || name)
}

export function tAlgoDesc(name, fallbackDesc = '') {
  if (locale.value === 'en' && name && ALGO_DESC_EN[name]) {
    return ALGO_DESC_EN[name]
  }
  return fallbackDesc
}

export function tPath(pathStr) {
  if (!pathStr || locale.value !== 'en') return pathStr
  let out = pathStr.replace(/^\/媒体库\//, '/Library/')
  for (const [zhTerm, enTerm] of Object.entries(EN_DATA_MAP)) {
    if (/^[\x00-\x7F]+$/.test(zhTerm)) continue
    if (out.includes(zhTerm)) {
      out = out.replaceAll(zhTerm, enTerm)
    }
  }
  return out
}

export function useI18n() {
  const isEn = computed(() => locale.value === 'en')
  return {
    locale,
    isEn,
    setLocale,
    toggleLocale,
    t,
    tData,
    tFacet,
    tAlgo,
    tAlgoDesc,
    tPath,
  }
}
