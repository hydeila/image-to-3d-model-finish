---
name: image-to-3d-model-finish
description: 从高清参考图生产可交付的成品 3D 模型：调用图生3D服务并验收 GLB，用 UV→世界坐标光栅化 + 3D 投影贴花重绘涂装/赞助商文字/轮胎字标，压平法线浮雕残留，无头浏览器多视角回归验证，最后交付 GLB + 可旋转 viewer + 透明底 preview.png。当用户要求"用参考图生成 3D 模型 / 图生3D / 做个 3D 车模 / 生成 GLB"、修复"模型文字乱码、镜像、发糊、涂装颜色不对、轮胎 logo 糊"、或制作 viewer.html 与预览图时使用。
agent_created: true
---

# 参考图 → 成品 3D 模型（图生 3D + 贴图精修 + 回归验证 + 交付）

## 何时使用

- 用户给几张参考图（实车照片 / 渲染图 / 三视图），要一个可旋转的 3D 模型（GLB + viewer）。
- 已有图生 3D 产出的 GLB，但贴图上的文字/涂装乱码、镜像、发糊、颜色不对，需要修到可交付。
- 需要把模型打包成交付物：`*.glb`、`viewer.html`、`preview.png`。

## 交付物（Definition of Done）

1. `<MODEL>.glb`：glTF v2，头部长度 / `buffers[0].byteLength` 与实际字节一致，浏览器可加载。
2. `viewer.html`：本地 `three.js`（0.160，离线 `lib/`），模型 URL 带 `?v=<版本>` 防缓存。
3. `preview.png`：512×512 RGBA 透明底 3/4 视角缩略图（`scripts/make_thumb.py` 生成）。
4. 回归渲染图：左/右/顶/前/后正交 + 前 3/4 左右 + 后 3/4 左右 + 问题区特写，全部无旧乱码残留。
5. 旧版备份：`<MODEL>_pre<改动>_backup.glb`（每一步覆盖前先备份）。

## 十条铁律（先读，能省掉 90% 返工）

1. **一次只喂一张单体图**：单主体、完整入画、长边 ≥1024（最好 ≥2048）。多视图拼图/九宫格会被识别成多个分离部件，产出"爆炸图"模型。这是第一次失败的唯一根因。
2. **图生 3D 的贴图文字必然乱码/镜像/发糊**，换更清晰的输入图只能改善不能根治。验收几何后，**不要再反复重新生成**（每次约 30 积分、3~4 分钟），文字与涂装一律走 Phase 4 在贴图上重画。
3. **贴图编辑一律 3D 投影，不在 2D 图集上描**：图集碎片化、镜像、重叠、UV 方向不一致，只有把每个 texel 反查回世界坐标（`uvmap.py`）才能精确落位。
4. **`bg="auto"` 永远采样"当前已绘制缓冲"**，绝不回采原始图集，否则会把已清掉的乱码重新采回来。
5. **每个贴花区域同时压平法线贴图**（`(128,128,255)`），否则旧的浮雕字形会从法线通道透出来。
6. **先大面去乱码，再贴新字**：清理层（`inpaint` / `cover`）必须排在所有 decal 之前。
7. **右视图与左视图是镜像布局，不是镜像字形**：文字始终正向可读，倾斜方向要按物理方向换算符号。
8. **图集贴图像素密度不够的地方（轮胎、小标）无法靠"原地描"变清晰**：必须整带重铺底色 + 高分辨率矢量字（`_ring` 思路），否则永远是糊的。
9. **每改一版就渲染验证**，至少覆盖受影响视角 + 左/右/顶全景；GLB 和贴图都要带 `?v=<timestamp>` 防缓存。
10. **不造假、不跳过**：凭证拿不到、模型炸开、贴图修不动时，如实报告卡点，不交付半成品。

## 项目目录约定

```
<project>/
  <model_dir>/                     # 例：mcl40_model/   （下文 $MODEL_DIR）
    <MODEL>.glb                    # 正式模型（$MODEL_DIR/$MODEL_NAME.glb）
    _work/                         # 所有脚本与中间产物
      scripts...                   # 本 skill 的 scripts/*.py、shot.js、render_dbg.html、art.py、decals.py
      uvmaps/                      # uvmap.py 生成的 pos.npy / nrm.npy / tri.npy
      src_basecolor.png / src_normal.png   # 由 glbio.py --extract 从原始 GLB 抽出的"未改版"贴图
      basecolor_painted.png / normal_painted.png
    lib/                           # three.module.js + GLTFLoader.js + OrbitControls.js (three 0.160)
    utils/BufferGeometryUtils.js   # GLTFLoader 依赖，缺了会卡在加载
    viewer.html  render_dbg.html  preview.png
```

