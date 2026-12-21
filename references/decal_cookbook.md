# 贴花手册（投影数学 · 参数标定 · 画稿规范 · 调试流程）

## 1. 世界坐标约定

- `glbio.geometry()` 返回的 `pos / nrm` 是**场景根空间**（= three.js 中模型未缩放前的位置），已应用全部节点变换。图生 3D 的原始网格常带绕 X 轴 90° 的节点旋转，不要绕过 `glbio` 直接读 buffer。
- 用 `glbio.py` 打印 bbox + 正交渲染确认方向后再写代码。**MCL40 参考值**（仅作量级参照，每个新模型都要重新测）：
  - X = 车宽，±0.234；Y = 高度，0（地面）~ 0.281；Z = 车长，−0.534（尾翼）~ +0.622（鼻尖），**车头 +Z**。
  - UV：4096² 图集，valid 覆盖率 50.7%；贴图槽位由材质读出：`basecolor=image[1]`、`normal=image[0]`、`mr=image[2]`。
  - 有效投影密度约 2.7 texel/mm（碎片化 UV），所以小字必须够大。

## 2. 图集 ↔ 世界映射

`uvmap.py` 对每个 atlas 像素中心取它落在的 UV 三角形，存：

| 数组 | 形状 | 含义 |
|---|---|---|
| `pos.npy` | (N,N,3) float32 | 该 texel 的世界坐标 |
| `nrm.npy` | (N,N,3) float32 | 该 texel 的世界法线 |
| `tri.npy` | (N,N) int32 | 三角形编号，−1 = 空 texel |

`AtlasPainter.valid = tri >= 0`。所有投影都是对这些 texel 的向量化布尔选择（`mask_for`）。

## 3. 投影通用公式

给定贴花的局部坐标架 `(origin, X, Y, N)`（`N` 为单位法线，`X ⊥ Y ⊥ N`）与尺寸 `(w, h)`：

```
rel = pos - origin
a = rel·X      b = rel·Y      c = rel·N
mask = valid & |c| ≤ depth & 0 ≤ a < w & 0 ≤ b < h & n·N ≥ ndot
          [ & ymin ≤ pos.y ≤ ymax ]
artwork(a/w, b/h) → RGBA 双线性采样 → arr[mask] = base·(1-α) + rgb·α
```

- `X` 对应画稿的水平方向（左→右），`Y` 对应竖直方向（上→下），`N` 指向观察者一侧。
- `ndot` 是模型法线与 `N` 的最小点积，用来只选"朝向这面"的 texel；重叠/双面壳层可放宽到负值（实战最低 −0.20）。
- `depth` 是沿 `N` 的容差（壳层厚度）；过大会穿透到别的部件。
- 画稿是普通 RGBA PNG/PIL Image；透明像素不改变底色（保留 `base`）。
- `flat=True`（默认）时，同一 mask 内的法线 texel 被压成 `(128,128,255)`（切线空间平面），消除旧浮雕。

## 4. 五种落位方式

| 方式 | 局部架 | 何时用 |
|---|---|---|
| `top_decal` | `X=(1,0,0)`, `Y=(0,0,1)`（+Z 向下印在画稿下方→ 阅读方向朝 +Z）, `N=(0,1,0)`；`origin=(xc−w/2, ym, zc−h/2)`；自动 `ym`=候选 y 中值、`depth`=max(depth0, p97(|y−ym|)+0.003) | 鼻锥顶、尾翼顶等朝上平面；文字沿车长方向排列 |
| `side_decal` | 左 `side=-1`：`N=(-1,0,0)`，`X=(0, sinθ, cosθ)`，`Y=(0, −cosθ, sinθ)`，`origin=(−x0, yc, zc) − X·w/2 − Y·h/2`；右 `side=+1`：`N=(1,0,0)`，`th=−θ`，`X=(0, sin th, −cos th)`，`Y=(0, −cos th, −sin th)`，`origin=(+x0, yc, zc) − X·w/2 − Y·h/2` | 侧箱/引擎罩/鼻侧/端板/尾翼端板。`(zc, yc)` = 贴花中心；`theta` = 文字上倾角（度）；从车外侧看文字正向 |
| `plane_decal` | `X = normalize(xdir)`，`U = normalize(up − X(up·X))`，`N = cross(X, U)`，`Y = −U`；候选的 `c` 取"接近中值"的一簇（`|c−med|<0.006`）自动定平面偏移 | 任意斜面：前翼各翼面、端板、鼻锥斜切面。**必须 `N=cross(X,U)`，反了字会镜像+倒置** |
| `inpaint` (`inpaint_top`) | 同 `top_decal` 的轴，但区域由世界包围盒 `x0..x1, z0..z1, ymin..ymax` 直接给出 | 大面去乱码（橙色/碳纤双类），详见 §6 |
| `ring` (`tire_decal`) | 极坐标：圆心 `(cy, cz)`，`dy=pos.y−cy, dz=pos.z−cz`，`r=√(dy²+dz²)`，`phi=atan2(−sd·dz, dy)`（`sd`= ±1 外侧）；`mask = valid & pos.x·sd ≥ xmin & r∈[r0,r1]` | 轮胎外侧壁环形字标，详见 §7 |

