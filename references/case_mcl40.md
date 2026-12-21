# MCL40 实战案例（2026-12-20 ~ 12-21）

工程位置：`C:/Users/hydei/WorkBuddy/2026-12-20-12-51-22/mcl40_model/`（脚本在 `_work/`）。
这是本 skill 的"参考答案"，新项目按同构目录改写即可。

## 1. 迭代记录（从图到成品）

| 阶段 | 输入 / 操作 | 结果 | 结论 |
|---|---|---|---|
| v0 | 559 三视图拼图 + Normal + 3.1 | 模型"炸开"成多个分离部件（47.3MB） | **多视图拼图是死路**，保留为 `MCL40_original_exploded.glb` |
| iter1 | 单张 45° 整车图 + Normal + 3.1 | 完整整车 49.9MB；车头粗糙 | 炸开问题解决 |
| iter2 | 车体裁剪放大 2048×882 + Normal + 3.1 | 完整整车 51MB，涂装/字样最贴近原图 | **选为基线** |
| iter3 | 同上 + 3.0 | 前翼层次略好但橙色偏多、字样更糊 | 淘汰（参数 3.0 不如 3.1） |
| 改色 | 贴图级把前翼三角形 UV 区域调成木瓜橙 | 前翼橙色、字样保留 | 图生 3D 之后改色走贴图，不重生成 |
| logoref | 用 PBR 渲染图（`mcl40_skill/MCL40-PBR材质渲染-01.png`）重新生成，Normal 3.1 | 49.7MB；轮毂 P ZERO、尾翼 OKX、鼻锥 8 行字清晰可读；**侧箱/引擎罩仍乱码** | 证明文字乱码是图生 3D 固有缺陷，转而做贴图精修 |
| 精修 | `uvmap.py` + `paint.py`/`atlas_painter.py` + `decals.py`：3 个 `inpaint_top` + 多个 cover + 全部文字/图标 3D 投影重绘 | 43.7MB；四面+顶面全部无旧乱码，文字清晰 | 关键修复见 `pitfalls.md` D 节 |
| 轮胎 | `Canvas._ring` + `img_tire_ring`：整环重铺橡胶底 + 8000px/m 矢量字（PIRELLI/P ZERO） | 43.0MB；四轮外侧壁字标清晰、左右正向 | 最终交付版 `MCL40.glb` |

最后正式版：`MCL40.glb` **43,037,892 字节**（41.04 MiB）；305,701 顶点 / 500,000 三角形；4096² 贴图（basecolor / normal / metallic-roughness 三张）；UV 覆盖 50.67%；`decals.py` 共 43 个 spec；全量重绘约 **92 秒**。
备份链：`MCL40_original_exploded` → `MCL40_pre_wingcolor` → `MCL40_wingcolor_backup` → `MCL40_logoref_backup` → `MCL40_pretext_backup` → `MCL40_pretire_backup`。

## 2. 实测几何（MCL40 世界坐标：X=宽，Y=高，Z=长，车头 +Z）

| 量 | 值 |
|---|---|
| bbox | X −0.2341..+0.2325，Y 0..0.2807，Z −0.5338..+0.6218 |
| 原网格节点 | `rotation=[0.7071068, 0, 0, 0.7071068]`（绕 X 90°；glbio 已转成场景坐标） |
| 贴图槽位 | basecolor=image[1] (bufferView 5)，normal=image[0] (bufferView 4)，mr=image[2] (bufferView 6) |
| 前轮轴心 (cy, cz) | (0.08565, 0.34285)；半径带 (0.0615, 0.0848)；`xmin=0.2035`；画稿 r_w=0.0730, r_top=0.0920, r_bot=0.0580 |
| 后轮轴心 (cy, cz) | (0.08595, −0.35505)；半径带 (0.0625, 0.0876)；`xmin=0.2030`；画稿 r_w=0.0755, r_top=0.0945, r_bot=0.0600 |
| 鼻锥侧壁 | `x0≈0.058`, 宽度 `±0.0648(z=0.16)` 收窄到 `±0.052(z=0.315)` |
| 引擎罩/侧箱顶 | `z −0.447..+0.232, |x|≤0.155, ymin 0.085`；座舱侧垫强制橙折线 `PAD_KNOTS` |
| 尾翼顶 | `z −0.542..−0.442, |x|≤0.142, y 0.16..0.25`，顶面贴花 `zc=−0.4855, w=0.272, h=0.077` |
| 前翼端板 ONEflight | 左 `plane center (−0.1001, 0.0502, 0.5674)`, `xdir (0.931,−0.134,0.341)`, `up (0.346,0.016,−0.939)`；右 `(0.1028,0.0509,0.5653)`, `(0.949,0.131,−0.289)`, `(−0.295,−0.027,−0.956)` |

