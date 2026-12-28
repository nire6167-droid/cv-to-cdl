# CV to Cdl v0.7.0

面向 Windows 的 CV 数据工具：读 Ivium `.ids`、辰华 CHI 及其它工作站导出的 TXT/CSV、Excel 表格，
预览、三层 CSV 导出、出版级图与 Cdl 计算。命令行（`ids2csv.py`）与 GUI（`app.py`）共用同一套解析和导出代码。

> v0.7.0：**改名为 CV to Cdl，并接住 Ivium 之外的数据**。
> 新增 `generic_io.py` 通用读取层：辰华 CHI 的 CV TXT（表头 `Potential/V, Current/A` 之类）、
> 逗号/分号/制表符/空格分隔的文本表、`.xlsx/.xls` 第一个工作表的第一段数值表，都能直接拖进来。
> 自动做的三件事：① 按表头或文件名识别单位（V/mV、A/mA/µA/nA）并统一到 V 与 A；
> ② 识别扫速（`Scan Rate (V/s): 0.02`、`20 mV/s`、`20mVs-1`、文件名里的 `_20mV_s`）；
> ③ 多圈连在一起导出的文件按电位折返点切圈（切完每圈点数与 Ivium 的块一致）。
> 认不出扫速就明确告警并不参与 Cdl；`.cor/.bin/.mpr/.dta` 等二进制原始文件会提示先导出 TXT。
> 打包产物固定改名：`CVtoCdl.exe` / `CVtoCdl_portable.exe` / `CVtoCdl_win64.zip`，此后不再随版本变。
> 导出的工作簿改名为 `Summary/CVtoCdl_Analysis.xlsx`。
>
> v0.6.1：修复关窗后进程残留（matplotlib TkAgg 画布在 `root.destroy()` 卡住事件循环，改为 `quit()` + 强制退出；
> `--windowed` 下 `sys.stdout/stderr` 为 `None` 导致 flush 抛异常弹框，改为逐流判空）；新增崩溃日志 `%TEMP%\CVtoCdl_error.log`。
>
> v0.5.9：**Cdl 拟合图与 CV 图同一套论文版式，且可在窗口内调**。窗口顶部新增：出版尺寸、比例（默认继承主窗口）、刻度数、
> 图例位置、图题、坐标范围（自动/手动 x/y）、显示逐圈点、显示网格、纵轴忽略极端坏圈。
> 预览按「同版式放大」渲染：只放大画布与全部磅值，比例、字号相对大小与出图完全一致，所以看到的就是要投出去的版式。
> 复制/另存会用同一套设置按 600 dpi 重绘出版图，画布严格等于 宽×比例（8.5 cm + 3:2 时与 CV 图同为 2007×1339 px，
> 拼版等宽等高）。图里的 "n points off-scale" 只在预览出现，出版图不印。拟合线统一深蓝 1.1 pt。
>
> v0.5.8：**电位校正到 RHE**。新增「电位校正」一行：参比电极下拉（Hg/HgO 1 M KOH 0.098 V、Hg/HgO 0.1 M 0.140 V、Ag/AgCl 3 M KCl 0.210 V、Ag/AgCl 饱和 KCl 0.197 V、SCE 0.241 V、Hg/Hg₂SO₄ 0.640 V、RHE 直读、自定义 E°）+ pH 输入，
> 按 E(RHE) = E_meas + E°(vs SHE) + 0.0592×pH 换算，界面实时显示实际叠加量；横轴标签自动变 `$E$ (V vs. RHE)`。
> 导出的 CSV 在原始 `E_meas_V` 之后**追加** `E_RHE_V` 列（原始列一律不改），Excel Readme 记录本次换算参数。
> CV 按你的要求**不做 iR 补偿**（未引入 Rs）。Cdl 图横轴是扫速，不受电位校正影响。
>
> v0.5.7：只保留**下/左**刻度（`xtick.top=False`、`ytick.right=False`），上/右边框仍闭合，刻度朝外。
>
> v0.5.6：刻度线改为**朝外**（`xtick/ytick.direction="out"`，四边皆出，图标仍是细实心边框），与常见期刊/汇报版式一致。
>
> v0.5.5：**图幅比例可选、画布严格一致**。新增「比例」下拉（1:1 / 4:3 / 3:2 / 0.72 / 16:9），
> CV 图、Cdl 图与 Excel 内嵌图共用同一比例；保存改为不裁剪（savefig.bbox="standard"），
> 8.5 cm + 4:3 恒为 2007×1505 px @600 dpi，两张图拼版天然等宽等高。数学字体从 STIX 换成
> Times New Roman（`mathtext.fontset="custom"`），$E_{\mathrm{meas}}$、$I$、$\Delta I/2$ 与正文 Times 完全同族。
>
> v0.5.4：**坐标自动适配数据**。横轴按实测数据范围取（两端各留 3% 余量，刻度用 1/2/2.5/5 的整齐步长），
> 不再出现大片空白；纵轴用 Tukey 远外点栅栏（Q1−3·IQR / Q3+3·IQR）只压制极端坏圈——正常离散一律不裁，
> 有被裁点时右下角标 "n points off-scale"；Cdl 窗口图例改英文（原来中文在 Times New Roman 里渲染成方框），
> 网格改为浅虚线。
>
> v0.5.3：应用图标换成 CV 循环图（`tools/make_icon.py` 用双电层基线 + 一对可逆峰合成，16–32 px 用无轴加粗版，≥48 px 用带坐标轴版），
> exe 文件图标与窗口/任务栏图标都已替换；打包加了 `--icon app.ico --add-data "app.ico;."`。
>
> v0.5.2：修掉打包版「另存 PDF/SVG/TIFF」时报 `No module named 'matplotlib.backends.backend_pdf'`——
> `savefig(format=...)` 的 backend 是运行时动态导入的，PyInstaller 静态分析看不到。现在三个 backend 在模块顶层显式导入，
> 打包命令也加了对应 `--hidden-import`；`--selftest` 会顺带验证 png/pdf/svg/tiff 四种格式都能写。
>
> v0.5.1：曲线与图例改为**按扫速从高到低**排列（50 → 40 → 30 → 20 → 10 mV/s）；导出的 `Ivium_CV_Analysis.xlsx`
> 新增 **Figures 页**，把 CV 叠图与 Cdl 拟合图直接嵌进 Excel（800 px 宽预览，原图仍在 `Figures/`）。
>
> v0.5.0：CV 图上**右键**即可「复制图像（论文格式，进 Word/PPT 直接粘贴）」「复制曲线数据（TSV 进 Excel/Origin）」
> 「另存为 PNG/PDF/SVG/TIFF」「导出当前曲线 CSV」。所有图统一出版风格：Times New Roman + STIX 数学字体、
> 刻度朝内、四边边框、图例无边框、纯白背景；导出宽度可选单栏 8.5 cm / 双栏 17.5 cm，位图 600 dpi，
> 同时给 PNG 与矢量 PDF。图内标题与文件名都在界面里可改。
>
> v0.4.1：Cdl 改为"逐圈取 ΔI → 每档取中位数 → 拟合"，并在 Cdl_Rates.csv / 工作簿 / Cdl 分析窗口里给出每档离散度、超 25% 的离群圈清单和非单调告警；ΔI 插值改为最近 4 点局部最小二乘，回折点改用实测电位判定。
>
> v0.4.0：支持从资源管理器直接拖拽 .ids 文件或文件夹进窗口（tkinterdnd2 / tkdnd 2.10.3，缺包时自动降级为按钮导入）。打包需加 `--collect-all tkinterdnd2`，否则 exe 里 tkdnd 动态库缺失。
>
> v0.3.1：修掉 IDS 首块 `LinearSweep`（3 列全 0、扫速 0.05 V/s）混入导出的问题——它曾占掉循环 1（文件名重复），并把 Cdl 的中点电位拉到 CV 窗口之外导致 Cdl 静默为空。现在导出、汇总、叠图和 Cdl 统一只取 CV 块，Cdl 中点改用各循环电位窗口的交集。