`top_cover` / `side_cover` 是"不画画、只用过滤后的中值底色把区域盖掉"的清理层（`img=None`），参数：`bg_nx/bg_ny` 网格数、`bg_filter`（`dark`/`orange`/`notwhite`/`blue`）。

## 5. 参数标定（不要猜，打印出来看）

1. **看候选数**：每个 decal 运行都会打印 `cand=… |x| med=… p3..p97=[…]`（`side_*` 无 `x0` 时）或 `ymed / y[…] / depth`（`top_*`）。`cand < 30` 基本说明位置错了。
2. **`side_decal` 的 `x0/depth0`**：
   - `x0` = 目标表面的 `|x|`（例如侧箱外壁 0.147、鼻侧壁 0.058、端板 0.179、前轮外侧 0.203）。
   - `depth0` = 壳层厚度的一半（0.006~0.023）；宁可小一点只贴到目标壳层，也别穿透到邻近板件（D4/D5）。
   - `p[pos.x·side > 0.018]` 是硬下限，避免把对称侧的 texel 选进来。
3. **`ndot`**：先 0.28~0.45 只贴正面；若发现同一块文字缺半边/完全不中（双层壳、内层法线反向），再放宽到 0、−0.05、−0.20，并同时收紧 `x0/depth0/ymin/ymax` 防止误伤。
4. **`bg` 选择**：
   - `"auto"`：绝大多数 decal 用；`bg_nx/bg_ny` 决定背景平滑程度（小块 5~9 列、5 行；长条 4×8~14）。
   - `"keep"`：整块不透明底图（如尾翼顶整面重画橙色+图案），直接用已画好的内容作底。
   - `(r,g,b)`：纯色块底。
   - `None`：保留原始像素（仅当原始此处就是干净背景）。
5. **背景过滤 `bg_filter`**：区域里混着文字时，中值前先筛选像素：碳纤/深色用 `"dark"`，橙涂装用 `"orange"`，白墨多时 `"notwhite"`，蓝色块用 `"blue"`。
6. **快速预览**：`python atlas_painter.py decals.py --only <names> --dbg`，输出 `_work/dbg_<name>.png`（贴图截块）与终端 bbox；然后渲一张正交/透视看效果。

## 6. `inpaint_top` 去乱码原理与调参

目标：保留橙涂装/碳纤维纹理，把所有墨迹、镜像字、抗锯齿脏边替换成平滑的颜色场。

1. **证据**：`good_or`（纯橙像素）与 `good_dk`（中性暗像素）作为两类"干净种子"；`special`（荧光绿、`blue=True` 时的蓝块）永远不替换。
2. **分类**：细网格 `cellf=1.5mm` 统计橙色证据比例 → `kf=11` 盒式平滑 → 双线性到每个 texel 得 `F` → `F > thr(0.30)` 判为橙色区。
3. **颜色场**：粗网格 `cell`（3.5~4.5mm）按类别取中值 → 四邻域扩散填满空格 → 3×3/5×5 平滑 → 双线性采样；橙区用 `G_or`，碳区用 `G_dk`。
4. **替换**：橙区替换所有非 special texel（连带压印色）；碳区只替换非 `good_dk` 的 texel（保住碳纤纹理）。
5. **`force_pad`**：密字区（整行 logo、白色大字）`F` 会被拉低误判成碳 → 用几何折线强制判橙：
   ```python
   force_pad = [dict(knots=[(z, half_width), ...], z=(z0, z1), xmax=0.157),          # 外侧：|x| >= interp(z)
                dict(knots=[...], z=(z0, z1), inside=True)]                          # 内侧：|x| <= interp(z)
   ```
   knot 的 `z` 必须递增；`inside=False` 时作用在 `interp(z) ≤ |x| ≤ xmax`。
