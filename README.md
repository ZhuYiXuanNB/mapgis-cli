<div align="center">

# 🗺️ mapgis-cli

**MAPGIS 6.7 文件工具链 —— 读写系统库 / 点线面 / 工程，不启动 MAPGIS 直接出图。**

<p>
  <a href="README.md"><img src="https://img.shields.io/badge/Language-%E4%B8%AD%E6%96%87-16a34a?style=flat-square" alt="中文"></a>
  <a href="README.en.md"><img src="https://img.shields.io/badge/Language-English-0f172a?style=flat-square" alt="English"></a>
  <a href="https://github.com/ZhuYiXuanNB/mapgis-cli/releases"><img src="https://img.shields.io/badge/Release-v0.1.0-2563eb?style=flat-square" alt="Release"></a>
  <a href="tests/test_cli.py"><img src="https://img.shields.io/badge/Tests-CLI%20selftest-10b981?style=flat-square" alt="CLI 自检"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="License"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/Python-3.9%2B-3776ab?style=flat-square" alt="Python"></a>
  <img src="https://img.shields.io/badge/Platform-Windows-7c3aed?style=flat-square" alt="Windows">
</p>

<p>
  <a href="#-快速开始">快速开始</a> ·
  <a href="#-能做什么">能做什么</a> ·
  <a href="#-工作原理">工作原理</a> ·
  <a href="#-已知限制">限制</a>
</p>

<br />

<img src="assets/showcase.jpg" alt="mapgis-cli 离线渲染效果（线稿）" width="78%" />

<sub>上图：芙莉莲线稿（DXF → .WL → 渲染）—— 红色斜线是区的填充图案，细线是线型绘制，整张图由 mapgis-cli 离线渲染，全程没有启动 MAPGIS。</sub>

</div>

---

## ✨ 为什么做这个

MAPGIS 6.7 老、慢、易崩，但它的**地质图风格**和**交付格式**（.MPJ + 点线面）仍被行业接受。
所以这个工具只做一件事：

> **把 MAPGIS 的文件解出来，在外面算、在外面渲染，同时还能交付 MAPGIS 能继续编辑的工程。**

- 🔌 **离线出图**：使用 Python、NumPy 和 Pillow。安装时会自动安装 Python 依赖；
- 🎯 **风格保真**：颜色号、线型、图案、注记都按系统库语义解析，不是"近似插值"；
- 🔁 **双向兼容**：读得进 .MPJ/.WT/.WL/.WP，也写得出能被 MAPGIS 打开的文件。

## 🚀 快速开始

~~~powershell
git clone https://github.com/ZhuYiXuanNB/mapgis-cli.git
cd mapgis-cli
powershell -ExecutionPolicy Bypass -File install.ps1
~~~

安装脚本会安装 `mapgis` 和 `mapgis-render`，设置用户环境变量 `MAPGIS_AUTO_HOME`，并运行自检。安装后可用 `mapgis selftest` 复测。实际执行项数取决于本机的样例文件和 MAPGIS 系统库。

在 Windows 和 MAPGIS 6.7 测试机上，[修复版本 9178c27](https://github.com/ZhuYiXuanNB/mapgis-cli/commit/9178c27) 通过了 45 项自检，包括正向和反向弧段拼接成区边界的回归用例。另用钨元素工程验证了离线 PNG、JPEG 和场景 JSON 导出，以及原生工程打开、窗口截图、300 DPI RGB 和 120 DPI CMYK JPEG 导出。

~~~powershell
# 1) 看系统库
mapgis lib info C:\\mapgis67\\Slib\\Pcolor.lib

# 2) 三个图层拼成工程（页面自动算）
mapgis proj make --layers 点.WT 线.WL 面.WP --out 工程.mpj

# 3) 不启动 MAPGIS，直接出图
mapgis render mpj --mpj 工程.mpj --out 工程.png --dpi 300

# 4) 只有点线面也能直接出图
mapgis-render 点.WT 线.WL 面.WP -o 出图.jpg

# 5) 交给甲方：走 MAPGIS 输出子系统（本机需装 6.7）
mapgis export jpeg --mpj 工程.mpj --cmyk
~~~

## 🔬 工作原理

~~~text
   .MPJ / .WT / .WL / .WP
            │
            ▼
   model.py    字节 → Scene（页面 + 区/线/点/注记，颜色/图案/符号已解析成形状）
            │
            ▼
   paint.py    Scene + dpi → 图像（纯几何：填色、图案平铺、虚线、符号、文字）
            │
            ▼
      PNG / JPEG
~~~

`paint.py` 不碰文件、不碰平台 API —— 换一个渲染后端（Dart / Kotlin / WASM）只需要重写这一层。

## 🧰 命令一览

| 能力 | 命令 | 需要 MAPGIS？ |
|---|---|:---:|
| 系统库（颜色/子图/线型/图案） | `mapgis lib info` / `lib colors` | ❌ |
| 读点线面（含图案填充、文字注记） | `mapgis wl read` / `wp read` | ❌ |
| 写点线面 | `mapgis wl write` / `wp write` | ❌ |
| 生成工程 .MPJ | `mapgis proj make` | ❌ |
| 读写工程记录 | `mapgis proj info` / `mapgis proj write` | ❌ |
| **离线出图** → PNG/JPEG | `mapgis render mpj` / `mapgis-render` | ❌ |
| 原生出图（RGB / CMYK） | `mapgis export jpeg` | ✅ |
| 写操作对账 | `mapgis ledger verify` | ❌ |

全部命令支持 `--json`，退出码 `0` 成功 / `2` 参数错 / `3` 异常 / `4` 动作失败。

## ⚠️ 已知限制

- 图案的号码语义、单元边长与平铺相位已与原生对齐，剩余差异是线的亚像素抗锯齿（图案区平均 3.8/255）；
- 注记字号/锚点已按字高 2–6 mm 标定，中文宋体、ASCII 衬线体（对应 cnfont/enfont）分别渲染；剩余是笔画粗细与字形细节差异；
- 第二颜色（`aux & 0x20`）已读取并用于虚线段交替着色，但还不是原生的双色线型复合；
- `mapgis export jpeg` / `module *` 需要 Windows + PowerShell + 已授权的 MAPGIS 6.7（离线出图不需要）；
- 原生导出将 JPEG 写到工程所在目录。已有同名 JPEG 时会报错，避免覆盖；
- GUI 动作已单实例串行（`work/gui.lock`），并发调用快速失败并返回 `gui_busy`。

<sub>English: [README.en.md](README.en.md) · [docs/cli.en.md](docs/cli.en.md)</sub>

## 📄 许可

MIT，见 [LICENSE](LICENSE)；来源与商标说明见 [NOTICE](NOTICE)。

> 本项目不包含 MAPGIS 软件、DLL 或系统库数据；使用前请自备合法授权的 MAPGIS 6.7。