## 输出结构

```
Ivium_Analysis/
├── Per_Cycle/    <file>_Cycle_01.csv …   每循环一个纯数字表
├── Per_File/     <file>_All_Cycles.csv   一个文件所有循环纵向堆叠
├── Summary/
│   ├── CV_Summary.csv       每个循环一行（电位/电流极值、面积、解析状态）
│   ├── File_Summary.csv     每个源文件一行（软件版本、序列号、方法参数、SHA256）
│   ├── Cdl_Rates.csv        每档扫速一行：ΔI 均值、ΔI/2、该档单独算出的 Cdl
│   ├── Cdl_Points.csv       每个循环在中点电位的前扫/回扫电流与 ΔI
│   ├── Cdl_Fit.csv          ΔI/2 对扫速的线性拟合（斜率即 Cdl）
│   └── Ivium_CV_Analysis.xlsx  GUI 导出时额外生成（含 Cdl 计算页 + Figures 图片页）
└── Figures/      <图片名>.png / <图片名>.pdf   GUI 导出时生成，600 dpi + 矢量，图片名可改
```

工作簿里的 `Figures` 页会把 CV 叠图与 Cdl 拟合图直接嵌进 Excel（按 800 px 宽等比缩放，仅作预览；
原图仍是 `Figures/` 里的 600 dpi PNG 与矢量 PDF，投稿请用那两个文件）。

