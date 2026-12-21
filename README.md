# image-to-3d-model-finish

从几张高清参考图到**可交付的成品 3D 模型**的可复用技能（WorkBuddy Skill）：
图生 3D 服务调用与验收 → UV 反查世界坐标 → 3D 投影重绘涂装/文字/轮胎字标 → 法线压平 → 无头浏览器回归验证 → 交付 GLB + 可旋转查看器 + 透明底预览图。

本仓库同时包含用该技能完整跑通的实战示例：**McLaren MCL40 F1 车模（`docs/`）**。

> **在线旋转查看模型**：https://hydeila.github.io/image-to-3d-model-finish/viewer.html （GitHub Pages 从 `main` 分支 `/docs` 目录发布）

![preview](docs/preview.png)

## 这个技能解决什么

图生 3D 产出的 GLB，几何通常能用，但**贴图上的赞助商文字几乎必然乱码、镜像、发糊**；反复重新生成既费积分又治标不治本。本技能的核心做法是：

1. **一次只喂一张单体高清图**——多视图拼图会被识别成爆炸图（这是第一次失败的唯一根因）。
2. **几何验收后不再重新生成**，所有文字/涂装问题在贴图上重画。
3. **不直接在 2D 图集上描字**：把每个 texel 用 UV 反查回世界坐标（`scripts/uvmap.py`），再用 3D 投影贴花（正交侧视 / 顶视 / 任意平面 / 极坐标圆环）精确落位。
4. **每个贴花区域同时压平法线贴图**，避免旧的浮雕字形从法线通道透出来。
5. **先清理乱码、再贴新字**；清理层的背景色只采"当前已绘制缓冲"，绝不回采原始图集。
6. 每轮改动后用无头 Chrome 做多视角回归渲染，确认无残留、无溢出、无镜像后再交付。

## 目录结构

```
SKILL.md                      技能主文档：Phase 0–6 全流程 + 十条铁律 + 验证清单
scripts/
  gen_iter.py                 图生 3D 服务提交/轮询/下载（含 TUN 绕过与 @file 修复）
  glbio.py                    GLB 读写、轴向/包围盒/贴图槽位检查、贴图提取
  uvmap.py                    UV → 世界坐标/法线 光栅化（pos/nrm/tri 缓存）
  atlas_painter.py            通用 3D 投影贴花引擎（side/top/plane/inpaint/ring + GLB 重建自检）
  art.py                      矢量文字/图形 → 位图
  shot.js + render_dbg.html   无头 Chrome 多视角渲染
  make_thumb.py               洋红抠底 → 512×512 透明底 preview.png
references/
  pitfalls.md                 踩过的坑全记录（图生3D / GLB结构 / 渲染 / 投影 / 法线 / 轮胎 / 交付）
  decal_cookbook.md           投影数学、坐标约定、参数标定（探针法）、五种投影速查
  example_mcl40_decals.py     MCL40 完整贴花脚本（20+ 品牌、43 个图层）范例
  case_mcl40.md               MCL40 实战复盘：迭代记录、实测几何、可复制命令流水
assets/
  viewer_template.html        three.js 可旋转查看器模板
docs/                         技能产出的成品示例（GitHub Pages 发布目录）
  MCL40.glb                   最终模型（50 万三角面，4096² 贴图）
  viewer.html + lib/          离线/在线可用的 three.js 查看器
  preview.png                 512×512 透明底预览图
```

## 快速使用

**作为 WorkBuddy 技能**：把本仓库内容放到 `~/.workbuddy/skills/image-to-3d-model-finish/`（或安装 `dist` 里的 zip），之后在对话里说"用这几张图生成 3D 模型 / 把模型上的文字修一下"即可触发。

**手动使用**：把 `scripts/` 复制到新项目的 `<模型目录>/_work/`，按 `SKILL.md` 的 Phase 0 → 6 执行；脚本通过 `--dir/--glb/--src/--nrm/--out` 或环境变量 `MODEL_DIR / MODEL_NAME` 定位模型，不写死路径。

**查看 MCL40 示例**：直接打开在线版 https://hydeila.github.io/image-to-3d-model-finish/viewer.html ；或在本地起 HTTP 服务（浏览器直接双击 `viewer.html` 无法加载模型）：

```bash
cd docs
python -m http.server 8848
# 浏览器打开 http://127.0.0.1:8848/viewer.html
```

## 典型工作流（贴图精修阶段）

```bash
# 1) 提取原始贴图，建立 UV→世界坐标映射
python scripts/glbio.py --extract --glb <模型>.glb
python scripts/uvmap.py --size 4096 --glb <模型>.glb

# 2) 写自己的 decals 脚本（参考 references/example_mcl40_decals.py 与 decal_cookbook.md）
#    在 build() 里按图层顺序：清乱码(inpaint/cover) → 贴花(side/top/plane/ring)

# 3) 全量或局部重绘，导出工作版 GLB
python scripts/atlas_painter.py my_decals.py --dir <模型目录> --only tire_fL,richardmille_L

# 4) 无头渲染回归验证
node scripts/shot.js out.png "http://127.0.0.1:8848/render_dbg.html?model=<模型>.glb&w=1280&h=720&az=210&el=12&d=7"

# 5) 验收通过后提升为正式版并生成缩略图
python scripts/make_thumb.py render_magenta.png preview.png
```

## MCL40 示例成果

- 模型：`docs/MCL40.glb`（约 43 MB，单网格 305,701 顶点 / 500,000 三角，3 张 4096² 贴图：normal / baseColor / metallicRoughness）
- 涂装：迈凯伦橙 + 碳纤维黑 + 诺里斯/皮亚斯特里车号、OKX、Google、Dell、RICHARD MILLE、ONEflight、Pirelli 等全套赞助商与轮胎侧壁字标（PIRELLI / P ZERO），全部经 3D 投影重绘并压平法线残留。
- 详细迭代过程与实测数值见 [`references/case_mcl40.md`](references/case_mcl40.md)。

## 说明

- 本仓库仅包含技能本体与示例成品；生成过程中的中间图集、备份 GLB、调试渲染未纳入版本管理（见 `.gitignore`）。
- MCL40 为迈凯伦车队 2026 赛季 F1 赛车，示例模型为基于公开参考图的粉丝向还原，相关商标归各自权利人所有。
