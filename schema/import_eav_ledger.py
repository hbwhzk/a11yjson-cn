#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EAV 长表式官方无障碍设施台账 → A11yJSON-CN 物理域导入管道（通用）
（首个实装参照：某直辖市公共数据开放平台设施台账；数据获取走官方授权渠道，明细不入公开仓库。
 方法公开、指路标不公开——本文件只承载转换逻辑，不含任何具体数据集的接入配置。）

用法:
  python schema/import_eav_ledger.py --input your-dataset.csv       --district-map schema/district-map.example.json       --snapshot 2023-04-27T00:00:00+08:00       [--output schema/examples/imported/places.json] [--limit 100] [--source-note "..."]

输入: EAV 长表 CSV（GB18030 编码；表头第 2 行起；字段名需与所辖数据集实际表头对齐，
      核心字段：所属领域/类别/点位名称/地址/百度地图经纬度/所属区划/所属街道/点位编码/
      元素名称/元素状态/元素对应标识/标识状态）
输出: PlaceInfoCN 数组 JSON（spec/02）
"""
import csv, json, math, sys, os, collections, argparse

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
# observedAt 由 CLI --snapshot 注入（快照时间非实地观察时间，见 sourceNote）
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

def convert(rows, limit, district_map, snapshot_at, source_note=None, stratify=True):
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
                signages.append({'kind': signage, 'status': sig_status or '未知', 'observedAt': snapshot_at})
            # 元素名称本身是标识类（如「无障碍标识」行）：已由 signages 独立承接，不再并入 equipment
            # 否则其「无/不标准」状态会同时进 raw_statuses，造成 missing 假阳性（标识缺失≠设施缺失，spec/02 §5）
            if elem == '无障碍标识':
                continue
            if status:
                raw_statuses.add(status)   # 仅设施状态进健康度设施口径（标识状态走 raw_sig_statuses，spec/02 §5 v0.6）
            cat = ELEM_MAP.get(elem, 'other')
            isw = STATUS_TO_WORKING.get(status)
            eq = {
                'id': f'{code}-E{len(equipments)+1:02d}',
                'category': cat,
                'elementName': elem,
                'isWorking': bool(isw) if isw is not None else False,
                'statusText': status or '未知',
                'status': SIMPLE_MAP.get(status, 'unknown'),
                'observedAt': snapshot_at,
            }
            equipments.append(eq)

        place = {
            'id': code,
            'type': 'place',
            'specVersion': '0.5.0',
            'name': col(base, '点位名称') or code,
            'adminCode': district_map.get(col(base, '所属区划'), '000000'),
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
                'observedAt': snapshot_at,
            })
        place['healthScore'] = health_of(place['domain'], raw_statuses, raw_sig_statuses)
        # sourceNote 两层拆分（spec/06 §3）：公开默认层在代码里；数据集具体缺陷描述走 --source-note 覆盖（私有配置不入库）
        place['sourceNote'] = source_note or '官方无障碍设施台账（来源依官方渠道授权使用，明细不入公开仓库）；台账状态值反映整改进度而非纯现状；observedAt 为数据集快照时间非实地观察时间'
        if signages:
            # 标识独立对象，挂在点位级
            place['signages'] = signages
        out.append(place)
    return out

DEFAULT_SOURCE_NOTE = '官方无障碍设施台账（来源依官方渠道授权使用，明细不入公开仓库）；台账状态值反映整改进度而非纯现状；observedAt 为数据集快照时间非实地观察时间'

def main():
    ap = argparse.ArgumentParser(
        description='EAV 长表式官方无障碍设施台账 → A11yJSON-CN 物理域导入管道（方法见 spec/06）',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--input', required=True, metavar='CSV', help='EAV 长表 CSV 路径（如 your-dataset.csv）')
    ap.add_argument('--output', default='schema/examples/imported/places.json', help='输出 JSON 路径（默认 schema/examples/imported/places.json）')
    ap.add_argument('--limit', type=int, default=100, help='抽样点位数（默认 100；0=全量）')
    ap.add_argument('--snapshot', required=True, help='数据集快照时间 ISO 格式（如 2023-04-27T00:00:00+08:00），写入 observedAt')
    ap.add_argument('--district-map', required=True, help='区划映射 JSON 文件路径（{"区划名": "6位行政区划码"}）')
    ap.add_argument('--source-note', default=None, help='覆盖默认 sourceNote（数据集具体缺陷描述等私有配置，不入公开仓库）')
    a = ap.parse_args()

    with open(a.input, 'r', encoding='gb18030', errors='replace', newline='') as f:
        rows = list(csv.reader(f))
    header = rows[1]
    data = [r for r in rows[2:] if any(c.strip() for c in r)]
    IDX = {h: i for i, h in enumerate(header)}

    with open(a.district_map, 'r', encoding='utf-8') as f:
        district_map = json.load(f)

    places = convert({'IDX': IDX, 'data': data}, a.limit, district_map, a.snapshot, a.source_note or DEFAULT_SOURCE_NOTE)
    os.makedirs(os.path.dirname(a.output) or '.', exist_ok=True)
    json.dump(places, open(a.output, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(f'✅ 转换 {len(places)} 个点位 -> {a.output}')

if __name__ == '__main__':
    main()
