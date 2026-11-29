# mapgis-automation

让 AI / 脚本操作 **MAPGIS 6.7** 桌面端的实验性工具集与路线图。

MAPGIS 6.7 没有命令行、没有可用的 COM 接口，所有操作都得点菜单、填对话框。
本项目把这类操作沉淀成可复用的驱动脚本，并朝 **MCP server**（让模型直接调用 `open_grid` / `set_levels` / `export_jpeg` 这类语义工具）演进。

> 状态：实验性。已在 Windows 10 + MAPGIS 6.7 上跑通"网格化 → 等值线 → 白底分级配色 → 图层保存 → 工程输出 → 300 dpi JPEG"全流程，并用它批量出过 6 张地球化学异常图。

## 接手自检（第一步）

```powershell
powershell -ExecutionPolicy Bypass -File scripts\preflight.ps1
```

一次完成四件事，结果写 `work/preflight.json`：

| 检查 | 行为 |
|---|---|
| MAPGIS 安装 | 环境变量 / 注册表 / 磁盘浅扫，定位 `mdiedit6x.exe` |
| 加密狗服务 | `DogServer67` 没跑就扫描磁盘找到并启动 |
| 工作目录 | 默认 `C:\ws`；检查长度、非 ASCII、空格、可写 |
| 颜色映射 | 重新读 `Pcolor.lib` 生成 CMYK↔颜色号 映射（可能被用户改过） |
| 屏幕 | 提示 LockApp 锁定状态（锁屏时键鼠注入无效） |

## 技能地图（先按任务选技能）

| 任务 | 技能 | 说明 |
|---|---|---|
| 生成/改 .WT .WL .WP、挂属性、属性→注记、格网线 | [`skills/vector-io`](skills/vector-io/SKILL.md) | **纯 Python，不启动 MAPGIS**；先跑它的 demo_selftest |
| 网格化、等值线、异常分带、工程出图 | [`skills/geochemical-anomaly`](skills/geochemical-anomaly/SKILL.md) | 混合：文件级备数据 + 界面级出图 |
| 点菜单/填对话框/截图核对 | 根 [`SKILL.md`](SKILL.md) | Win32 消息驱动，兜底路线 |
| 改颜色库、读子图/线型/图案库 | [`skills/system-libs`](skills/system-libs/SKILL.md) | **纯 Python**，直接读写 `C:\mapgis67\Slib`（用副本） |

> 判定口诀：**能自己算出结果 → 文件级；必须让 MAPGIS 算 → 界面级。**

## 里面有什么

| 路径 | 内容 |
|---|---|
| `SKILL.md` | 给 AI agent 用的技能说明（何时用、三个基本动作、三个坑、动作语法） |
| `scripts/preflight.ps1` | **接手自检**：找 MAPGIS、拉起 DogServer、校验工作目录、重建颜色映射 |
| `scripts/launch.ps1` | **无鼠标启动模块**：`-Module edit/output/anly/conv/section` + `-Open 文件` |
| `scripts/drv.ps1` | 通用驱动：按进程名定位，`-Steps` 分号串联动作 |
| `scripts/render_wl.py` | **.WL → PNG**（离线，用系统库颜色/线型/线宽，无需 MAPGIS） |
| `scripts/restyle_wl.py` | 按规则批量改 .WL 的颜色/线型/线宽/图层，几何不动 |
| `scripts/screenshot.ps1` | 按标题截窗口（PrintWindow，不抢焦点），自动化验证用 |
| `scripts/backup.ps1` | **本机备份**：git bundle + work/ 自产资料打包（跳过 Ghidra/JDK 等可重下工具） |
| `scripts/export_jpeg.ps1` | **无鼠标导出 JPEG**：.MPJ → 光栅输出 → 生成JPEG图像（分辨率用默认 300） |
| `scripts/make_mpj.py` | **生成 .MPJ 工程**：用真实工程当模板替换图层路径（.WP 已全流程验证） |
| `docs/win32-notes.md` | 窗口 / 控件 id / 菜单命令 id 速查（实测） |
| `docs/menu-ids.md` | 编辑子系统**完整菜单命令 id 表**（245 项，纯消息触发菜单用） |
| `docs/binary-format.md` | `.WT` / `.WL` / `.WP` 二进制结构实测（点 93 字节、线 57 字节、符号尺寸字段），以及"手工拼装文件为何一律不被识别" |
| `docs/roadmap.md` | 从脚本到 MCP 的分阶段路线 |
| `docs/verification.md` | **验收记录**：手工生成的 .WT 在 MAPGIS 6.7 里实际显示（含截图） |
| `docs/syslib/` | **系统库手册**：颜色库/Pcolor 结构、子图·线型·图案库容器、字典文件 |
| `docs/dwg-to-mapgis.md` | **DWG/DXF → MAPGIS**：LibreDWG 转 DXF、`dxf_to_wl.py` 写 .WL 的完整流程 |
| `docs/demo-frieren.md` | **用解析结果操作真实图**：不开 MAPGIS 出图、批量改线型/颜色/线宽再回写 |
| `docs/reverse-engineering.md` | 进一步逆向需要哪类工具（32 位调试器/反汇编/PE），以及明确不需要的类别 |
| `skills/vector-io/` | **点线面文件读写技能**：.WT/.WL/.WP 结构、属性表增改、属性→注记 |


