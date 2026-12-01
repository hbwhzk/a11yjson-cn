#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
zeroa11y.site 扫描报告（axe-core）→ A11yJSON-CN 信息产品域记录
用法: python schema/import_axe.py <axe-core扫描报告.json>
      报告可由任意 axe-core 扫描产线生成
产出: DigitalPlaceInfo（autoTest 来源、带证据、带 GB/WCAG/EN 三层映射）

设计要点：
- 扫描只覆盖「机械可判」判据（约 30-40%），未覆盖判据一律 unknown，绝不说「不存在」（autoTest 假阴性纪律）
- 每条违规 = 一条 Assessment(value=impossible/notAvailable) + 一条 Incident(已确认，待修复)
- 每条通过 = 一条 Assessment(value=possible/always)
- evidence 指向扫描报告原文（token 可溯源）
"""
import json, sys, os, collections

# axe rule id → (criterionId, 等级, WCAG, EN, 中文判据名)
# 等级取自 04 表已核准的 58 项；近似映射在 note 标注
AXE_MAP = {
    'image-alt':           ('GB37668-P1-02', '二级', 'WCAG21:1.1.1', 'EN301549:9.1.1.1; 508:E205', '非文本内容替代文本'),
    'image-redundant-alt': ('GB37668-P2-18', '二级', 'WCAG21:1.1.1', 'EN301549:9.1.1.1', '装饰性内容访问（近似：冗余替代文本应隐藏）'),
    'aria-roles':          ('GB37668-P4-54', '一级', 'WCAG21:4.1.2', 'EN301549:9.4.1.2; 508:505', '辅助技术兼容（ARIA 角色有效）'),
    'aria-valid-attr':     ('GB37668-P4-54', '一级', 'WCAG21:4.1.2', 'EN301549:9.4.1.2; 508:505', '辅助技术兼容（ARIA 属性有效）'),
    'color-contrast':      ('GB37668-P1-07', '三级', 'WCAG21:1.4.3', 'EN301549:9.1.4.3', '视觉呈现（近似：颜色对比度）'),
    'definition-list':     ('GB37668-P3-46', '二级', 'WCAG21:1.3.1', 'EN301549:9.1.3.1', '结构与关系语义（近似：正确定义列表）'),
    'frame-title':         ('GB37668-P4-55', '一级', 'WCAG21:4.1.2', 'EN301549:9.4.1.2', '功能性组件功能（框架可访问名称）'),
    'label-title-only':    ('GB37668-P2-35', '二级', 'WCAG21:3.3.2', 'EN301549:9.3.3.2', '输入提示（表单可见标签）'),
    'landmark-one-main':   ('GB37668-P3-46', '二级', 'WCAG21:1.3.1', 'EN301549:9.1.3.1', '结构与关系语义（近似：主 landmark）'),
    'link-name':           ('GB37668-P1-03', '一级', 'WCAG21:2.4.4', 'EN301549:9.2.4.4', '非文本链接（链接可辨识文本）'),
}
CONFIDENCE_BY_SOURCE = {'autoTest': 'medium'}

def main(path):
    rep = json.load(open(path, encoding='utf-8'))
    url = rep['url']
    domain = url.replace('https://','').replace('http://','').split('/')[0]
    vio = rep.get('violationsPreview', rep.get('violations', []))

    assessments, incidents = [], []
    for v in vio:
        rid = v['id']
        if rid not in AXE_MAP:
            continue  # 未映射规则先跳过，不硬塞
        cid, level, wcag, intl, cn = AXE_MAP[rid]
        n_nodes = len(v.get('nodes', []))
        first = v['nodes'][0] if v.get('nodes') else {}
        assessments.append({
            'criterionId': cid, 'wcagRef': wcag, 'intlRefs': intl,
            'value': 'impossible',
            'level': level,
            'evidence': [{
                'kind': 'testReport',
                'uri': f'scan-report://{rep.get("token","")}',
                'capturedAt': rep['timestamp'],
                'context': f"axe-core via zeroa11y.site; 违规实例 {n_nodes} 处; 首处: {(first.get('target') or [''])[0]}"
            }],
            'provenance': {'source': 'autoTest', 'confidence': 'medium'},
            'testedWith': {'osVersion': 'n/a(服务端扫描)', 'screenReader': 'axe-core 4.13', 'appVersion': 'n/a'},
            'note': f"{cn}——{v['help'][:50]}（{n_nodes} 处）"
        })
        incidents.append({
            'id': f'issue-{domain}-{rid}',
            'specVersion': '0.5.0',
            'objectType': 'digitalPlace',
            'currentStatus': 'confirmed',
            'criterionGuess': cid,
            'transcript': f'自动扫描发现：{v["help"]}',
            'history': [{
                'to': 'pending', 'at': rep['timestamp'], 'by': 'zeroa11y-scanner',
                'note': '自动扫描入库（新建）'
            }, {
                'from': 'pending', 'to': 'confirmed', 'at': rep['timestamp'], 'by': 'zeroa11y-scanner',
                'evidence': [{'kind': 'testReport', 'uri': f'scan-report://{rep.get("token","")}', 'capturedAt': rep['timestamp']}],
                'note': f'axe rule={rid}, impact={v.get("impact")}, {n_nodes} 处实例——机器实锤存在，扫描系统确认'
            }],
            'provenance': {'source': 'autoTest', 'confidence': 'medium'}
        })

    # 同一判据多条违规合并（一条判据一条 Assessment）
    merged = collections.OrderedDict()
    for a in assessments:
        k = a['criterionId']
        if k in merged:
            merged[k]['note'] += f'；另见 {a["note"][:30]}'
        else:
            merged[k] = a
    assessments = list(merged.values())

    place = {
        'id': domain, 'type': 'digitalPlace', 'specVersion': '0.5.0', 'name': f'{domain}（自动扫描）',
        'digitalKind': 'web', 'identity': domain, 'vendor': '待核实（可从备案信息补全）',
        'elderModeCertified': None, 'category': '政府网站',
        'assessments': assessments,
        'interfaces': [{
            'id': 'if-home', 'name': '首页', 'stepIndex': 0,
            'nonVisualCompletable': 'partial',
            'incidents': incidents
        }],
        'scanMeta': {
            'score': rep['score'],
            'violations': rep['violationsCount'], 'passes': rep['passesCount'],
            'inapplicable': rep['inapplicableCount'], 'incomplete': rep['incompleteCount'],
            'scannedAt': rep['timestamp'],
            'coverageNote': 'axe 仅覆盖机械可判判据（约 30-40%）；未覆盖判据 = unknown，绝不判定「不存在」'
        }
    }
    return place

if __name__ == '__main__':
    path = sys.argv[1]
    place = main(path)
    os.makedirs('schema/examples/imported', exist_ok=True)
    out = 'schema/examples/imported/digital-scanned.json'
    # 追加写入（支持多站点累积）
    existing = []
    if os.path.exists(out):
        existing = json.load(open(out, encoding='utf-8'))
        existing = [p for p in existing if p['id'] != place['id']]
    existing.append(place)
    json.dump(existing, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f"✅ {place['id']}: {len(place['assessments'])} 条 Assessment + {len(place['interfaces'][0]['incidents'])} 条 Incident")
    print(f"   扫描分 {place['scanMeta']['score']}，违规 {place['scanMeta']['violations']} / 通过 {place['scanMeta']['passes']}")
    print(f"   输出: {out}（累计 {len(existing)} 个站点）")
