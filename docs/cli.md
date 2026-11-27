# 命令行 mapgis（v0.1）

统一入口，底层复用 skills 下的实现（slib.py / mapgis_wl.py）与 scripts 下的 PowerShell 脚本（launch / screenshot / export_jpeg）。

## 安装与运行

仓库内直接跑（无需安装）：

    set PYTHONPATH=src
    python -m mapgis_auto.cli --json lib info work\slib\Slib\Pcolor.lib

装成命令：

    pip install -e .
    mapgis lib info C:\mapgis67\Slib\Pcolor.lib

## 命令树

    mapgis [--json] lib info <lib> [--kind pcolor|colorlib|linesty|fillgrph|subgraph]
    mapgis [--json] lib colors <Pcolor.lib> [--limit N] [--numbers 1,2,3,9]
    mapgis [--json] wl read <file.WL> [--limit N]
    mapgis [--json] wp read <file.WP>
    mapgis [--json] proj make --layers a.WT b.WL c.WP --out x.mpj [--dir D] [--page x0,y0,x1,y1] [--margin 10]
    mapgis [--json] export jpeg --mpj x.mpj [--dpi N] [--cmyk]
    mapgis [--json] module launch --module edit|output|dtm|anly|conv|section|att [--open file] [--force]
    mapgis [--json] module screenshot --title "MAPGIS 编辑子系统" --out shot.png

## 输出契约

- 加 --json（可放任意位置）或设 MAPGIS_JSON=1：输出一个 JSON 对象到 stdout；
- 设 MAPGIS_COMPACT=1 输出单行紧凑 JSON；
- 不带 --json 时按 key/value 逐行打印；
- 退出码：0 成功，2 参数错误，3 运行异常（JSON 里 ok=false + error/message），4 动作失败（ok=false）。

## 例子

    # 系统库概况
    mapgis lib info C:\mapgis67\Slib\Pcolor.lib

    # 颜色 2/3/9 的 CMYK 与朴素 RGB
    mapgis lib colors C:\mapgis67\Slib\Slib\Pcolor.lib --numbers 2,3,9

    # 三个图层拼一个工程，页面按图层范围自动给
    mapgis proj make --layers pts.WT lines.WL area.WP --out work\out\demo.mpj --dir work\out

    # 导出 300dpi JPEG（输出子系统，无需鼠标）
    mapgis export jpeg --mpj work\out\demo.mpj

    # 导出 CMYK JPEG
    mapgis export jpeg --mpj work\out\demo.mpj --cmyk

    # 打开文件并截图
    mapgis module launch --module edit --open docs\samples\linetype\lt6.WL --force
    mapgis module screenshot --title "MAPGIS 编辑子系统" --out work\shot.png

## 与旧脚本的关系