## 配套技能：system-libs（系统库）

仓库 `skills/system-libs/` 解出了 MAPGIS 的系统库：

- **颜色库 `Pcolor.lib`**：124 B 头 + n×32 B，记录 4 字节 = **K,C,M,Y**（0..255）；
  1 号黑、2 号青、3 号品红、4 号黄……已用 MAPGIS 自带的「系统库 → 输出色表」逐色校验 **1549/1549**；
- 子图库/线型库/图案库的"偏移索引 + 记录"容器（条数含哨兵、36 B/54 B 填充块）；
- 颜色号就是点线面文件里存的号，换库（Slib / Slib5000 / SuvSlib）后高编号会对不上。

用户向说明见 [`docs/syslib/README.md`](docs/syslib/README.md)，字节级见
[`skills/system-libs/reference/format.md`](skills/system-libs/reference/format.md)。

```bash
python skills/system-libs/scripts/pcolor_dump.py --slib C:\mapgis67\Slib --out colors.csv
python skills/system-libs/scripts/demo_selftest.py --slib C:\mapgis67\Slib --color-table 色表.WT
```

## 配套技能：geochemical-anomaly

仓库 `skills/geochemical-anomaly/` 下是同源的**化探全流程手册**（MAPGIS 6.7）：
数据准备 → 网格化 → 等值线分带 → 图层 → 工程出图 → 综合异常图 → 区文件整理 → 点对区统计，
含界面布局、工具位置、命令 ID、21 条实测坑。

| 文件 | 内容 |
|---|---|
| `SKILL.md` | 全流程手册（9 步 + 各步骤要点） |
| `interface-map.md` | 窗口结构 / 各子系统菜单树 / 对话框控件 ID / 右键菜单 |
| `pitfalls.md` | 21 条实测坑与解法 |
| `grid_filter.py` | 网格中值滤波 + 剔除小斑块，输出 MAPGIS 可读 `.GRD` |

## 配套技能：vector-io（不点界面，直接改文件）

仓库 `skills/vector-io/` 是**纯 Python 的矢量文件读写技能**，绕开 GUI：

| 文件 | 内容 |
|---|---|
| `SKILL.md` | 何时用、三条铁律、字段表、6 个配方、校验清单 |
| `reference/format.md` | 字节级结构（点/线/面/属性/注记文本池） |
| `reference/pitfalls.md` | 10 条实测坑 |
| `scripts/mapgis_wl.py` | `read_wl/write_wl/read_wt/write_wt/read_wt_attrs/write_wt_annot/read_wt_annot` |
| `scripts/wt_attrs.py` | 属性导出 CSV / 按条件就地改值 |
| `scripts/set_symbol.py` | 批量改子图号（不动其它字节） |
| `scripts/demo_selftest.py` | 5 项断言的端到端自检（无需 MAPGIS） |

```bash
python skills/vector-io/scripts/demo_selftest.py out/
python skills/vector-io/scripts/wt_attrs.py dump --wt pts.WT --out attrs.csv
```

这条路是路线图第 5 步（"绕开 GUI：直接读 .WT/.WL/.WP"）的落地：生成点位图、挂属性、
把属性写成注记（点号 / 大格编号）、生成格网线，全部不需要开 MAPGIS；
只有最终**目视确认**和内部算法（网格化/等值线/空间分析）才回到桌面端。



> 一页看懂全部成果：[docs/status.md](docs/status.md)（能力矩阵 / 验证数据 / 已知局限 / 提交时间线）



## 一键安装

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

做三件事：装 `mapgis` / `mapgis-render` 两个命令、写入 `MAPGIS_AUTO_HOME`、跑自检。
装完直接：`mapgis-render 工程.mpj -o 出图.png --dpi 300`。

## 命令行（mapgis）

统一入口，`pip install -e .` 后可用；也可以在仓库里直接用：

```
set PYTHONPATH=src
python -m mapgis_auto.cli --json lib info work\slib\Slib\Pcolor.lib
```

