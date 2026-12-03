// A11yJSON-CN Schema 校验器 v0.6（底座加固·阶段三）
// 用法: node schema/validate.mjs [--as-of 2026-11-30] [exampleFile ...]（缺省校验全部示例）
// 三层校验：① JSON Schema（结构/枚举/格式）② 规范附加规则（P6 等）③ Issue 流转表（spec/01 §2）
// v0.6 变更（SOW 2026-11-29 阶段三）：
//  - --as-of <ISO日期>：72h 时效告警等时间相关规则以该时刻为基准（缺省为当前时间），校验结果可复现（CI 确定性）
//  - 引用完整性：盲道段 connectsTo 必须指向同点位内存在的段 id；内嵌 Issue 的 atInterfaceId 必须指向宿主 interfaces[].id
// v0.5 变更（SOW 2026-11-29 阶段一）：
//  - 内容路由：按数据自身 type/形状路由，不再依赖文件名；无法识别 = 报错且退出码非零（禁止静默 SKIP）
//  - 根对象 specVersion 必填（数据自报家门，v0→v1 破坏性变更的迁移依据）
//  - Issue 模型：currentStatus 必须等于 history 末事件 to；流转合法性按流转表逐跳校验
import Ajv from 'ajv';
import addFormats from 'ajv-formats';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = path.dirname(fileURLToPath(import.meta.url));
const load = (f) => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));

const ajv = new Ajv({ allErrors: true, strict: false, discriminator: true });
addFormats(ajv);
const common = load('common.schema.json');
ajv.addSchema(common, common.$id);

const validators = {
  'digital-place': ajv.compile(load('digital-place.schema.json')),
  'physical-place': ajv.compile(load('physical-place.schema.json')),
  'incident': ajv.compile(load('incident.schema.json')),
};

/** 内容路由：按数据自身形状判定类型（不依赖文件名） */
function routeOf(data) {
  if (Array.isArray(data)) return 'array';
  if (!data || typeof data !== 'object') return null;
  if (data.type === 'place') return 'physical-place';
  if (data.type === 'digitalPlace') return 'digital-place';
  if (data.history && data.currentStatus) return 'incident'; // Issue 独立文件
  return null;
}

/** Issue 合法流转表（spec/01 §2 成文；SOW 3.1 拍板） */
// 英文代码（locale.zh-CN.json 映射中文标签）；新建首跳仅允许 pending
const TRANSITIONS = {
  __new__: ['pending'],
  'pending': ['confirmed', 'rejected'],
  'confirmed': ['pendingVerification'],
  'pendingVerification': ['closed', 'confirmed'], // 复核不通过打回
  'closed': ['confirmed'],                        // 复发
  'rejected': [],
};

/** Issue 校验：流转合法 + currentStatus 一致 + P6（每条「已关闭」必挂证据） */
function checkIssue(issue, loc, errors) {
  const h = issue.history || [];
  if (!Array.isArray(h) || h.length === 0) return;
  let prevTo = '__new__';
  h.forEach((ev, i) => {
    const eloc = `${loc}.history[${i}]`;
    if (ev.from !== undefined && ev.from !== (prevTo === '__new__' ? undefined : prevTo)) {
      errors.push(`${eloc}: from=${ev.from} 与上一跳 to=${prevTo} 不一致`);
    }
    const legal = TRANSITIONS[prevTo] || [];
    if (!legal.includes(ev.to)) {
      errors.push(`${eloc}: 非法流转 ${prevTo === '__new__' ? '（新建）' : prevTo} → ${ev.to}（合法去向：${legal.join('/') || '无（终态）'}）`);
    }
    if (ev.to === 'closed' && (!ev.evidence || ev.evidence.length === 0)) {
      errors.push(`${eloc}: P6 违规——状态 closed（已关闭）必须挂证据`);
    }
    prevTo = ev.to;
  });
  if (issue.currentStatus && h.length && issue.currentStatus !== h[h.length - 1].to) {
    errors.push(`${loc}: currentStatus=${issue.currentStatus} 与 history 末事件 to=${h[h.length - 1].to} 不一致`);
  }
}