- 环境变量：`MODEL_DIR=<model_dir>`、`MODEL_NAME=<MODEL>`；所有脚本都支持（或 `--dir` / `--glb` 显式传参）。
- `lib/` 可从已完成的参考工程复制：`C:/Users/hydei/WorkBuddy/2026-12-20-12-51-22/mcl40_model/lib`（其同级 `utils/` 里的 `BufferGeometryUtils.js` 也要）；或从 CDN 取 three@0.160.0 并映射 importmap `three`、`three/addons/loaders/GLTFLoader.js`、`three/addons/controls/OrbitControls.js`。
- 脚本清单：`gen_iter.py`（提交/轮询/下载）、`glbio.py`（GLB 读写/几何/贴图索引）、`uvmap.py`（UV→世界坐标）、`atlas_painter.py`（3D 投影贴花引擎）、`art.py`（字体与文字贴图）、`shot.js` + `render_dbg.html`（无头渲染）、`make_thumb.py`（透明底预览图）。

## Phase 0 环境检查（1 分钟）

```bash
node --version && python --version && ffmpeg -version | head -1
python -c "import PIL, numpy; print(PIL.__version__, numpy.__version__)"
# 浏览器渲染依赖本机 Chrome；shot.js 会自动探测 PATH/常见安装位置，也可 export CHROME=<exe>
```

把 `scripts/` 下全部文件复制到 `$MODEL_DIR/_work/`。每次覆盖 GLB 前先备份。

## Phase 1 选图与生成（产出候选 GLB）

1. **选图**：
   - 首选：干净、单主体、长边 ≥2048、涂装与赞助商字样清晰可读的整车 3/4 视角图（高质量 PBR 风格渲染图最佳）。
   - 备选：实体车照片（单张、车身完整），可先把车体裁剪到占画面 80% 并放大到长边 2048 再喂。
   - 禁止：多车同框、大量环境背景、三视图/多视图拼图、长边 <1024 的缩略图。
2. **取凭证**：调用 WorkBuddy 工具 `connect_cloud_service` 取 `clientTempToken`（约 16~30 分钟有效，一次把提交+轮询+下载跑完）。`authenticated:false` / "No usable temporary credentials" 属服务端未签发凭证：停下来告知用户，稍后重试或让用户重开应用后重试，**不要伪造模型**。
3. **提交**：
   ```bash
   cd "$MODEL_DIR/_work"
   python gen_iter.py <token> <参考图> Normal 3.1 "$MODEL_DIR/_work/iter1" <MODEL>
   ```
   输出 JSON 含 `job_id / glb_bytes / glb_valid`。`glb_valid:false` 或文件 <1MB：视为下载失败，重跑下载段（或检查网络代理）。
4. **网络坑**（脚本已内置，了解即可）：请求体必须 `curl --data-binary @file`（stdin 传 300KB+ JSON 会被截断，报 `invalid character ' ' in numeric literal`）；CDN 域名被 Clash/mihomo TUN（198.18.x fake-ip）劫持时，用 DoH(doh.pub/alidns) 取真实 IP、绑定物理网卡 IPv4 裸 TLS 下载。`gen_iter.py` 会先试普通 curl，失败再走物理网卡回退。
5. 通常一次成功；若模型"炸开/扭曲"，先检查是不是喂了多视图拼图，换单体图重跑一次即可，不要连续盲试。

## Phase 2 验收几何（生成后立刻做）

1. 看 `gen_iter` 的预览图，再用无头渲染拍 5 张正交 + 3/4 透视图（见 Phase 5 命令）。判定：
   - 合格：完整整车 / 单体、部件没有分离漂移、车身比例正常、大色块涂装一致。
   - 不合格：部件炸开（输入是拼图）、缺件、严重扭曲 → 换图重生成，**不要进入贴图阶段**。
2. 图生 3D 的固有限制（不必修）：前翼/悬挂等细节简化、小字糊。可接受即定稿为基线，复制到 `$MODEL_DIR/$MODEL.glb` 并立刻提取"原始贴图"：
   ```bash
   python glbio.py --glb "$MODEL_DIR/$MODEL.glb" --extract     # -> _work/src_basecolor.png / src_normal.png
   python glbio.py --glb "$MODEL_DIR/$MODEL.glb"               # 打印 verts/tris/bbox/uv/texture 索引
   ```
