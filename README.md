# mapgis-cli

把 MAPGIS 6.7 的文件**在外面**读、算、渲染：不启动 MAPGIS 也能出图，同时产出 MAPGIS 可以打开继续编辑的工程与点线面文件。

- 老 MAPGIS 慢、容易崩、要解密狗；但它的地质图风格和交付格式（.MPJ + 点线面）被行业接受。
- 这个工具的思路：**文件解出来 → 在外面算、在外面渲染 → 交付原生工程**。

## 能做什么

| 能力 | 命令 |
|---|---|
| 读系统库（颜色/子图/线型/图案） | `mapgis lib info` / `mapgis lib colors` |
| 读写点线面（含图案填充、文字注记） | `mapgis wl read` / `mapgis wp read` / `mapgis wp write` |
| 生成工程（自动页面范围） | `mapgis proj make` |
| **离线出图**（不需要 MAPGIS） | `mapgis render mpj` / `mapgis-render` |
| 原生出图（走输出子系统，RGB/CMYK） | `mapgis export jpeg` |
| 写操作对账 | `mapgis ledger show` / `mapgis ledger verify` |

## 安装

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

装 `mapgis` 与 `mapgis-render` 两个命令，写入 `MAPGIS_AUTO_HOME`，跑一遍自检。

## 快速开始

```powershell
# 看颜色库
mapgis lib info C:\mapgis67\Slib\Pcolor.lib

# 三个图层 -> 一个工程（页面自动算）
mapgis proj make --layers 点.WT 线.WL 面.WP --out 工程.mpj

# 不启动 MAPGIS 直接出图（300dpi）
mapgis render mpj --mpj 工程.mpj --out 工程.png --dpi 300

# 只有点线面也能直接出图
mapgis-render 点.WT 线.WL 面.WP -o 出图.jpg

# 交给甲方：走 MAPGIS 输出子系统（需要本机装 6.7）
mapgis export jpeg --mpj 工程.mpj --cmyk
```

## 与 MAPGIS 的关系

- 本仓库**不包含** MAPGIS 软件、DLL 或系统库数据；使用者需自备正版 MAPGIS 6.7。
- 交付的 `.MPJ` / `.WT` / `.WL` / `.WP` 可以继续在 MAPGIS 里打开、编辑。
- 离线渲染读的是**本机**的 `Pcolor.lib`：颜色号 -> RGB 按用户自己的系统库解析，
  所以不同机器颜色一致（详见 `docs/cli.md` 的「颜色库」一节）。

## 目录

    src/mapgis_auto/     命令行 + 出图引擎（model / paint / raster / vector / slib / colors）
    scripts/render_wl.py 线文件渲染（被 mapgis wl render 使用）
    tests/test_cli.py    46 项自检（不依赖 MAPGIS）
    docs/cli.md          命令表、JSON 契约、颜色库、已知限制
    docs/binary-format.md 文件格式说明（使用级）

## 已知限制

- 图案的平铺尺度/相位与原生还有细微差异；
- 注记（文字）的字体粗细、中文宽度系数未完全标定；
- 线型第二颜色（ltype|0x20）未使用；
- GUI 驱动（launch/export）依赖 Windows + 已授权的 MAPGIS 6.7。

## 许可

MIT，见 `LICENSE`；来源与商标说明见 `NOTICE`。