/** 递归收集所有 Issue 形状对象（含内嵌于 interfaces[].incidents 的）。hostId 只在真正嵌套于宿主对象内部时传入 */
function walkIssues(o, loc, errors, hostId) {
  if (!o || typeof o !== 'object') return;
  if (Array.isArray(o)) { o.forEach((v, i) => walkIssues(v, `${loc}[${i}]`, errors, hostId)); return; }
  if (o.currentStatus && Array.isArray(o.history)) {
    checkIssue(o, loc, errors);
    // 嵌套场景 objectId 一致性：仅当本 Issue 嵌在某宿主记录内部时才校验
    if (hostId && o.objectId && o.objectId !== hostId) {
      errors.push(`${loc}: 内嵌 Issue 的 objectId=${o.objectId} 与宿主 ${hostId} 不一致（嵌套场景应省略）`);
    }
  }
  // 向下递归时：若本对象是宿主记录（place/digitalPlace），其内部 Issue 的宿主 id 即本对象 id
  const nextHost = (o.type === 'place' || o.type === 'digitalPlace') ? o.id : hostId;
  Object.entries(o).forEach(([k, v]) => walkIssues(v, `${loc}.${k}`, errors, nextHost));
}

/** 规范附加规则（与 spec 条款一一对应）。asOf 为时间规则基准时刻（--as-of 传入，缺省当前时间） */
function extraRules(kind, data, errors, asOf) {
  if (kind === 'physical-place') {
    const segs = data.tactileGuideSegments || [];
    const segIds = new Set(segs.map(s => s.id));
    for (const seg of segs) {
      // spec/02 §3：受阻必须挂照片
      if (seg.surface === 'obstructed' && !seg.obstructionPhoto) {
        errors.push(`$.tactileGuideSegments[${seg.id}]: obstructed（被占）段必须挂 obstructionPhoto`);
      }
      // spec/02 §4：动态障碍 72h 有效期提示（超期仅告警，不进导航决策）
      if (seg.surface === 'obstructed' && seg.capturedAt) {
        const ageH = (asOf - new Date(seg.capturedAt).getTime()) / 3600000;
        if (ageH > 72) errors.push(`WARN $.tactileGuideSegments[${seg.id}]: 被占记录已超 72h（${Math.round(ageH)}h），应降级为历史记录`);
      }
      // GB 50763：行进盲道宽度提示
      if (seg.widthMM && seg.widthMM < 250) {
        errors.push(`WARN $.tactileGuideSegments[${seg.id}]: widthMM=${seg.widthMM} < 250（GB 50763 行进盲道要求）`);
      }
      // 引用完整性：connectsTo 必须指向同点位内存在的段 id
      for (const ref of seg.connectsTo || []) {
        if (!segIds.has(ref)) {
          errors.push(`$.tactileGuideSegments[${seg.id}]: connectsTo 引用了不存在的段 id=${ref}（本点位段集：${[...segIds].join(', ') || '空'}）`);
        }
      }
    }
  }
  if (kind === 'digital-place') {
    for (const a of data.assessments || []) {
      // spec/01 §7：版本坐标三要素，缺任一置信度封顶 medium
      const t = a.testedWith;
      const missing = !t || !t.appVersion || !t.osVersion || !t.screenReader;
      if (missing && a.provenance?.confidence === 'high') {
        errors.push(`$.assessments[${a.criterionId}]: 版本坐标不完整（appVersion/osVersion/screenReader），置信度封顶 medium`);
      }
      // 假绿判据（spec/06 §2 纪律 2 延伸）：note 声称有违规实例，value 却是 possible——自相矛盾，拒收
      // 背景：axe 同名规则可两侧返回（violations + 空 nodes 的 passes），Producer 去重若"最后一条覆盖"会造出假绿
      const note = a.note || '';
      if (a.value === 'possible' && /违规|实例/.test(note)) {
        errors.push(`$.assessments[${a.criterionId}]: 判据值 possible 与违规 note 矛盾（假绿判据）——note=${note.slice(0, 40)}`);
      }
    }
    // 去分数化（spec/06 纪律 4，2026-12-03 老板拍板）：score 不得再作为对外口径产生
    // 历史档案可保留 score（读不拒），新档案若带非空 score 且缺 violationNodes 则提示口径过时
    const sm = data.scanMeta || {};
    if (sm.score != null && sm.violationNodes == null) {
      errors.push(`WARN $.scanMeta: 存在 score 但缺 violationNodes——口径过时（2026-12-03 起违规口径=元素数非分数），建议重扫`);
    }
    // incident.nodes 明细封顶校验（Q-54：单站档案自包含，防超长页爆炸）
    let nodeTotal = 0;
    for (const itf of data.interfaces || []) {
      for (const inc of itf.incidents || []) {
        for (const n of inc.nodes || []) nodeTotal++;
      }
    }
    if (nodeTotal > 20) {
      errors.push(`WARN $.interfaces: incident.nodes 明细总数 ${nodeTotal} 超过封顶 20（超长页应截断）`);
    }
    // 引用完整性：内嵌 Issue 的 atInterfaceId 必须指向宿主 interfaces[].id
    const ifIds = new Set((data.interfaces || []).map(i => i.id));
    for (const itf of data.interfaces || []) {
      for (const inc of itf.incidents || []) {
        if (inc.atInterfaceId && !ifIds.has(inc.atInterfaceId)) {
          errors.push(`$.interfaces[${itf.id}].incidents[${inc.id || '?'}]: atInterfaceId=${inc.atInterfaceId} 不在本产品 interfaces 中（${[...ifIds].join(', ') || '空'}）`);
        }
      }
    }
  }
}

