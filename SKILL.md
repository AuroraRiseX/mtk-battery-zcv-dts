---
name: mtk-battery-zcv-dts
description: 根据电池厂商提供的 ZCV 曲线 Excel 与电池规格书（.doc/.docx/pdf），在 MediaTek MT6833/MT6853/MT6873 kernel-4.14 的 bat_setting dtsi 中生成并接入 GM30 库伦计电池曲线与规格参数。适用于“添加/修改 MTK 电池曲线、ZCV 表、battery0_profile_t0..t4、BATTERY_PROP_CV、battery_select_z316.dtsi”等任务。
---

# MTK 平台电池曲线与规格参数配置

## 概述

本技能沉淀 MTK GM30 Fuel Gauge 的电池曲线（ZCV）接入原理与标准流程：从厂商 ZCV Excel 提取 5 个温度档的 OCV/容量/内阻，按 GM30 列单位换算并插值为 100 行 dtsi 表，再结合规格书填写满电电压、关机电压、充电电流与温度保护参数，最后以互斥的 `#elif` 分支接入项目电池选择链。

## 使用时机

- 拿到 `ZCV曲线.xlsx` 和电池规格书，需要在 `alps/kernel-4.14/arch/arm64/boot/dts/mediatek/bat_setting/` 下新增电池配置。
- 需要排查 MTK 电量计曲线单位、温度档映射、容量归一化、充放电参数与 dts 分支选择问题。

## 工作流程

1. **读取输入资料**
   - ZCV Excel：用 `openpyxl` 读取 `data_only=True`；常见列为每组 `OCV, VC, mAh, R(battery), DOD, R(x1000)`，温度组为 50/25/10/0/-10℃。
   - 规格书 `.doc`（OLE 二进制）：`libreoffice` 可能静默失败，使用 `scripts/extract_doc_text.py` 直接解析 WordDocument 流；提取标称电压、额定/典型容量、充电限制电压、放电终止电压、充放电电流、充电温度范围、NTC 参数、Cmax/关机电压。
   - 详细字段映射见 `references/mtk_battery_profile_guide.md`。

2. **生成 ZCV profile 表**
   - 运行 `scripts/gen_zcv_table.py` 生成 `table_z316_<pack>.dtsi`。
   - 关键换算（详见参考文档）：
     - 列单位：`Q(0.1mAh), OCV(0.1mV), R(0.1mΩ)`，即 Excel 的 `mAh × 10`、`OCV × 10`、`R(x1000) × 10`。
     - 温度映射：`T0=50℃、T1=25℃、T2=10℃、T3=0℃、T4=-10℃`，必须与 prop 中 `TEMPERATURE_T0..T4` 一致。
     - 容量基准：使用 ZCV 表中的 `Cmax`（3.4V 关机对应容量），5 张表共用同一组均匀 100 行的 Q 值；低温端提前到达截止点的曲线按末值补齐。
     - DOD=0 行无 mAh/VC 时以 Q=0 并以该行 OCV、R 补齐（或按项目惯例复制 DOD=1 行）。

3. **创建 prop 文件**
   - 以 `assets/prop_template.dtsi` 为模板，复制同项目已有 prop 的寄存器/校准项，按规格书更新 `BATTERY_PROP_CV`（单位 µV）、关机电压相关项与文件头注释。
   - 在 prop 中 `#include "table_z316_<pack>.dtsi"` 与 `#include "../../mt6833_battery_prop_dim2_ext.dtsi"`。

4. **接入选择链（保持旧电池不变）**
   - 在 `bat_setting/z316/battery_select_z316.dtsi` 原有的 `#if/#elif/#else` 链中新增一个 `#elif defined(BATTERY_PACK_<pack>)` 分支。
   - **不要**新增独立 `#if ... #endif` 块：会与链尾 `#else #error wrong BATTERY_PACK_xxxx` 冲突，且当两个宏同时定义时产生重复的 `bat_gm30: battery` 节点。
   - 默认不修改 `bat_setting/battery_define_prj.dtsi`；仅在用户明确要求切换当前生效电池时，才替换其中的 `BATTERY_PACK_xxx` 宏。

5. **同步充电器 dts（按规格书）**
   - 在 `arch/arm64/boot/dts/mediatek/mt6833.dts` 的 `mediatek,charger` 节点中，`battery_cv` 由 `BATTERY_PROP_CV` 自动带入；按规格书把新电池加入 2A 充电电流分支，并用条件编译设置 `min_charge_temp` / `max_charge_temp`（其余电池保留 `#else` 原值）。
   - 注意 `enable_sw_jeita` 通常被注释，jeita CV 值不生效。

6. **校验与提交**
   - 运行 `scripts/verify_battery_dts.py` 检查表行数、列数、OCV 单调性与生成 dtsi 结构。
   - 用 cpp 预处理验证（含默认电池与新电池两种宏）：
     ```bash
     cd alps/kernel-4.14/arch/arm64/boot/dts
     gcc -E -P -x assembler-with-cpp -I. mediatek/bat_setting/battery_select.dtsi
     ```
     检查无 `#error`、仅有一个 `bat_gm30: battery` 节点、`battery0_profile_info` 指向目标曲线。
   - 仅在用户要求时本地 `git commit`，未明确要求不 push。

## 资源

- `references/mtk_battery_profile_guide.md`：GM30 曲线表格式、单位推导、dts 包含链、规格书字段映射、常见坑。
- `scripts/gen_zcv_table.py`：ZCV Excel → 5 温度档 dtsi 表生成器。
- `scripts/extract_doc_text.py`：WPS/Word 二进制 `.doc` 文本提取（OLE piece table）。
- `scripts/verify_battery_dts.py`：生成结果结构校验。
- `assets/prop_template.dtsi`：prop dtsi 模板。
