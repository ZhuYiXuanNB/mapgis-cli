---
name: mapgis-cli
description: "MAPGIS 6.7 文件工具链：用命令行读写系统库/点线面/工程，不启动 MAPGIS 直接出图。当用户要求把 .WT/.WL/.WP 或 .MPJ 转成图片、批量出图、生成工程、改区填充/线型/注记，或要在没有 MAPGIS 的机器上处理 MAPGIS 数据时使用。"
---

# mapgis-cli（给 agent 的操作手册）

## 0. 安装与自检

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
mapgis selftest
```

## 1. 任务 → 命令

| 用户要什么 | 命令 |
|---|---|
| 有 .MPJ，要出图 | `mapgis render mpj --mpj x.mpj --out x.png --dpi 300` |
| 只有点线面，要出图 | `mapgis-render a.WT b.WL c.WP -o out.jpg` |
| 把散图层拼成工程 | `mapgis proj make --layers a.WT b.WL c.WP --out x.mpj` |
| 写区文件（含图案填充） | `mapgis wp write --rings rings.json --out x.WP` |
| 查系统库 | `mapgis lib info C:\mapgis67\Slib\Pcolor.lib` |
| 交给甲方、要原生渲染质量 | `mapgis export jpeg --mpj x.mpj [--cmyk]` |
| 颜色对不上 | `mapgis color path` / `mapgis color check` |
| 写操作对账 | `mapgis ledger verify` |

## 2. 机器可读调用

```json
{"tool": "proj.make", "arguments": {"layers": ["a.WT", "b.WL", "c.WP"], "out": "x.mpj"}}
```

```powershell
mapgis call --arguments args.json --json
mapgis call --list
```

所有命令支持 `--json`，退出码：0 成功 / 2 参数错 / 3 异常 / 4 动作失败。

## 3. 三个必知坑

1. 区类码（记录 @1）为 0/1 时输出子系统不绘制——`wp write` 默认已用 2；
2. 线型放大 `xcoef` 不设时虚线密到看不见，必要时给 20；
3. 加密狗服务 `DogServer67` 没起来时导出是 0 字节，`export jpeg` 会自动拉起。

## 4. 限制

- 注记字体/中文宽度、图案尺度与原生有细微差异；
- `export jpeg` 需要本机已授权的 MAPGIS 6.7；`render mpj` 不需要。
