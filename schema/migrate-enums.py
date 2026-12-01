#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
枚举迁移脚本（v0.5 交付物）：存量数据中文枚举 → 英文代码
用法: python schema/migrate-enums.py <file.json> [file2.json ...]
规则（拍板）：
- Status：待核→pending / 已确认→confirmed / 待验证→pendingVerification / 已关闭→closed / 已驳回→rejected
- SimpleValue：畅通→clear / 受阻→blocked / 有条件→conditional / 未知→unknown / 不存在|无→absent / 不涉及→notApplicable
  （「已修复」已移出取值——它是状态机事件不是判据值）
- TactileSurface：整砖完好→intact / 破损→damaged / 被占→obstructed / 中断→interrupted / 不连续→discontinuous
- Connectivity：良好→good / 一般→fair / 未接驳→disconnected / 不涉及→notApplicable
- A11yLevel 保留中文（国标术语原文，不迁移）；statusText/标识 status 等原文字段不动
"""
import json, sys, collections

STATUS = {'待核':'pending','已确认':'confirmed','待验证':'pendingVerification','已关闭':'closed','已驳回':'rejected'}
SIMPLE = {'畅通':'clear','受阻':'blocked','有条件':'conditional','未知':'unknown','不存在':'absent','无':'absent','不涉及':'notApplicable'}
SURFACE = {'整砖完好':'intact','破损':'damaged','被占':'obstructed','中断':'interrupted','不连续':'discontinuous'}
CONN = {'良好':'good','一般':'fair','未接驳':'disconnected','不涉及':'notApplicable'}

# 字段名 → 映射表（按字段语义路由，不动自由文本字段）
FIELD_MAP = {
    'currentStatus': STATUS,
    'to': STATUS,
    'from': STATUS,
    'surface': SURFACE,
    'connectivity': CONN,
    'status': SIMPLE,  # 仅命中已知中文值时替换，其余原文保留
}

def migrate(o, counts):
    if isinstance(o, list):
        for v in o: migrate(v, counts)
    elif isinstance(o, dict):
        for k, v in list(o.items()):
            m = FIELD_MAP.get(k)
            if m and isinstance(v, str) and v in m:
                o[k] = m[v]; counts[k] = counts.get(k, 0) + 1
            else:
                migrate(v, counts)

def main():
    for f in sys.argv[1:]:
        d = json.load(open(f, encoding='utf-8'), object_pairs_hook=collections.OrderedDict)
        counts = {}
        migrate(d, counts)
        json.dump(d, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        print(f'✅ {f}: {counts or "无需迁移"}')

if __name__ == '__main__':
    main()
