# MTK GM30 电池曲线与 dts 配置原理

## 1. dts 包含链（MT6833 / kernel-4.14）

```
arch/arm64/boot/dts/mediatek/mt6833.dts
  ├─ #if (CONFIG_MTK_GAUGE_VERSION == 30)
  │    #include "mediatek/bat_setting/battery_select.dtsi"
  │      ├─ #include "mediatek/bat_setting/battery_define_prj.dtsi"
  │      └─ #if defined BATTERY_PROJ_z316
  │           #include "z316/battery_select_z316.dtsi"
  │             └─ #elif defined(BATTERY_PACK_xxx)
  │                  #include "<pack>/prop_z316_<pack>.dtsi"
  │                    ├─ #include "table_z316_<pack>.dtsi"
  │                    └─ #include "../../mt6833_battery_prop_dim2_ext.dtsi"
  │         #else
  │           #define BATTERY_PACK_default
  └─ #if defined BATTERY_PACK_default
       #include "mediatek/bat_setting/mt6833_battery_prop.dtsi"
```

要点：
- `battery_define_prj.dtsi` 决定生效电池宏（例如 `#define BATTERY_PACK_qhpw_440v_3000mah`）。
- `z316/battery_select_z316.dtsi` 是 `#if/#elif/#else #error` 互斥链。新增电池只能作为新的 `#elif` 分支插入；独立 `#if` 块会导致启用新电池时命中 `#else #error`，或两个宏同时定义时重复定义 `bat_gm30: battery`。
- `BATTERY_PROP_CV` 由 prop 文件 `#define`，在 `mt6833.dts` 的 `mediatek,charger` 节点中通过 `#if defined(BATTERY_PROP_CV) battery_cv = <BATTERY_PROP_CV>;` 生效（单位 µV）。
- `mt6833_battery_prop_dim2_ext.dtsi` 提供 `g_PMIC_MIN_VOL` / `g_PON_SYS_IBOOT` / `g_QMAX_SYS_VOL` / `g_FG_PSEUDO100` 二维温度补偿矩阵，各电池 prop 均需包含。

## 2. ZCV 曲线表格式与单位

GM30 标准 3 列格式（参考 MTK GMAT 工具及项目既有表）：

```
battery0_profile_info = "<vendor>,<cell>,<voltage>,<capacity>,5table";
battery0_profile_t0_num = <100>;
battery0_profile_t0_col = <3>;
battery0_profile_t0 =
<
0       43780   1175
...
38450   34480   5175
>;
```

| 列 | 含义 | 单位 | 由 ZCV Excel 换算 |
|---|---|---|---|
| col1 | 容量 Q（DOD 对应电量） | 0.1 mAh | `mAh × 10`，上限为 `Cmax` |
| col2 | 开路电压 OCV | 0.1 mV | `OCV(mV) × 10` |
| col3 | 电池内阻 R | 0.1 mΩ | `R(x1000) × 10`（`R(x1000)` 已是 mΩ） |

- ZCV Excel 的 `R(battery)` 单位为 Ω，`R(x1000) = R(battery) × 1000` = mΩ，`VC = OCV - 400mA × R(battery)`，即常见 400mA（约 0.1C）测试电流。
- 4 列表（如 `qhpw_440v_3000mah`）在第 4 列再给出一组按固定系数缩放的内阻：
  `battery0_profile_info = "...,4table (col3=2.0,col4=1.5)"`，其中 `col4 = round(col3 × 1.5/2.0)`。若没有实测倍率数据，优先使用标准 3 列格式（系数 1.0）。
- 温度档映射（与 prop 中 `TEMPERATURE_T0..T4` 一一对应）：
  - `t0` = 50℃、`t1` = 25℃、`t2` = 10℃、`t3` = 0℃、`t4` = -10℃。
- 每张表固定 100 行，5 张表共用同一组从 0 到 `Cmax × 10` 均匀分布的 Q 值；对源曲线按 Q 做线性插值得到 OCV 与 R。
- `Cmax` 取 ZCV 表中 3.4V 关机电压对应的最大容量（Excel 的 `Cmax` 单元格），例如 3800mAh 电池为 3845mAh → 38450。
- 低温下放电提前触及 VC 下限（如 3000mV），曲线末端容量小于 `Cmax`：末值之后保持最后一个 OCV/R 不变（与项目既有表尾部平台一致）。
- DOD=0 行只有 OCV、R 而无 mAh/VC 时，以 Q=0 并补齐该行 OCV/R；若 R 与 DOD=1 行不同则按原值使用，按 MTK 模板惯例也可以复制 DOD=1 行内容。
- 生成后应确认 OCV 沿 Q 单调递减、每行 3 列、100 行、`battery0_profile_tN_num = <100>` 与 `battery0_profile_tN_col = <3>` 一致。

## 3. 规格书字段 → dts 参数映射