| 命令 | 作用 |
|---|---|
| `mapgis lib info <库>` | 颜色库/线型库/图案库/子图库概况 |
| `mapgis lib colors <Pcolor.lib>` | 逐条导出 CMYK 与朴素 RGB |
| `mapgis wl read <file.WL>` | 线文件概况 |
| `mapgis wp read <file.WP>` | 区文件概况（含图案号） |
| `mapgis wp write --rings r.json --out x.WP` | 写区文件（颜色/图层/图案/间距） |
| `mapgis wl render x.WL --out x.png` | 离线渲染线文件成 PNG（含线型） |
| `mapgis proj make --layers ... --out x.mpj` | 生成工程（自动算页面） |
| `mapgis export jpeg --mpj x.mpj [--cmyk]` | 输出子系统导出 JPEG |
| `mapgis render mpj --mpj x.mpj --out x.jpg` | **离线**栅格化（不启动 MAPGIS，与输出差 0.28/255） |
| `mapgis-render x.mpj -o x.png` | 独立出图命令（也可直接给 .WT/.WL/.WP） |
| `mapgis module launch/screenshot` | 启动模块、按标题截图 |

全部支持 `--json`；`mapgis call --arguments args.json` 是单入口调用（与将来的 MCP 工具同构），`mapgis selftest` 跑冒烟测试。详见 [docs/cli.md](docs/cli.md) 与 [docs/reference-projects.md](docs/reference-projects.md)（架构参考）。

## 快速开始


```powershell
# 列出目标进程的可见窗口
.\scripts\drv.ps1 -Proc W60_DTM -Steps "wins"

# 发菜单命令（平面等值线图绘制）
.\scripts\drv.ps1 -Proc W60_DTM -Steps "cmd:32946;sleep:3500;wins"

# 填对话框、点确定、截图核对
.\scripts\drv.ps1 -Proc mdiedit6x -Steps "findtitle:设置输出位图的分辨率;setedit:1005=300;postbtn:1;sleep:45000"

# 输出模式生成 JPEG
.\scripts\drv.ps1 -Proc mdiedit6x -Steps "bring;cmd:32982;sleep:5000;wins"
```

动作一览：

```
wins | dlg | findtitle:<子串> | use:<hwnd> | cmd:<id> | dlgcmd:<id>
click:x,y | rclick:x,y | dclick:x,y（相对对话框）
set:<id>=<文本> | setedit:<id>=<文本> | btn:<id> | postbtn:<id>
combo:<id> | comboi:<id>,<序号> | chk:<id> | listitems:<id>
rgb（色盘颜色号 + RGB） | colnum | shot:<png> | shotmain:<png>
keys:<SendKeys> | probe:x,y | sleep:<ms>
```

## 三个必须知道的坑

1. **隐藏模态框**：`错误警告（MapGis多用户服务器工作不正常）` 的 `IsWindowVisible=false`，但会吞掉后续所有命令，表现为"点了没反应"。要先枚举不可见窗口并点掉它。
2. **坐标漂移**：VB6 自绘弹窗（`#32768`）每次打开位置/滚动位置都不同，固定坐标必然出错。用 `GetMenuItemRect` / 控件 `GetWindowRect` 实时换算，操作后读回校验。
3. **误伤数据**：点击落到错误控件会改坏参数（例如把等值线层值 `126.49` 改成 `60`）。每次点击前确认窗口标题，点击后截图核对。

## 路线图（摘要）

1. 脚本化（当前）：Win32 消息 + 键鼠注入
2. 抽象层：把动作封装为模块 / Python `ctypes` 库
3. **MCP server**：暴露 `open_grid`、`set_levels`、`set_band_colors`、`save_layers`、`export_jpeg`、`screenshot`
4. 稳定化：模板匹配 / OCR 替代固定坐标，状态机 + 重试
5. 绕开 GUI：直接读 `.GRD` / `.WT/.WL/.WP`，或用 MX 二次开发接口
6. 终局：MAPGIS 只做网格化，成图交给 GDAL / QGIS / Matplotlib

详见 [`docs/roadmap.md`](docs/roadmap.md)。

## 环境

- Windows 10/11，MAPGIS 6.7（`C:\mapgis67\program\`）
- 加密狗服务 `DogServer67.exe` 需先启动
- 运行期间**屏幕必须解锁**（`LockApp` 存在时键鼠注入无效）

## License

MIT


## 浏览器 / 手机预览器

~~~powershell
mapgis scene export --mpj 工程.mpj --out 工程.json --gzip
python -m http.server 8766
# 打开 http://127.0.0.1:8766/viewer/index.html?scene=工程.json
~~~

`viewer/index.html` 是单文件零依赖的 Canvas 渲染器（约 10 KB），手机上双指缩放、拖动平移，
详见 docs/viewer.md。