/** 单条数据校验（返回错误/告警混合数组，WARN 前缀为告警） */
function validateOne(data, label, asOf) {
  const errs = [];
  const kind = routeOf(data);
  if (!kind) {
    errs.push(`${label}: 无法识别的数据形状（缺 type=place/digitalPlace 或 Issue 特征字段）——内容路由失败`);
    return errs;
  }
  if (kind === 'array') {
    data.forEach((item, i) => {
      const sub = validateOne(item, `${label}[${i}]`, asOf);
      errs.push(...sub);
    });
    return errs;
  }
  // specVersion 必填（实例自描述，SOW 3.2）
  if (!data.specVersion) {
    errs.push(`${label}: 缺 specVersion——数据必须自报遵循的规范版本`);
  }
  if (!validators[kind](data)) {
    for (const e of validators[kind].errors) {
      errs.push(`${label}: ${e.instancePath || '$'} ${e.message} ${JSON.stringify(e.params)}`);
    }
  }
  extraRules(kind, data, errs, asOf);
  walkIssues(data, label, errs, null);
  return errs;
}

const rawArgs = process.argv.slice(2);
// --as-of <ISO日期>：时间规则基准（72h 时效等），缺省当前时间；传入使校验可复现
let asOf = Date.now();
const args = [];
for (let i = 0; i < rawArgs.length; i++) {
  if (rawArgs[i] === '--as-of') {
    const v = rawArgs[++i];
    const t = Date.parse(v);
    if (Number.isNaN(t)) {
      console.error(`--as-of 参数无法解析为日期: ${v}`);
      process.exit(2);
    }
    asOf = t;
  } else {
    args.push(rawArgs[i]);
  }
}
const files = args.length
  ? args
  : ['digital-place', 'physical-place', 'incident'].map(k => path.join(dir, `examples/${k}.example.json`));

let fail = 0;
for (const f of files) {
  let data;
  try {
    data = JSON.parse(fs.readFileSync(path.resolve(f), 'utf8'));
  } catch (e) {
    fail++;
    console.log(`\n❌ ${f}: JSON 解析失败 ${e.message}`);
    continue;
  }
  const errs = validateOne(data, '$', asOf);
  const warns = errs.filter(e => e.startsWith('WARN') || e.includes(': WARN'));
  const errors = errs.filter(e => !(e.startsWith('WARN') || e.includes(': WARN')));
  const n = Array.isArray(data) ? data.length : 1;
  if (errors.length) {
    fail++;
    console.log(`\n❌ ${f}（${n} 条记录）`);
    errors.slice(0, 40).forEach(e => console.log('   ' + e));
    if (errors.length > 40) console.log(`   ... 共 ${errors.length} 条错误，省略其余`);
  } else {
    console.log(`✅ ${f}（${n} 条记录，结构 + 附加规则 + Issue 流转全通过${warns.length ? `，${warns.length} 条告警` : ''}）`);
  }
  warns.forEach(e => console.log(`   ⚠️ ${e}`));
}
process.exit(fail ? 1 : 0);
