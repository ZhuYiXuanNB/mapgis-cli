# 手机/浏览器预览器（viewer/）

`viewer/index.html` 是一个**单文件、零依赖**的 MAPGIS 预览器：读 `mapgis-scene/v1` JSON，用 Canvas 渲染
区（含图案平铺）、线（含线型）、点符号、注记文字。可以在手机浏览器、平板、PC 上直接打开。

## 生成场景 JSON

~~~powershell
mapgis scene export --mpj 工程.mpj --out 工程.json
~~~

输出是纯数据（页面毫米 + 已解析好的颜色/图案/符号/文字），与平台无关，结构示例：

~~~json
{"format":"mapgis-scene/v1","page":[0,0,1260,460],
 "areas":[{"rings":[[150,200,150,450]],"color":[254,0,0],"spacing":25,
           "pattern":[{"kind":"stroke","pts":[0,1,1,1],"color":[0,0,0],"width":0.05}]}],
 "lines":[], "points":[], "texts":[]}
~~~

## 使用

**手机**：把 `viewer/index.html` 和 `.json` 拷到手机（或用 HTTP 服务），浏览器打开
`index.html`，点「打开 .json」选文件；双指缩放、拖动平移。

**电脑快速看**：

~~~powershell
python -m http.server 8766
# 浏览器打开 http://127.0.0.1:8766/viewer/index.html?scene=<你的.json>
~~~

## 实现说明

体积约 10 KB，渲染逻辑与 `src/mapgis_auto/paint.py` 一一对应：

| 图元 | 做法 |
|---|---|
| 区 | Path2D 填色；有图案时 clip 后铺 tile（tile 以页面左下角为锚，与 MAPGIS 全局网格一致） |
| 线 | 折线 + setLineDash（线型序列 × X 系数） |
| 点 | 子图形状按符号包围盒高度缩放到 size，可旋转 |
| 注记 | fillText，字号 = 字高 × 1.25，按字宽/字高横向拉伸，可旋转 |

这也是将来 Dart/WASM 版的参照实现：只要 paint 层能画这几类图元，就能复刻 MAPGIS 预览。
