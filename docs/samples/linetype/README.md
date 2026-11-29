# 线型对照样例（2026-11-27）

用来验证"线型号 N ↔ LINESTY 记录 N−1、平铺周期 1.0"这两条规则。

| 文件 | 内容 |
|---|---|
| lt6.WL | 6 条 200mm 水平线，线型 1/2/3/5/8/16，宽度 0.3，xcoef=20 |
| lt6.mpj | 引用 lt6.WL 的工程（页面自动 240×210mm） |
| lin.WL | 6 条线全部线型 1（实线参考），宽度 0.5，xcoef=20 |

复现：

```powershell
# 输出子系统导出（线型正确）
powershell -ExecutionPolicy Bypass -File scripts\export_jpeg.ps1 -Mpj docs\samples\linetype\lt6.mpj
# -> 同目录 lt6.JPG（300dpi）

# 离线渲染
python skills\system-libs\scripts\render_linetypes.py --slib C:\dev\mapgis-automation\work\slib\Slib --out lines.png --start 1 --count 6
```

注意：同一份 .WL 用输入编辑打开时屏幕上是**实线**（刷新也不变），
输出子系统导出才是正确线型；判断线型以输出/打印结果为准。