| 规格书参数 | dts 位置 | 换算/说明 |
|---|---|---|
| 充电限制电压 Ucl（4.40V） | `BATTERY_PROP_CV` | `4.40 × 1000000 = 4400000` µV；同平台 4.4V 电池有过手动降 10~30mV 补偿线损的做法（4.43V），默认按规格书取值 |
| 关机/放电终止电压（3.4V 计算基准） | `PMIC_MIN_VOL`、`SHUTDOWN_GAUGE0_VOLTAGE`、`SHUTDOWN_GAUGE1_VBAT` | `3.4 × 10000 = 34000`；`Q_MAX_SYS_VOLTAGE_BAT0` 约为 3450 |
| 标称/额定容量 | `battery0_profile_info` 文本、prop 注释 | 曲线 Q 上限以 ZCV `Cmax` 为准，而非直接填额定容量 |
| 最大持续充电电流（2000mA） | `mt6833.dts` charger 的 `ac_charger_current` 等分支 | 单位 µA：`2000000`；加入新电池的条件编译分支 |
| 充电温度范围（0~50℃） | `mt6833.dts` charger 的 `min_charge_temp` / `max_charge_temp` | 规格书安全工作参数 Tcl/Tcm；用 `#if` 包裹，其余电池保留 `#else` 原值 |
| 温度档 | `TEMPERATURE_T0..T4` | 50/25/10/0/-10℃，与 Excel 5 组列对应 |
| NTC（10K, B=3380） | 非本目录配置 | 由 NTC 温度表/硬件分压决定，规格书仅作核对 |
| 保护板过充/过放/过流（4.475V/2.5V/8A） | 硬件保护板 | 软件不配置，仅作安全边界参考 |

其他 prop 项（`DIFFERENCE_FULLOCV_ITH`、`R_FG_VALUE`、`FG_METER_RESISTANCE`、`CAR_TUNE_VALUE`、`SHUTDOWN_1_TIME`、`KEEP_100_PERCENT`、`ACTIVE_TABLE`、`MULTI_TEMP_GAUGE0`、`FORCE_VC_MODE`）通常沿用同项目既有电池值；量产前需按板端采样电阻、PCB 阻抗和实机放电数据微调 `FG_METER_RESISTANCE` 与满电电压。

## 4. 参考实现（本仓库 3800mAh 案例）

新增目录：`bat_setting/z316/qhpw_440v_3800mah/`
- `prop_z316_qhpw_440v_3800mah.dtsi`：CV 4400000、3.4V 关机、5 温度档、包含表与 dim2_ext。
- `table_z316_qhpw_440v_3800mah.dtsi`：5 × 100 行 3 列表，Cmax=3845mAh，来自 `104554-3800  ZCV曲线.xlsx`。

选择链新增分支：
```c
/* N316-JH-3800mAh (104554 cell, 4.40V/3800mAh); select via battery_define_prj.dtsi */
#elif defined(BATTERY_PACK_qhpw_440v_3800mah)

    #include "qhpw_440v_3800mah/prop_z316_qhpw_440v_3800mah.dtsi"
```
`battery_define_prj.dtsi` 保持原 `#define BATTERY_PACK_qhpw_440v_3000mah` 不变；需要切换时再改这一行。

## 5. 校验清单

1. 表文件：`battery0_profile_t{0..4}_num = <100>`、`_col = <3>`（或 `<4>`），每表 100 行，列数一致；OCV 单调不增，Q 从 0 递增到 `Cmax × 10`。
2. 预处理：
   ```bash
   cd alps/kernel-4.14/arch/arm64/boot/dts
   gcc -E -P -x assembler-with-cpp -I. mediatek/bat_setting/battery_select.dtsi
   ```
   默认宏与新增宏分别验证；`grep -c 'bat_gm30: battery'` 必须为 1，且 `battery0_profile_info` 与目标电池一致。
3. DTC 编译（如具备完整构建环境）：确认无 duplicate node / syntax error。
4. 实机验证：通过 `/proc/battery/dump_log`（`echo 102 > /proc/battery/dump_log`）查看 kernel table 与满电/关机点表现。

## 6. 常见坑

- **内阻单位**：Excel 的 `R(x1000)` 是 mΩ，dts 是 0.1 mΩ → 再乘 10；不要直接把 `R(battery)` 或 mΩ 数值写入。
- **温度顺序**：Excel 第一组通常是 50℃（T0）而非 -10℃，错配会导致低温电量跳变。
- **独立 `#if` 冲突**：`battery_select_z316.dtsi` 末尾有 `#else #error`，必须用 `#elif`。
- **重复节点**：同时定义两个 `BATTERY_PACK_xxx` 且使用独立 `#if` 会产生两个 `bat_gm30: battery`。
- **`BATTERY_PROP_CV` 与 JEITA**：`/* enable_sw_jeita; */` 未启用时，jeita CV 值不生效，满电电压由 `BATTERY_PROP_CV` 决定。
- **低温曲线截断**：0℃/-10℃ 放电容量小于 Cmax，若直接按 OCV 反查而不做末端补齐，满电附近 SOC 会异常。