3. **坐标核查（必做，不同模型轴向会变）**：记下 `bbox`，用正交渲染确认鼻锥/车尾在 ±Z 哪端、上为 +Y、左为 −X 还是 +X。MCL40 例：X=车宽 ±0.234，Y=高 0~0.281，Z=长 −0.534~+0.622（车头 +Z）。原始网格常带 90° 节点旋转，`glbio.geometry()` 已应用节点世界矩阵，产出与 three.js 一致的坐标。
   注意：图像索引 ≠ bufferView 索引；贴图槽位从材质读取（`glbio.tex_indices`）。
4. 保留一份"未改版"基线备份（`<MODEL>_gen_backup.glb`），后续所有改动都可回退。

## Phase 3 贴图诊断

```bash
python uvmap.py --dir "$MODEL_DIR" --size 4096      # 约 60~90s，覆盖约 50%（正常）；缓存到 _work/uvmaps/
python atlas_painter.py --probe --dir "$MODEL_DIR"  # 有效 texel 数、bbox
```

- 先用正交渲染把四面 + 顶面拍清楚，把问题分类记账：`A 乱码/镜像字`、`B 整块缺失/错色`、`C 局部颜色错（前翼等）`、`D 轮胎/小字糊`、`E 浮雕残影`。
- 贴图精修不消耗积分，可以小步、多次、只重绘受影响区域（`--only name1,name2`）。
- 原始贴图（`src_basecolor.png` / `src_normal.png`）保持只读；每次都是"原始 → 全部图层"的确定性重放，方便随时调顺序重跑。
- 若需从贴图直接看"没有光照的平面视图"，可把 `cv.arr` + `pos/nrm` 正交投影成 albedo 图（top：x 向右、z 向上；与渲染图方向相反，勿混用）。

## Phase 4 贴图精修（3D 投影重绘）

### 4.1 写 `decals.py`（项目专属，唯一的"设计文件"）

结构固定为 `build(cv) -> list[spec]`，只描述"哪里画什么"，绘制与落图全部由 `atlas_painter.py` 完成：

```python
import art, math, numpy as np
from PIL import Image, ImageDraw

def build(cv):
    ds = []
    # 1) 清理层（先）：大面去乱码 / 覆盖纯色
    ds.append(inpaint_top(cv, "cover_top_eng", -0.155, 0.155, -0.447, 0.232, force_pad=[...]))
    ds.append(top_cover(cv, "clean_tip", 0.527, 0.633, 0.062, bg_filter="dark"))
    ds.append(side_cover(cv, "clean_side_R", 1, 0.148, 0.179, -0.198, -0.070, x0=0.078, depth0=0.022))
    # 2) 顶部贴花（鼻锥、尾翼顶）
    ds.append(top_decal(cv, "nose_dell", 0.3855, 0.062, 0.017, img_dell(0.062, 0.017)))
    # 3) 斜面板（前翼端板等），任意平面
    ds.append(plane_decal(cv, "wing_L", center, xdir, up, w, h, img_oneflight(w, h)))
    # 4) 两侧（右侧用 rev=True 的镜像布局画稿）
    for side, tag in ((-1, "L"), (1, "R")):
        ds.append(side_decal(cv, "gemini_" + tag, side, zc, yc, w, h, theta, img_gemini(w, h, rev=(side > 0)), x0=0.028, depth0=0.018))
    # 5) 轮胎极坐标环带
    for side, tag in ((-1, "L"), (1, "R")):
        ds.append(tire_decal(cv, "tire_f" + tag, side, FRONT_C[0], FRONT_C[1], (0.0615, 0.0848), 0.2035, 0.0920, 0.0580, tire_fr))
    return ds
```

- 完整可运行范例见 `references/example_mcl40_decals.py`（772 行，含 20+ 个品牌画稿、四类投影、轮胎环带）；投影数学与参数选择见 `references/decal_cookbook.md`。
- 画稿函数（`img_xxx(w, h, rev=False)`）用 `art.text_img(s, font, px, color, track=..., skew=..., sx=...)` + 品牌几何图元绘制成 RGBA 图；像素密度 `PU = 4500 px/世界单位`、`SS = 2` 超采样。字高用 cap-height（大写字母高）换算：`px = cap / 0.716 * PU * SS`。
- **先按参考图逐块放大读清文字清单**（品牌、大小写、颜色、倾斜角度、相对位置），再写画稿；不要凭印象拼写。