## 3. 命令流水（可复制）

```bash
M="C:/Users/hydei/WorkBuddy/2026-12-20-12-51-22/mcl40_model"
SK="C:/Users/hydei/.workbuddy/skills/image-to-3d-model-finish/scripts"
export MODEL_DIR="$M" MODEL_NAME=MCL40

# 0) 脚本到位
cp "$SK"/{glbio.py,uvmap.py,atlas_painter.py,art.py,shot.js,render_dbg.html,make_thumb.py} "$M/_work/"

# 1) 统计 / 抽原始贴图（新项目首次）
python "$M/_work/glbio.py" --glb "$M/MCL40.glb" --extract

# 2) UV → 世界坐标（首次，约 60~90s）
python "$M/_work/uvmap.py" --dir "$M" --size 4096

# 3) 重绘（MCL40 的原始贴图在 logoref/ 与 _work/ 下，显式指定）
cd "$M/_work" && python atlas_painter.py decals.py \
  --src "$M/logoref/basecolor.png" --nrm "$M/_work/normal_orig.png" \
  --out "$M/MCL40_work.glb"

# 4) 渲染验证
cd "$M" && python -m http.server 8848 &
node _work/shot.js _work/v_34L.png "http://127.0.0.1:8848/render_dbg.html?model=MCL40_work.glb&v=$(date +%s)&w=1600&h=1000&az=35&el=18&d=8&exp=1.05" 1600 1000 120000
node _work/shot.js _work/v_left.png "http://127.0.0.1:8848/render_dbg.html?model=MCL40_work.glb&v=$(date +%s)&ortho=1&view=left&span=1.3&w=1600&h=700" 1600 700 120000

# 5) 提升 + 缩略图
cp MCL40.glb MCL40_pre<topic>_backup.glb && cp MCL40_work.glb MCL40.glb && cp MCL40.glb logoref/MCL40.glb
node _work/shot.js _work/thumb_src.png "http://127.0.0.1:8848/render_dbg.html?model=MCL40.glb&v=$(date +%s)&w=1024&h=1024&az=35&el=18&d=7&bg=ff00ff" 1024 1024 120000
python _work/make_thumb.py _work/thumb_src.png preview.png --size=512
```

## 4. 最终文件清单

- `mcl40_model/MCL40.glb`（正式）、`MCL40_work.glb`（同内容工作副本）、`*_backup.glb`（历史版本）
- `mcl40_model/viewer.html`（模型 URL `./MCL40.glb?v=20261221b`）、`preview.png`（512 RGBA）
- `mcl40_model/lib/`（three 0.160 三件套）、`utils/BufferGeometryUtils.js`、`render_dbg.html`
- `mcl40_model/_work/`：`glbio.py uvmap.py atlas_painter.py(原 paint.py) art.py decals.py shot.js render_dbg.html albview.py` + 各验证渲染 `f_*.png / t_*.png / r_*.png`、`uvmaps/`、`src_*.png` 等中间产物
- 参考图：`refs/`、`logoref/`（logoref 版模型+贴图）、`mcl40_skill/MCL40-PBR材质渲染-01.png`