| 旧入口 | 现在 |
|---|---|
| scripts/make_mpj.py | scripts/make_mpj.py 变成兼容壳，实现在 src/mapgis_auto/proj.py |
| scripts/export_jpeg.ps1 | 仍可单独用；mapgis export jpeg 是它的 JSON 封装 |
| scripts/launch.ps1 / screenshot.ps1 | 同上，由 mapgis module 封装 |
| skills/*/scripts/*.py | 仍是实现本体，CLI 只是调用方 |

## 测试

    python tests\test_cli.py        # 17 项，纯 Python，不启动 MAPGIS

## 已知限制

- GUI 动作（launch / screenshot / export）依赖 PowerShell 5.1 与 Windows；
- 同一时刻只能有一个 MAPGIS 实例被驱动，尚未加全局锁（下一步：会话层）；
- 编辑子系统未运行时 launch 打开文件会失败，需要先启动再打开（与旧脚本行为一致）。

## 单入口调用（与将来的 MCP 工具同构）

```powershell
mapgis call --list                                  # 看有哪些工具、参数名
mapgis call --arguments args.json                   # 按文件调用
```

args.json 形如：

```json
{ "tool": "lib.info", "arguments": { "path": "C:/mapgis67/Slib/Pcolor.lib" } }
```

工具名就是命令的 group.cmd（lib.info / lib.colors / wl.read / wp.read / proj.make / export.jpeg /
module.launch / module.screenshot），arguments 的键与命令行长选项同名。
这样将来写 MCP server 时，工具签名和 CLI 完全一致，不用维护第二套解析。

注意：PowerShell 5.1 会把 `--json-args '{"a":1}'` 里的双引号吃掉，建议用 `--arguments 文件`。

## 自检

```powershell
mapgis selftest --json
# { "ok": true, "exitCode": 0, "summary": "通过 17 项，失败 0 项", ... }
```

## 设计参考

架构上参考了 [Nolanlaw/mapgis-local-agent](https://github.com/Nolanlaw/mapgis-local-agent)
（同一套工具层、MCP 与 CLI 双入口、请求账本、私有进程），对照见
[docs/reference-projects.md](reference-projects.md)。

## 写操作账本（prepare / apply）

设计参考 [Nolanlaw/mapgis-local-agent](https://github.com/Nolanlaw/mapgis-local-agent) 的请求账本：
写操作先记计划、再执行、完成后记输出哈希；中断后先对账，不盲目重做。

```powershell
mapgis proj make --layers a.WL --out x.mpj --dry-run   # 只算计划，不写盘
mapgis ledger show --limit 5                          # 最近的操作
mapgis ledger verify                                  # 对账：输出还在？哈希一致？
mapgis ledger path                                    # 账本文件位置
```

账本默认写在 `<仓库>/work/ledger.jsonl`（work/ 不进版本库），可用环境变量 `MAPGIS_LEDGER` 换位置。
每行一条 JSON：

```json
{"id":"20261127T121029-61f66a","ts":"2026-11-27T12:10:29+0800","op":"proj.make",
 "status":"applied","args":{...},"inputs":[{"path":"a.WL","bytes":2699,"sha256":"..."}],
 "outputs":[{"path":"x.mpj","bytes":1977,"sha256":"..."}]}
```

状态：`dry-run`（只看计划）/ `planned`（已落计划，开始写）/ `applied`（写完，带输出哈希）/ `failed`。
`ledger verify` 发现输出丢失或哈希不一致时返回 `ok:false` 并给出原因（`missing` / `sha256_mismatch`），
退出码 4。

## 环境自愈：加密狗服务

MAPGIS 6.7 连不上 DogServer67 时会弹「请选择网络卡(狗)所在的计算机名或IP地址」，
之后导出全是 0 字节文件。`mapgis export jpeg` 在导出前会检查该进程：

1. 已在运行 → 直接导出（返回 `dogServer.running=true`）；
2. 不在 → 依次尝试 `MAPGIS_DOGSERVER` 环境变量、`C:\mapgis67\DogServer67.exe`、
   `C:\mapgis67\program\DogServer67.exe`、`work/preflight.json` 里记录的路径、
   最后在 `D:\programfiles` 与 `C:\mapgis67` 浅层搜索，找到就启动。

实测：手动杀掉狗服务后直接跑 `mapgis export jpeg`，返回里 `dogServer.started=true`，
导出 157995 字节正常。

## 写区文件：wp write

环列表用 JSON 描述，支持纯色与图案填充：

```json
{ "rings": [[[100,100],[300,100],[300,250],[100,250]],
            [[400,100],[600,100],[600,250],[400,250]]],
  "colors": [6, 5], "patterns": [6, 0], "spacing": 25 }
```

```powershell
mapgis wp write --rings rings.json --out out.WP --dry-run     # 只算计划
mapgis wp write --rings rings.json --out out.WP               # 实际写
mapgis wp write --rings rings.json --out out.WP --colors 6,5 --patterns 6,0 --spacing 25
```

- `colors` / `layers` / `patterns` 可写在 JSON 里，也可用命令行（标量或逗号分隔）；
- `--template` 指定模板 .WP（默认 `work/colorout/色表.WP`），头与固定段从模板克隆；
- 图案号见 `lib info Fillgrph.lib`；`0` = 纯色；
- 写盘前后都进账本（`planned` / `applied` / `failed`）。

## 离线渲染：wl render

```powershell
mapgis wl render x.WL --out x.png --width 1800            # 带线型（默认）
mapgis wl render x.WL --out x.png --no-linetype           # 全实线
mapgis wl render x.WL --out x.png --color 6               # 强制颜色号
```

线型按定案规则绘制：线型号 N → 记录 N-1、平铺周期 1.0、再乘记录里的 X 系数。
颜色走 Pcolor（CMYK→朴素 RGB），线宽用记录毫米值。

> 近似之处：梳状/圆点这类由"线段+圆点"组合的线型，只按亮/暗区间近似，
> 不逐个画圆点和垂直线段；需要精确对照时用输出子系统导出 JPEG
> （见 [docs/samples/linetype](samples/linetype/README.md)）。

## 离线出图：render mpj（不启动 MAPGIS）

解析 .MPJ 直接栅格化成 PNG/JPEG：区（填充+图案）、线（线型+线宽）、点（子图符号），
不需要 MAPGIS、不需要加密狗、不抢桌面。

```powershell
mapgis render mpj --mpj work\x.mpj --out work\x.png            # 默认 300dpi
mapgis render mpj --mpj work\x.mpj --out work\x.jpg --dpi 600
mapgis render mpj --mpj work\x.mpj --out work\x.png --dry-run  # 只算计划
```

页面范围取 .MPJ 头 @778（mm），像素 = 页面 × dpi / 25.4；颜色走 Pcolor 朴素 CMYK→RGB；
图案按 @15 的间距平铺（图案线用略暗的区色，发丝线）；线型按"线型号 N → 记录 N-1、周期 1.0、乘 X 系数"。

实测（区填充+图案 6 的工程，300dpi 7204×3070）与输出子系统导出对比：
**平均绝对差 0.28/255，差异>40 的像素占 0.21%**。

![离线渲染 vs MAPGIS 输出](img/mpj_offline_vs_mapgis.png)

> 已知近似：图案的相位（从哪开始铺）尚未对齐；梳状/圆点类线型按亮暗区间近似；
> 注记点（文字）暂未绘制。需要"以 MAPGIS 为准"的最终版时仍用 `export jpeg`。

## 独立出图：mapgis-render

不依赖 MAPGIS 的独立命令，输入 **.MPJ 或裸的 .WT/.WL/.WP**，直接出 PNG/JPEG：

```powershell
pip install -e .
mapgis-render 工程.mpj -o 出图.png --dpi 300
mapgis-render 区.WP -o 区.png --dpi 150
mapgis-render 点.WT 线.WL 区.WP -o 合成.jpg --page 0,0,400,300
```

- 给裸图层时会临时合成一个工程（页面按数据范围 + `--margin`，默认 10mm）；
- 输出按扩展名决定格式（.png / .jpg），走账本；
- 等价于 `mapgis render mpj`，但不需要 Python 包外的任何依赖。

### 分层（为移植准备）

| 文件 | 职责 |
|---|---|
| `model.py` | 字节 → Scene（页面、区域、线、点；颜色/图案/符号已解析成形状） |
| `paint.py` | Scene + dpi → PIL.Image（纯几何，无 I/O、无平台 API） |
| `raster.py` | 编排：读文件 → model → paint → 落盘 + 记账 |

手机端（Flutter/WASM）只需按 `model.Scene` 的数据结构重写 `paint.py`。


## 颜色库：不同机器改过 Pcolor 怎么办

问题：矢量文件里存的是**颜色号**（Pcolor.lib 的下标），不是 RGB。
不同机器上的 Pcolor.lib 可能被用户改过（加色标、改基色），
如果拿一套固定映射出图，颜色就会和目标机器对不上。

**答案：不硬编码，按指纹缓存，每次只算哈希（几十 KB，毫秒级），命中缓存不重扫。**

解析优先级（高 → 低）：

1. 显式参数 ~--pcolor~ 或环境变量 ~MAPGIS_PCOLOR~；
2. ~MAPGIS_ROOT~（默认 ~C:\mapgis67~）下的 ~Slib/Pcolor.lib~；
3. 同目录的 ~Slib5000~、~SuvSlib~；
4. 按 sha256 命中的缓存 ~work/color_profiles/<sha16>.json~；
5. 内置标准调色板（没有 MAPGIS 时兜底，会带 warning）。

常用命令：

~~~powershell
mapgis color path                       # 当前解析到哪一份、指纹是什么
mapgis color check                      # 常见色号（1/2/3/4/5/6/7/9）有没有被改过
mapgis color check --pcolor 甲方\Slib\Pcolor.lib
mapgis color scan --pcolor ... --out 甲方.profile.json   # 落一份 profile 存档
mapgis render mpj --mpj x.mpj --out x.png --pcolor 甲方\Slib\Pcolor.lib
~~~

渲染结果里会带颜色摘要：

~~~json
{ "color": { "source": "file", "sha256": "0070e4c0ac7a5361",
             "sanity": { "ok": true, "issues": [] } } }
~~~

实测（把颜色 6 从红改成黑再渲染）：

- ~mapgis color check~ 报 ~sanity.ok=false~，issues 指出 6 号色被改；
- ~mapgis render mpj --pcolor 改过的库~ 出图里该区变黑，指纹也变了。

**交付建议**：

- 交付 **.MPJ/.WT/.WL/.WP** 时不用担心——文件里只有颜色号，甲方 MAPGIS 用他自己的库解析，天然正确；
- 交付 **图片** 时，要用"出图目标机器"的那份 Pcolor（~--pcolor~ 指过去），否则同一份工程两边出图颜色会不同；
- 两套库都要出图时，两次渲染分别带 ~--pcolor~，结果里比对 ~sha256~ 就能确认用的是哪套。


## CSV 折线 -> .WL（外部矢量化结果的入口）

~~~powershell
mapgis wl write --csv 线稿.csv --out 线稿.WL --width 0.25
mapgis proj make --layers 线稿.WL --out 线稿.mpj
mapgis render mpj --mpj 线稿.mpj --out 线稿.png --dpi 200
~~~

CSV 格式：**一行一条折线**，坐标是页面毫米、y 轴向上，成对出现：

    0,0,10,0,20,10
    5,5,15,25

参数：~--width~（线宽 mm）、~--color~（颜色号）、~--ltype~（线型号）、~--xcoef~（线型比例）。

实测用例（把一张插画转成线稿）：图像 -> Sobel 边缘 -> 折线追踪 + RDP 简化 -> CSV(399 条折线)
-> ~mapgis wl write~ -> ~proj make~ -> ~render mpj~（离线）与 ~export jpeg~（MAPGIS 原生），
两侧都能画出同一张线稿，证明写出的 ~.WL~ 是真能被 MAPGIS 打开的文件。