### 4.2 四种投影与两种清理（参数速查）

| 函数 | 用途 | 关键参数与默认 |
|---|---|---|
| `top_decal(cv, name, zc, w, h, img, xc=0, ndot=0.45, bg="auto", depth0=0.006, ymin=0.095)` | 朝上的面（鼻锥顶、尾翼顶） | `a=x, b=z`，文字朝 +Z 时正向；`ndot` 0.25~0.45 |
| `side_decal(cv, name, side, zc, yc, w, h, theta, img, ndot=0.28, bg="auto", x0=None, depth0=None)` | 车侧任意面 | 左 `side=-1`：`a=沿车长(+Z 朝鼻)`, `b=向下`（从侧视看文本从左向右）；右 `side=+1`：`X` 的 z 分量取反 + `th=-θ`，保证从右侧看字也是正向；`x0/depth0` 显式限定贴附壳层深度，**文字密集区必须显式给** |
| `plane_decal(cv, name, center, xdir, up, w, h, img, ndot=0.30, depth0=0.0045)` | 任意斜面（前翼、端板） | `xdir`= 文字从左到右方向，`up`= 字形向上方向；法线自动取 `N = cross(X, U)`；`bg_nx/bg_ny` 背景中值网格 |
| `tire_decal(cv, name, sd, cy, cz, r_band, xmin, r_top, r_bot, img)` | 轮胎外侧壁环带 | 画稿为极坐标展开条：x=从顶部顺时针角度（−π..π，首尾相接），y=半径（第 0 行 = `r_top`）；`r_band=(r0,r1)` 重铺底色的半径带；`xmin` 只取 `|x|≥xmin` 的外侧壁；右轮 `phi=atan2(-sd*dz, dy)` 自动镜像回"从外看顺时针" |
| `inpaint_top(cv, name, x0, x1, z0, z1, ndot, ymin, ymax, cell, blue, thr, force_pad)` | 顶部大面去乱码（橙色涂装/碳纤双类） | 橙色证据分数细网格(1.5mm)+11 格盒式平滑 → `thr=0.30`；`force_pad=[dict(knots=[(z,halfw),...], z=(z0,z1), xmax=..., inside=False)]` 几何强制橙色带；`blue=True` 保护蓝色块（如 DP WORLD） |
| `top_cover / side_cover(...)` | 小区域直接覆盖为"过滤后中值底色" | `bg_filter = "dark" / "orange" / "notwhite" / "blue"`；碳纤区用 `dark`，橙区用 `orange` |
| `img_tire_ring(r_w, r_top, r_bot, rc, small_rc, ppm=8000, cap=0.0094, cap_small=0.0036)` | 生成环带画稿 | 位置按角度：0/90/270° `PIRELLI`、180° `P ZERO`（倒置）、135°/315° 小号 `PZERO`；白 `(240,240,238)`，`ariblk` |

### 4.3 参数怎么定（探针法，别猜）

- `side_decal` 不传 `x0` 时会打印候选 texel 的 `|x|` 分位数（`p3..p97`）与 `xm/depth`；但车体有多个重叠壳层（侧箱、底板、轮罩），**首选显式 `x0` + `depth0`**：`x0` 取目标面所在 `|x|`，`depth0` 给到刚好包住壳层厚度（0.006~0.023），避免字印到邻近面或把别的面擦掉。
- `top_decal` 自动从候选 texel 的 `y` 中位数与 97 分位推 `ym` 与 `depth`；`ndot` 决定只贴朝上的面。
- 重叠/双层壳体的法线可能朝反面或与相机法线夹角大：`ndot` 允许负值（最低用到 `-0.20`）来覆盖所有壳层，同时继续用 `|x|≥x0`、世界包围盒、`ymin/ymax` 限制范围。
- 不确定落点时先跑一次 `--dbg --only <name>`，看 `_work/dbg_<name>.png` 贴图截块与打印的 bbox。
- 车辆几何数值（车轴圆心、半径带、鼻锥宽度折线）从 `cv.pos/cv.nrm` 探针打印，别照抄 MCL40 的数字（不同模型尺寸不同）。
- 轴心/半径探针思路：对 `|x|≥xmin` 的轮胎侧面 texel，在候选 (cy, cz) 上统计"到圆心距离落在环带内的 texel 数"，峰值即车轴圆心；`r_band` 取侧壁环带半径范围（避开胎面/轮辋/地面）。

