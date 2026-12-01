# A11yJSON-CN JSON Schema v0.6

机器可校验的数据模型。与 `spec/` 条款一一对应（每字段 description 标注出处）。

## 文件

| 文件 | 内容 | 对应规格 |
|---|---|---|
| `common.schema.json` | 公共脊柱：ObjectId / **Issue（历史链 + currentStatus）** / StatusEvent / Evidence（含 sha256） / Provenance / FullValue / SimpleValue / Connectivity / CriterionId / A11yLevel / CoordSystem（含 BD-09） | spec/01 |
| `digital-place.schema.json` | DigitalPlaceInfo / InterfaceInfo / ComponentInfo / Assessment / Incident（=Issue 引用） | spec/03 |
| `physical-place.schema.json` | PlaceInfoCN / EquipmentInfoCN / SignageInfo（标识独立对象）/ RestroomCN / **TactileGuideSegment（盲道段级 LineString，connectsTo 拼接）** / Geometry（WGS84 库内统一 + 原始坐标保留） | spec/02 |
| `incident.schema.json` | Issue 独立文件格式（两域同构：物理「盲道被占」= 数字「验证码读不出」） | spec/01 §2 + spec/03 §4 |
| `locale.zh-CN.json` | 枚举英文代码 → 中文标签（数据一律英文码入库，界面显示经本表映射；A11yLevel 保留中文） | spec/01 §5 |
| `validate.mjs` | 校验器：内容路由 + JSON Schema + 规范附加规则 + Issue 流转表 + 引用完整性 | — |
| `migrate-enums.py` | 存量数据中文枚举 → 英文代码迁移（v0.5 破坏性变更配套） | spec/01 §5 |
| `import_axe.py` | axe-core 扫描报告 → DigitalPlaceInfo（通用转换器示例） | spec/06 |
| `import_eav_ledger.py` | EAV 长表式官方台账 → 物理域导入管道（通用；区划映射/快照时间经 CLI 注入，专用接入配置不入库） | spec/06 |
| `district-map.example.json` | 区划映射示例文件（实际映射按行政区自备） | spec/06 |
| `examples/` | 三份手写示例（App 产品 / 地铁站+被占盲道 / 语音吐槽事件），全部通过校验 | — |

## 用法

```bash
cd schema
npm install        # 安装 ajv 8.20.0 + ajv-formats 3.0.1（版本已由 package.json 固化）
npm run validate   # 校验三份示例
node validate.mjs path/to/your-data.json              # 校验自己的数据
node validate.mjs --as-of 2026-12-01 your-data.json   # 固定时间基准（72h 时效等规则可复现）
```

**内容路由**：校验器按**数据自身形状**识别类型（`type=place` / `type=digitalPlace` / Issue 特征字段），**不依赖文件名**——文件随便命名；无法识别的数据形状直接报错退出（退出码 1），无静默跳过。

**实例自描述**：根对象 `specVersion` 必填——数据必须自报遵循的规范版本，v0→v1 破坏性变更时据此路由迁移。

## 校验规则（validate.mjs 实现，与 spec 条款对应）

### 硬性规则（违反 = 退出码 1）

| 规则 | 出处 |
|---|---|
| 无法识别的数据形状（内容路由失败） | spec/01 §2 |
| 根对象缺 `specVersion` | spec/01 §2.2 |
| **Issue 流转表强制**：新建→pending→confirmed→pendingVerification→closed（复核不通过打回、closed 可复发）；非法流转拒绝 | spec/01 §2.1 |
| **Issue 一致性**：currentStatus 必须等于 history 末事件 to；from 链条必须连贯 | spec/01 §2.1 |
| P6 判据诚信：流转到 `closed` 必须挂证据 | spec/01 §2 |
| 盲道 `obstructed`（被占）段必须挂 obstructionPhoto | spec/02 §3 |
| 版本坐标三要素（appVersion/osVersion/screenReader）缺失时置信度不得为 high | spec/01 §7 |
| **引用完整性**：盲道段 `connectsTo` 必须指向同点位内存在的段 id；内嵌 Issue `atInterfaceId` 必须指向宿主 `interfaces[].id` | spec/02 §3 / spec/03 |
| Evidence.`sha256` 必须为 64 位十六进制 | spec/01 §6 |

### 告警（⚠️ WARN，不失败）

| 规则 | 出处 |
|---|---|
| 被占记录超 72h 应降级历史记录、不进导航决策（`--as-of` 可固定基准时刻） | spec/02 §4 |
| `widthMM` < 250（GB 50763 行进盲道） | spec/02 §3 |

## v0.6 边界（明确声明，v1 扩展）

- A11yJSON `Accessibility` 完整字段集未展开——`a11yjson` 透传对象，v1 展开为强类型子集
- 置信度自动计算、坐标系转换层为规范配套件，不在 Schema 内
- 跨域引用（闭合功能设备挂物理场所）用 parentId，未做引用完整性校验
- **专用接入配置与数据明细不在本仓库发布**（区划真实映射、数据集具体缺陷注记等走私有配置）；通用转换器（`import_eav_ledger.py`、`import_axe.py`）公开，接入方法见 spec/06
