# MTK 电池 ZCV 曲线与规格参数配置

沉淀 MediaTek GM30 库伦计（Fuel Gauge）电池曲线（ZCV）的接入原理与标准流程：从电池厂商提供的 ZCV 曲线 Excel 与规格书（`.doc` / `.docx` / `.pdf`）出发，生成 kernel-4.14 `bat_setting` 下的 `battery0_profile_t0..t4` dtsi 表、prop 参数与充电器配置，并安全地接入项目的电池选择链。

适用于 **MT6833 / MT6853 / MT6873 + kernel-4.14** 平台，典型场景：新增或修改电池曲线、生成 ZCV 表、填写 `BATTERY_PROP_CV`、在 `battery_select_z316.dtsi` 中增加电池分支等。

## 目录结构

```
.
├── SKILL.md                              # 完整工作流程（供 AI Skill 使用）
├── assets/
│   └── prop_template.dtsi                # prop dtsi 模板
├── references/
│   └── mtk_battery_profile_guide.md      # 原理、单位推导、字段映射、常见坑
└── scripts/
    ├── extract_doc_text.py               # 二进制 .doc 规格书文本提取
    ├── gen_zcv_table.py                  # ZCV Excel → 5 温度档 dtsi 表
    └── verify_battery_dts.py             # 表结构与 cpp 预处理校验
```

## 环境与依赖

```bash
pip install openpyxl olefile
```

校验时的 cpp 预处理还需系统具备 `gcc`（命令为 `gcc -E -P -x assembler-with-cpp`）。

## 快速开始

### 1. 提取规格书文本（仅 `.doc` 二进制需要）

WPS 生成的 `.doc` 用 LibreOffice 可能静默失败，可直接解析 OLE 的 WordDocument 流：

```bash
python3 scripts/extract_doc_text.py path/to/spec.doc -o spec.txt
```

从中提取标称电压、额定/典型容量、充电限制电压、放电终止电压、充放电电流、充电温度范围、NTC 参数与关机电压。字段映射见 `references/mtk_battery_profile_guide.md` 第 3 节。

### 2. 生成 ZCV profile 表

```bash
python3 scripts/gen_zcv_table.py \
  --xlsx "104554-3800 ZCV曲线.xlsx" \
  --sheet ZCV \
  --out table_z316_qhpw_440v_3800mah.dtsi \
  --info 'battery0_profile_info = "vendor,cell,4400mv,3800mah,5table";' \
  --cmax 3845 \
  --note "N316-JH-3800mAh (104554 cell)"
```

常用参数：

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--xlsx` | 必填 | 厂商 ZCV 曲线 Excel |
| `--out` | 必填 | 输出 dtsi 路径 |
| `--sheet` | `ZCV` | 工作表名 |
| `--cmax` | 自动读取 | 容量基准（mAh），取 3.4V 关机对应容量 |
| `--rows` | `100` | 每个温度档的行数 |
| `--cols` | `3` | 3 列标准格式或 4 列（第 4 列为缩放内阻） |
| `--col4-ratio` | `0.75` | 4 列模式下 `col4 = round(col3 × ratio)` |
| `--groups` | `5` | 温度档数量 T0..T4 |
| `--start-col` / `--group-step` | `2` / `7` | 第一组 OCV 列号（1-based）与组间列跨度 |
| `--data-start` / `--data-end` | `2` / 末行 | 数据行范围 |
| `--temp-names` | `50,25,10,0,-10` | 仅用于文件头注释 |

### 3. 创建 prop 并接入选择链

- 以 `assets/prop_template.dtsi` 为模板，复制同项目已有 prop 的寄存器/校准项，按规格书更新 `BATTERY_PROP_CV`（单位 µV）与关机电压项。
- prop 中 `#include "table_z316_<pack>.dtsi"` 与 `#include "../../mt6833_battery_prop_dim2_ext.dtsi"`。
- 在 `bat_setting/z316/battery_select_z316.dtsi` 的 `#if/#elif/#else` 互斥链中**新增一个 `#elif defined(BATTERY_PACK_<pack>)` 分支**；不要写独立 `#if` 块（会与链尾 `#else #error` 冲突，或在两个宏同时定义时产生重复的 `bat_gm30: battery` 节点）。
- 默认不改 `battery_define_prj.dtsi`；仅当明确要求切换当前生效电池时才替换其中的 `BATTERY_PACK_xxx` 宏。
- 同步 `mt6833.dts` 的 `mediatek,charger` 节点：`battery_cv` 由 `BATTERY_PROP_CV` 带入，按规格书把新电池加入充电电流分支，并用 `#if` 设置 `min_charge_temp` / `max_charge_temp`。

### 4. 校验

```bash
# 表结构：行数/列数、Q 递增、OCV 单调不增、内阻为正
python3 scripts/verify_battery_dts.py --table table_z316_qhpw_440v_3800mah.dtsi

# 预处理：确认仅一个 bat_gm30 节点、profile 指向目标电池
# 把 SCRIPT 替换为本仓库 scripts/verify_battery_dts.py 的实际路径
cd alps/kernel-4.14/arch/arm64/boot/dts
python3 "$SCRIPT" \
  --dts-dir . \
  --select mediatek/bat_setting/battery_select.dtsi \
  --macro BATTERY_PACK_qhpw_440v_3800mah
```

默认宏与新增宏两种情况都要验证；完整构建环境下再跑 DTC 确认无 duplicate node / syntax error，实机可通过 `echo 102 > /proc/battery/dump_log` 查看 kernel table 与满电/关机点表现。

## 关键换算与约定

| 项目 | 约定 |
|---|---|
| 曲线列 1：容量 Q | `0.1 mAh`，即 Excel `mAh × 10`，上限 `Cmax × 10` |
| 曲线列 2：OCV | `0.1 mV`，即 Excel `OCV × 10` |
| 曲线列 3：内阻 R | `0.1 mΩ`，即 Excel `R(x1000) × 10`（`R(x1000)` 已是 mΩ） |
| 温度档 | `T0=50℃、T1=25℃、T2=10℃、T3=0℃、T4=-10℃`，须与 prop 的 `TEMPERATURE_T0..T4` 一致 |
| 行数与插值 | 5 张表各 100 行，共用同一组从 0 到 `Cmax×10` 均匀分布的 Q 值，按 Q 线性插值 |
| `BATTERY_PROP_CV` | 满电电压，单位 µV（4.40V → `4400000`） |

更多细节（dts 包含链、4 列表格式、规格书字段映射、常见坑）见 [`references/mtk_battery_profile_guide.md`](references/mtk_battery_profile_guide.md)。

## 常见坑

- **内阻单位**：`R(x1000)` 是 mΩ，写入 dts 还要再乘 10；不要直接写 `R(battery)` 或 mΩ 数值。
- **温度顺序**：Excel 第一组通常是 50℃（T0）而非 -10℃，错配会导致低温电量跳变。
- **低温截断**：0℃ / -10℃ 曲线末端容量小于 Cmax，需按末值补齐，否则满电附近 SOC 异常。
- **JEITA 不生效**：`/* enable_sw_jeita; */` 被注释时，满电电压由 `BATTERY_PROP_CV` 决定，jeita CV 值无效。
- **量产微调**：`FG_METER_RESISTANCE` 与满电电压需按板端采样电阻、PCB 阻抗和实机放电数据调整。

## License

脚本按仓库现有代码提供；生成的 dtsi 模板头部保留 MediaTek GPLv2 声明。