### 4.4 运行与保存

```bash
cd "$MODEL_DIR/_work"
export MODEL_DIR="$MODEL_DIR" MODEL_NAME=<MODEL>
python atlas_painter.py decals.py                                  # 全量重绘 → $MODEL_DIR/<MODEL>_work.glb
python atlas_painter.py decals.py --only tire_fL,clean_tip --dbg  # 只重绘指定图层（调试快）
python atlas_painter.py --extract                                  # 仅抽取原始贴图（新项目首次）
```

- 引擎行为：`mask_for` 取世界坐标落在 `origin + a·X + b·Y`（`0≤a<w`, `0≤b<h`）且 `|c|≤depth`、`n·N ≥ ndot` 的 texel → 按 `(a/w, b/h)` 双线性采样画稿 RGBA → 与背景 `base` alpha 混合写回 `arr`；同时把 `nrmap` 置 `(128,128,255)`。
- 背景模式：`bg="auto"`（当前缓冲的粗网格中值双线性上采样，推荐）、`bg="keep"`（保留现有绘制结果，用于大块不透明底图）、`bg=(r,g,b)` 纯色、`bg=None`（保留原始像素，不推荐）。
- 保存（`AtlasPainter.save`）：写出 `_work/basecolor_painted.png`、`normal_painted.png` → 按材质槽位替换 baseColor / normal 贴图的 bufferView 字节 → 重建 BIN（所有 bufferView 4 字节对齐）→ 修正 `buffers[0].byteLength` 与 GLB 头长度 → 读回自检（内嵌 image 字节必须等于新 PNG）。永远写到 `*_work.glb`，验证通过后再提升为正式版。
- 改色（如"前翼改木瓜橙"）：在 `inpaint_top` 的橙色类或 `bg="auto"` 的橙色场里完成；橙色场 RGB 直接来自 `good_or` 像素中值（亮橙约 `(243,150,40)` 一族）。不要用硬编码纯色大面积刷——会丢明暗与赞助字样。

### 4.5 文字/画稿质量规范

- 字体：Arial 家族（`arial / arialbd / ariali / arialbi / ariblk`）、`impact`、`bahn`、`segoeuib / segoeuiz`、`georgiab` 等，映射表见 `art.FONTS`；Linux/macOS 需替换字体路径。Windows 自带字体位置 `C:/Windows/Fonts/`。
- 小字（宽度 <30mm）：字高 cap ≥ 2.2~2.6mm，字体用 `arialbd` 或 `ariblk`，否则在 4096 图集（约 2.7 texel/mm）上会糊；实在放不下就放大 10~15%，仍比糊好。
- 名牌类（`RICHARD MILLE` 等细字）：用 `arialbd` + 负 tracking；给足宽度但限制在目标侧壁内（见 `references/pitfalls.md`）。
- 倾斜：侧箱字样多为 `theta 4°~10°`，前翼 `0°`；右边用 `rev=True` 的镜像布局画稿（元素左右顺序反、字不反）。
- 多色标（Gemini 四角星渐变、OKX 蓝块、DP WORLD 蓝底、DELL 蓝圆、Deloitte 绿点等）：在画稿函数里逐块画，颜色从参考图取样。
- 每次 run 的日志里 **不得出现 `EMPTY MASK` / `missing class evidence` / `no clean rubber pixels`**；出现就说明投影落点或分类阈值错了，先修参数再看渲染。

## Phase 5 回归验证（无头 Chrome）

```bash
cd "$MODEL_DIR" && python -m http.server 8848 &        # 后台常驻（若已有服务可复用）
cd "$MODEL_DIR/_work"
node shot.js out.png "http://127.0.0.1:8848/render_dbg.html?model=<MODEL>_work.glb&v=$(date +%s)&w=1600&h=1000&az=35&el=18&d=8&exp=1.05" 1600 1000 120000
```