6. 所有 inpaint 区域都压平法线（同 mask）。
7. 一次只对一个大面调参：先跑单层 `--only cover_top_eng`，看打印的 `orange=xx%` 与 dbg 图，再调 `thr/cell/force_pad`。

## 7. 轮胎环带（极坐标重铺）

1. **测几何**：在 `|x| ≥ xmin` 的外侧壁 texel 上找 `(cy, cz)`，使"落在环带内的 texel 数"最大；再量半径范围（内缘=轮辋外圈，外缘=胎肩）。
2. **生成画稿**：`img_tire_ring(r_w, r_top, r_bot, rc, small_rc, ppm=8000, cap=0.0094, cap_small=0.0036)`
   - 条带尺寸 `W = 2π·r_w·ppm`，`H = (r_top−r_bot)·ppm`；`x`=角度（−π..π 映射到 `[0, W)`），`y`=半径（第 0 行=`r_top`）。
   - 每个文字条：先在透明条上用真实字体渲染（`px = cap/0.716·ppm`），再缩放到精确的 `(宽·ppm, 高·ppm)`，中心放到 `cx = (radians(phi)+π)/(2π)·W`，`cy = (r_top − r_center)·ppm`；跨边界用 `_paste_wrap`。
   - 布局（从外看顺时针，字顶朝外）：`0° PIRELLI`（正立）、`90° PIRELLI`（顶朝右）、`180° P ZERO`（倒置）、`270° PIRELLI`（顶朝左），`135°/315°` 小号 `PZERO`。
   - 后轮 `r_w/rc` 比前轮大 2~3mm（MCL40: 前 0.0730/0.0727，后 0.0755/0.0751）。
3. **底色场**（`_ring` 内）：取带内"暗中性橡胶"texel 为种子 → 24×10 网格中值 → 扩散 → 3×3 平滑 → 双线性，替换带内全部旧像素（含旧白字）。
4. **叠字 + 压平法线**：alpha 合成环带画稿；`nrmap[mask]=(128,128,255)`。
5. **参数传递**：`tire_decal(cv, name, sd, cy, cz, (r0,r1), xmin, r_top, r_bot, img)`，`r_band` 是"重铺底色"半径带（可略大于画稿有效区），画稿的 `r_top/r_bot` 决定条带映射范围。

## 8. 画稿规范（`art.py` + `Dec`）

- `art.text_img(s, font, px, color, track=0.0, skew=0.0, sx=1.0, ss=1)`：逐字排布（支持 tracking），返回紧致 RGBA；`font` 用 `art.FONTS` 的键名或字体文件路径。
- `cap-height` ≈ 0.716 × 字号(px)（Arial 大写高比例）；`px = cap / 0.716 × PU × SS`。
- `Dec` 类（见 `example_mcl40_decals.py`）：`Dec(w, h)` 建画布；`d.text(s, a, b, cap, font, color, anchor, fit_w, fit_h, track, skew, x_after)` 按世界坐标落字；`d.out()` 输出 PNG。常用字宽估算：`arialbd` 平均字宽 ≈ 0.60·cap，粗体大写字 ≈ 0.62·cap；最终都用 `fit_w`/`fit_h` 精确缩放到目标框。
- `rev=True` 镜像布局：元素顺序与对齐方向翻转（左对齐↔右对齐），字形不翻转。
- 品牌图标（四角星、OKX 色块、Dell 圆、Deloitte 绿点、DP WORLD 弧线等）用 `ImageDraw` 几何绘制；颜色参考图取样。
- 颜色常量例：橙底 `(243,150,40)`、白字 `(245,245,245)`、黑墨 `(22,22,24)`、胎壁白 `(240,240,238)`；蓝底约 `(20,70,190)`（DP WORLD），具体以参考图吸色为准。

## 9. 调试流程（推荐节奏）

1. 跑全量一次得到基线渲染，列出问题清单（分区：顶/左/右/前翼/尾翼/轮胎）。
2. 按"清理层 → 顶面 → 侧面 → 斜面 → 轮胎"顺序逐区修改；每改一处：`--only <name> --dbg` → 正交特写渲染 → 看 dbg 截块与渲染 → 记结论。
3. 全部通过后全量重跑（`python atlas_painter.py decals.py`）→ 出 `<MODEL>_work.glb` → 跑完整验证矩阵（见 SKILL.md Phase 5）。
4. 绝不在 `--only` 之后的 `_work/basecolor_painted.png` 上继续叠加——它只是中间产物；每次以 `src_basecolor.png` 为起点重放全部图层。