## 出版级图片与复制（v0.5.0）

- **右键预览图**（或点参数区的「复制图片 / 复制数据 / 另存为…」）：
  - 复制图像：按当前出版尺寸（默认单栏 8.5 cm）重绘 600 dpi 位图写入剪贴板（CF_DIB），Word/PPT 里直接 Ctrl+V；
  - 复制曲线数据：TSV，首行表头 `file / cycle / scan_rate_mV_s / E_V / current`，粘进 Excel 或 Origin 即成分列数据；
  - 另存为：PNG（600 dpi）、PDF（矢量）、SVG、TIFF，文件名与图内标题都可改。
- 样式已固定在 `apply_publication_style()`：Times New Roman + STIX 数学字体、刻度朝内、四边 spine、
  图例无框、`axes.unicode_minus=False`（负号用 ASCII，避免投稿系统乱码）。
- 尺寸：单栏 8.5 cm / 双栏 17.5 cm / 预览 16 cm，高度按 0.72 比例；字号按 8.5 cm 单栏排版定死
  （刻度 7.5 pt、轴标题 8.5 pt、图例 7 pt），插入 Word 后不要再缩放图片。
- 图例只在多条曲线循环号不同时才加 `(cyc N)`，同循环时只写扫速；**图例与画图顺序按扫速从高到低**（50 → 40 → 30 → 20 → 10 mV/s），
  与常规文献排版一致，单栏里图例也不容易压住数据。
- 导出时 `Figures/` 会同时给 `<图片名>.png/.pdf`（CV 叠图）与 `Cdl_Fit.png/.pdf`（Cdl 图），都是出版尺寸。
- Cdl 分析窗口同样支持右键复制 / 另存图片。

列定义（Per_Cycle / Per_File 一致）：

| 列 | 含义 |
| --- | --- |
| `point_index` | 循环内点序号，从 1 开始 |
| `E_set_V` | 原始第 1 列，设定电位（精确阶梯值） |
| `E_meas_V` | 原始第 3 列，实测电位 |
| `I_A` | 原始第 2 列，电流（安培），**永不覆盖** |
| `j_mA_cm2` | 仅在电极面积确认后追加，`I_A × 1000 / A` |

Per_Cycle 是纯数值表（无表头元数据），便于 Origin 直接导入绘图；元数据去 Summary 查。

## 列语义的依据

`sample_data` 三份 IviumSoft 4.1247 CV 文件中：

- 第 1 列严格等于 `E start + k × E step`（`E step=0.005`，无噪声）→ 设定电位；
- 第 3 列与第 1 列相差约 0.2 mV 且末位有抖动 → 实测电位；
- 第 2 列为 10⁻⁵ A 量级，且 `Interval=0.25 s`、`Scanrate=0.02`、5 mV/点 → 20 mV/s 自洽 → 电流（A）；
- 每循环 40 点 = 21 点上行 + 19 点下行，末点停在 −0.62 V 而非回到 −0.625 V（仪器点数上限所致），首尾不闭合属仪器行为，非解析错误。

IDS 内部没有列名字段（`Column`/`Ewe` 等字符串均不存在），列名信息存在关联的
`*.idf.sqlite`（`DbFileName` 指向）里，本工具不读取该数据库，因此上述映射以物理证据为准。

## 电极面积与归一化

