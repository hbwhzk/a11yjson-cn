#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EAV 长表式官方无障碍设施台账 → A11yJSON-CN 物理域导入管道
（首个实装参照：某直辖市公共数据开放平台设施台账；数据获取走官方授权渠道，明细不入公开仓库）

用法: python schema/import_beijing.py [点位数] [csv路径]
      csv路径缺省取 refs/ 下本地文件（不入库）；字段名适配需按数据集实际表头调整
输出: schema/examples/imported/beijing-places.json（PlaceInfoCN 数组）
"""
import csv, json, math, sys, os, collections

# ---------- 坐标转换：BD-09 -> GCJ-02 -> WGS84 ----------
x_pi = math.pi * 3000.0 / 180.0
pi = math.pi
a = 6378245.0
ee = 0.00669342162296594323

def bd09_to_gcj02(bd_lon, bd_lat):
    x = bd_lon - 0.0065
    y = bd_lat - 0.006
    z = math.sqrt(x*x + y*y) - 0.00002 * math.sin(y * x_pi)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * x_pi)
    return z * math.cos(theta), z * math.sin(theta)

def _transform_lat(lon, lat):
    ret = -100.0 + 2.0*lon + 3.0*lat + 0.2*lat*lat + 0.1*lon*lat + 0.2*math.sqrt(abs(lon))
    ret += (20.0*math.sin(6.0*lon*pi) + 20.0*math.sin(2.0*lon*pi)) * 2.0/3.0
    ret += (20.0*math.sin(lat*pi) + 40.0*math.sin(lat/3.0*pi)) * 2.0/3.0
    ret += (160.0*math.sin(lat/12.0*pi) + 320*math.sin(lat*pi/30.0)) * 2.0/3.0
    return ret

def _transform_lon(lon, lat):
    ret = 300.0 + lon + 2.0*lat + 0.1*lon*lon + 0.1*lon*lat + 0.1*math.sqrt(abs(lon))
    ret += (20.0*math.sin(6.0*lon*pi) + 20.0*math.sin(2.0*lon*pi)) * 2.0/3.0
    ret += (20.0*math.sin(lon*pi) + 40.0*math.sin(lon/3.0*pi)) * 2.0/3.0
    ret += (150.0*math.sin(lon/12.0*pi) + 300.0*math.sin(lon/30.0*pi)) * 2.0/3.0
    return ret

def gcj02_to_wgs84(lon, lat):
    dlat = _transform_lat(lon-105.0, lat-35.0)
    dlon = _transform_lon(lon-105.0, lat-35.0)
    radlat = lat/180.0*pi
    magic = math.sin(radlat); magic = 1 - ee*magic*magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat*180.0)/((a*(1-ee))/(magic*sqrtmagic)*pi)
    dlon = (dlon*180.0)/(a/sqrtmagic*math.cos(radlat)*pi)
    mglat = lat+dlat; mglon = lon+dlon
    return lon*2-mglon, lat*2-mglat

def bd09_to_wgs84(lon, lat):
    glon, glat = bd09_to_gcj02(lon, lat)
    wlon, wlat = gcj02_to_wgs84(glon, glat)
    return round(wlon, 6), round(wlat, 6)

# ---------- 元素名称 -> category 映射（94 种归并到核心类） ----------
ELEM_MAP = {
    '行进盲道': 'tactileGuideStrip', '提示盲道': 'tactileGuideStrip', '盲道': 'tactileGuideStrip',
    '缘石坡道': 'curbRamp', '无障碍坡道': 'ramp', '出入口坡道': 'ramp', '出入口坡化': 'ramp',
    '轮椅坡道': 'ramp', '上下车坡板': 'ramp',
    '无障碍电梯': 'elevator', '无障碍电梯/直梯': 'elevator', '升降平台': 'platformLift',
    '无障碍卫生间': 'restroom', '无障碍卫生间/厕位': 'restroom', '无障碍厕位': 'restroom',
    '公共无障碍卫生间/厕位': 'restroom', '公共区域无障碍卫生间/厕位无障碍卫生间': 'restroom',
    '无障碍客房': 'room', '客房/无障碍客房': 'room',
    '无障碍停车位': 'wheelchairParking', '无障碍机动车位': 'wheelchairParking', '无障碍停车位数量': 'wheelchairParking',
    '低位服务设施': 'desk', '低位就餐设施': 'desk', '低位自助设备': 'desk',
    '无障碍席位': 'wheelchairPlaces', '轮椅安全通道': 'pathway', '无障碍通道': 'pathway',
    '楼梯扶手': 'grabBars', '楼内扶手': 'grabBars', '安全抓杆': 'grabBars', '无障碍扶手': 'grabBars',
    '无障碍洗手盆': 'basin',
    '公共无障碍淋浴间': 'shower', '公共无障碍浴室': 'shower', '无障碍浴室': 'shower',
    '轮椅固定装置': 'vehicleSecurement',
    '语音、字幕报站系统': 'audioAnnouncement',
    '声光报警系统': 'alarm', '闪光震动': 'alarm',
    '信息无障碍': 'digitalA11y', '信息交流无障碍': 'digitalA11y', '信息无障碍功能情况': 'digitalA11y',
    '无障碍设施的接驳程度': 'connectivity',  # 特殊：不是设施，是接驳健康度
    '楼内示意图': 'signageMap', '无障碍标识': 'signage', '无障碍旅游路线': 'route',
    '地面防滑': 'surface', '地面不积水': 'surface',
    '手语服务': 'signLanguage', '盲文': 'braille', '语音、文字提示': 'audioTextHint',
    '电话预约': 'phoneBooking', '适合乘坐轮椅者推行的购物车': 'cart',
    '新闻节目配备字母或手语': 'caption', '电视节目配备字幕': 'caption',
}

STATUS_TO_WORKING = {'标准': True, '良好': True, '一般': True, '不标准': False, '无': False, '未接驳': False, '不涉及': None}

# v0.5 枚举代码化（locale.zh-CN.json 中文标签）：原始中文状态保留在 statusText，规范字段用英文码
SNAPSHOT_AT = '2023-04-27T00:00:00+08:00'  # 数据集快照日（非实地观察时间，见 sourceNote）
CONN_MAP = {'良好': 'good', '一般': 'fair', '未接驳': 'disconnected', '不涉及': 'notApplicable'}
SIMPLE_MAP = {'标准': 'clear', '良好': 'clear', '一般': 'conditional', '不标准': 'blocked', '无': 'absent', '未接驳': 'blocked', '不涉及': 'notApplicable'}

# 点位健康度唯一规则（spec/02 §5 成文；视图层只读 healthScore，不得自行计算）
def health_of(domain, statuses, sig_statuses=frozenset()):
    """点位健康度（spec/02 §5；v0.6 增补：标识「无/不标准」→ fair，不到 missing）"""
    if domain == '信息交流':
        return 'digital'
    if '无' in statuses:
        return 'missing'
    if statuses & {'不标准', '一般', '未接驳'}:
        return 'fair'
    if sig_statuses & {'无', '不标准'}:
        return 'fair'
    return 'good'

DISTRICT_CODE = {
    '东城区':'110101','西城区':'110102','朝阳区':'110105','丰台区':'110106','石景山区':'110107',
    '海淀区':'110108','门头沟区':'110109','房山区':'110111','通州区':'110112','顺义区':'110113',
    '昌平区':'110114','大兴区':'110115','怀柔区':'110116','平谷区':'110117','密云区':'110118',
    '延庆区':'110119','北京市':'110000',
}

def convert(rows, limit, stratify=True):
    IDX = rows['IDX']; data = rows['data']
    def col(r, n):
        i = IDX.get(n); return r[i].strip() if i is not None and i < len(r) else ''

    # 按点位编码聚合（保留每条记录的领域用于分层）
    points = collections.OrderedDict()
    for r in data:
        code = col(r, '点位编码')
        if not code: continue
        points.setdefault(code, []).append(r)

    # 分层抽样：按领域分组，各领域按比例取，保证覆盖所有领域（含信息交流）
    if stratify:
        by_domain = collections.defaultdict(list)
        for code, recs in points.items():
            dom = col(recs[0], '所属领域') or '未知'
            by_domain[dom].append((code, recs))
        # 信息交流领域全取，其它按比例
        sampled = []
        domains = list(by_domain.items())
        # 先全取信息交流（数据极少但价值最高）
        for dom, lst in domains:
            if dom == '信息交流':
                sampled.extend(lst)
        remaining = limit - len(sampled)
        others = [(d, l) for d, l in domains if d != '信息交流']
        per = max(1, remaining // max(1, len(others)))
        for dom, lst in others:
            sampled.extend(lst[:per])
        points = collections.OrderedDict(sampled)

    out = []
    for code, recs in points.items():
        if len(out) >= limit: break
        base = recs[0]
        lonlat = col(base, '百度地图经纬度')
        lon = lat = None
        if lonlat and ',' in lonlat:
            try:
                lo, la = lonlat.split(','); lon, lat = float(lo), float(la)
            except ValueError:
                pass
        wlon = wlat = None
        if lon is not None:
            wlon, wlat = bd09_to_wgs84(lon, lat)

        equipments, connectivity, signages = [], None, []
        raw_statuses = set()
        raw_sig_statuses = set()
        for r in recs:
            elem = col(r, '元素名称'); status = col(r, '元素状态')
            signage = col(r, '元素对应标识'); sig_status = col(r, '标识状态')
            if status: raw_statuses.add(status)
            if elem == '无障碍设施的接驳程度':
                # 同一点位可能有多条接驳记录（官方分路段采集）：取最差值（保守原则，与 healthScore 同口径）
                if status:
                    sev = {'未接驳': 3, '一般': 2, '良好': 1, '不涉及': 0}
                    if connectivity is None or sev.get(status, 0) > sev.get(connectivity, 0):
                        connectivity = status
                continue
            if signage:
                if sig_status:
                    raw_sig_statuses.add(sig_status)
                signages.append({'kind': signage, 'status': sig_status or '未知', 'observedAt': SNAPSHOT_AT})
            cat = ELEM_MAP.get(elem, 'other')
            isw = STATUS_TO_WORKING.get(status)
            eq = {
                'id': f'{code}-E{len(equipments)+1:02d}',
                'category': cat,
                'elementName': elem,
                'isWorking': bool(isw) if isw is not None else False,
                'statusText': status or '未知',
                'status': SIMPLE_MAP.get(status, 'unknown'),
                'observedAt': SNAPSHOT_AT,
            }
            equipments.append(eq)

        place = {
            'id': code,
            'type': 'place',
            'specVersion': '0.5.0',
            'name': col(base, '点位名称') or code,
            'adminCode': DISTRICT_CODE.get(col(base, '所属区划'), '110000'),
            'address': col(base, '地址'),
            'category': col(base, '类别'),
            'domain': col(base, '所属领域'),
            'street': col(base, '所属街道'),
            'geometry': {
                'type': 'Point',
                'coordinates': [wlon, wlat] if wlon is not None else [0, 0],
                'originalCoordSystem': 'BD-09',
                'originalCoordinates': [lon, lat] if lon is not None else [0, 0],
            },
            'equipment': equipments,
            'restroom': {},
            'tactileGuideSegments': [],
        }
        # 接驳健康度挂到第一条盲道段或独立记录
        if connectivity:
            place['equipment'].append({
                'id': f'{code}-CONN', 'category': 'connectivity',
                'elementName': '无障碍设施的接驳程度', 'isWorking': connectivity in ('良好','一般'),
                'statusText': connectivity, 'connectivity': CONN_MAP.get(connectivity, 'notApplicable'),
                'observedAt': SNAPSHOT_AT,
            })
        place['healthScore'] = health_of(place['domain'], raw_statuses, raw_sig_statuses)
        place['sourceNote'] = '官方无障碍设施台账（来源依官方渠道授权使用，明细不入公开仓库）；observedAt 为数据集快照时间非实地观察时间；已整改台账，「不标准/无/未接驳」为已整改未销账项'
        if signages:
            # 标识独立对象，挂在点位级
            place['signages'] = signages
        out.append(place)
    return out

def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    path = 'refs/beijing_wuzhangai.csv'
    with open(path, 'r', encoding='gb18030', errors='replace', newline='') as f:
        rows = list(csv.reader(f))
    header = rows[1]
    data = [r for r in rows[2:] if any(c.strip() for c in r)]
    IDX = {h: i for i, h in enumerate(header)}
    places = convert({'IDX': IDX, 'data': data}, limit)
    os.makedirs('schema/examples/imported', exist_ok=True)
    outp = 'schema/examples/imported/beijing-places.json'
    json.dump(places, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f'✅ 转换 {len(places)} 个点位 -> {outp}')
    # 抽 1 个打印
    print('\n=== 示例点位（第1个）===')
    print(json.dumps(places[0], ensure_ascii=False, indent=2)[:1800])

if __name__ == '__main__':
    main()