- `render_dbg.html` 参数：透视 `az`（0=从 +Z 看，正数转向 +X）、`el`、`d`（模型归一到 4 单位后的距离，一般 5~9）、`tx/ty/tz`、`fov`；正交 `ortho=1&view=left|right|top|front|rear&span=<世界宽度>&cx&cy&cz`；公共 `w/h/bg=<hex>/exp`。
- **验证矩阵**（每轮至少跑一遍）：`left` `right` `top` `front` `rear` 正交（`span=0.7~1.0`）+ 透视 `az=35,el=18,d=8`（前左 3/4）、`az=-35`（前右 3/4）、`az=145/215,el=22`（后 3/4 左右）+ 受影响区域特写（正交 `span=0.3&cz=<z>` 或 3/4 近景 `d=4.5`）。
- 看图的检查单：① 旧乱码/镜像字是否完全消失；② 新字是否正向、清晰、无裁切、无重影；③ 文字是否溢出到相邻面（鼻锥顶↔侧壁、端板↔翼面）；④ 涂装色块是否被误伤（橙色→碳黑/漏色、蓝块丢失）；⑤ 左右对称与一致性。
- 症状→处方见 `references/pitfalls.md`；每条都对应真实踩过的坑。
- 浏览器/缓存：`shot.js` 每次用全新临时 profile，基本不吃缓存；`viewer.html` 用 `?v=<版本>`。若 headless 卡在加载：确认 `python -m http.server` 目录就是 `$MODEL_DIR`，且 `lib/`、`utils/BufferGeometryUtils.js` 齐全；模型越大加载越慢，timeout 给 120000ms。

## Phase 6 打包与交付

1. 备份旧正式版：`cp <MODEL>.glb <MODEL>_pre<topic>_backup.glb`。
2. 提升新版：`cp <MODEL>_work.glb <MODEL>.glb`；若存在 `logoref/` 等镜像目录，同步一份。
3. `viewer.html`：更新模型 URL 的版本参数 `./<MODEL>.glb?v=<yyyymmdd+字母>`；无头截一张确认"模型可见、非空场景"。
4. 生成预览图：
   ```bash
   # 1) 洋红底 3/4 渲染（1024×1024，az≈35，el≈18，d≈7）
   node shot.js _work/thumb_src.png "http://127.0.0.1:8848/render_dbg.html?model=<MODEL>.glb&v=<tag>&w=1024&h=1024&az=35&el=18&d=7&bg=ff00ff" 1024 1024 120000
   # 2) 抠底 + 裁切 + 512 透明缩略图
   python make_thumb.py _work/thumb_src.png preview.png --size=512
   ```
5. 针对已提升的正式版 `<MODEL>.glb` 再跑一遍验证矩阵，并用 `glbio.py` stats 确认合法。
6. 交付说明：列出改了什么、备份位置、文件路径；用 `present_files` 依次给 `viewer.html?v=<tag>`、`preview.png`、`<MODEL>.glb`。
7. 把本轮关键决定与坑追加到项目记忆日志（日志：哪个图层、哪个参数、哪张验证图）。

## 验证清单（打印/贴墙）

- [ ] 输入图是单主体、长边 ≥1024、无拼图
- [ ] GLB 二进制合法（magic/ver/length/byteLength 一致），预览不炸开
- [ ] 已从原始 GLB 抽取 `src_basecolor.png` / `src_normal.png` 并保持只读
- [ ] 已确认模型世界坐标轴与车头方向
- [ ] `uvmap` 覆盖率 40%~65%，尺寸与贴图一致（不一致会报错）
- [ ] 清理层在 decal 之前；`auto` 背景只采当前缓冲
- [ ] 所有 decal 区域法线已压平
- [ ] 日志无 `EMPTY MASK` / `missing class evidence` / `no clean rubber pixels`
- [ ] 验证矩阵全部通过，无旧字残留、无溢出、无缺色
- [ ] 旧版已备份；`viewer.html` 版本号已更新；`preview.png` 已重生成且无洋红边
- [ ] 正式版 `<MODEL>.glb` 已复验并交付

## 参考资料

- `references/pitfalls.md` — 全部踩过的坑与处方（图生 3D 服务、网络、GLB 重建、投影方向、轮胎环带、交付缓存），**出怪现象时先查它**。
- `references/decal_cookbook.md` — 投影数学、坐标约定、参数取法、画稿与调试步骤。
- `references/example_mcl40_decals.py` — MCL40 完整 `decals.py` 范例（可直接对照改写）。
- `references/case_mcl40.md` — MCL40 实战案例：迭代记录、关键数值、命令流水。
- `assets/viewer_template.html` — viewer 模板（复制后替换模型名、标题、版本号）。