- 面积只在文件首个方法块的 `BCcontrol.Area` / `BCcontrol.AreaUnit` 中出现一次，解析器把它传播给同文件的所有循环。
- `AreaUnit=1` 的语义按 cm² 处理，但 Ivium 手册未给出该枚举的独立定义，**必须在 IviumSoft 中
  `Data Options → Electrode → Area` 核验一次**。
- GUI 中勾选“面积与单位已确认”后才写 `j_mA_cm2` 与 `Cdl_F_per_cm2`；命令行用 `--area 2` 表达同一确认。
- 这是几何面积，不是多孔镍/镍网的真实微观表面积，两者不可混用。

## Cdl

\[ C_{dl} = \frac{\operatorname{slope}\left(\frac{\Delta I}{2},\ v\right)}{A},\qquad \Delta I = I_{forward} - I_{reverse} \]

- 取所有循环公共区间的中点电位（本样本 −0.575 V），分别在前扫/回扫支路线性插值；
- 先对同一扫速的多圈取平均，再以扫速 v（V/s）为横轴、`ΔI/2` 为纵轴做最小二乘；
- 输出 `Cdl_F`（F、µF）与面积归一化值，**归一化统一用 mF/cm²**（0.286 mF/cm² 比 286 µF/cm² 更不容易读错量级），
  同时保留 F/cm² 便于核对；
- **单档校核**：`Cdl_Rates.csv` 与工作簿 Cdl 页的第 8 列给出每档扫速单独算出的 Cdl。
  纯双电层行为下各档应基本一致；不一致就说明 ΔI/2–v 有非零截距（漏电、法拉第背景或 IR 效应）。
- 本样本：拟合 0.286 mF/cm²（572 µF，2 cm²），R² = 0.9991；单档 0.337 / 0.315 / 0.311 mF/cm²，
  截距 1.94 µA — 说明除了双电层还有约 2 µA 的非扫速相关电流，报 Cdl 时建议注明。

GUI 里点「Cdl 分析…」可直接看 Δj/2–v 散点与拟合线，并显示 µF / mF·cm⁻²；
导出的 `Ivium_CV_Analysis.xlsx` 里 Cdl 页包含参数、逐档表、拟合结果、单档校核说明和内置散点图。

## 命令行

```bat
python ids2csv.py sample_data -o Ivium_Analysis
python ids2csv.py D:\data\CV --area 2 -o Ivium_Analysis    :: 面积已确认 (cm2)
python ids2csv.py D:\data\CV --method any --no-cdl         :: 保留全部技术、跳过 Cdl
```

`--method cv`（默认）只导出 CyclicVoltammetry 块；`any` 保留全部（如 LinearSweep 占位块）。

## 从源码运行 / 打包

```bat
run_from_source_windows.bat     :: 建 .venv、装依赖、启动 GUI
build_windows.bat               :: 打包成 dist\IviumDataStudio\IviumDataStudio.exe
```

打包建议 Python 3.10/3.11（`requirements.txt` 里 matplotlib 3.8.4 没有 3.13 的 wheel）。

## 测试

```bat
python tests\test_parser.py        :: 31 块 → 30 循环、面积传播、截断文件必须报跳过
python tests\test_export.py        :: 列顺序、面积门控、Cdl 数值与 R²
python tests\test_dnd.py           :: 伪造拖拽事件走真实回调
python tests\test_export_image.py  :: Times New Roman、8.5/17.5 cm @600 dpi、剪贴板 CF_DIB、TSV 复制
```

## 已知限制

1. 解析器只对 IviumSoft 4.1247 的 CV 导出验证过；其他版本、其他技术（EIS、GCD、Tafel）未验证。
2. `.mpr`/`.idf`/CHI BIN 不支持；关联的 `*.idf.sqlite` 未读取。
3. 不做平滑、扣背景、异常点剔除或电位换算（如参比电极/RHE 校正）。
4. Excel 为逐单元格写入，十万行以上会明显变慢；大批量请用命令行 CSV（同样数据量下快一个量级）。
5. 解析仍在 GUI 主线程执行，几百个文件的批次会短暂假死。

## 许可

Apache License 2.0，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。版权 2026 nire6167-droid。可自由使用、修改与再分发（含商用），需保留协议与署名声明并标注修改；协议含专利授权与免责条款。
