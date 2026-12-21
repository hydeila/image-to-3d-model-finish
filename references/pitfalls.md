# 踩坑全记录（症状 → 根因 → 处方）

> 所有条目均来自 MCL40 实战（2026-12-20 ~ 12-21）。出怪现象先查这里。

## A. 图生 3D 服务与凭证

| # | 症状 | 根因 | 处方 |
|---|---|---|---|
| A1 | `connect_cloud_service` 反复返回 `authenticated:false`（source `ide-session`）或 "No usable temporary credentials were issued" | 云端临时凭证签发服务未下发凭证——不是网络/额度/登录态问题（重开应用、换网络均无效时） | 停下如实告知用户；稍后/用户重开应用后再试；**绝不伪造模型或伪造 token** |
| A2 | 提交/轮询中途报 token 错误 | `clientTempToken` 有效期仅约 16~30 分钟 | 一个脚本一次跑完 提交→轮询(约 3~4 分钟)→下载；过期就重新取 |
| A3 | 提交返回 `invalid character ' ' in numeric literal` 或参数解析失败 | 用 `curl --data-binary @-` 从 stdin 管道传 ~400KB base64 JSON，请求体被破坏 | 把 body 写入临时文件，`curl --data-binary @file`（`gen_iter.py` 已内置） |
| A4 | 下载 GLB 全部 TLS 超时（curl/浏览器都失败），`nslookup` 得到 `198.18.x.x` | Clash Verge / mihomo 的 TUN 模式（fake-ip + global）劫持了 CDN 域名 | `curl` 先试；失败则 DoH（doh.pub / dns.alidns.com）解析真实 IP → `socket` 绑定物理网卡 IPv4（`ipconfig` 里第一个非 198.18/127 的地址）→ 裸 TLS 带 SNI 发 HTTP GET。真实 IP 每次会变（见过 183.56.147.x、159.75.57.x），**不要写死** |
| A5 | 生成的模型"炸开"成多个分离部件/散架 | 输入是多视图拼图（三视图/九宫格）或一图多车，被识别成多个物体 | **只喂单主体、完整入画的图**；重生成一次即可 |
| A6 | 模型细节简单/前翼实心 | 图生 3D 固有能力上限 | 接受为基线；换 `3.1` + `Normal` + PBR 是最优组合；`3.0` 橙色偏多、字更糊（MCL40 实测） |
| A7 | 贴图文字镜像、拼写乱码（BOIDD / DIIUU / 反字） | 图生 3D 把文字烘焙进贴图时的固有缺陷；换更清晰输入图（PBR 渲染图）能大幅改善（鼻锥/前翼可读）但不能根治（侧箱、引擎罩仍乱码） | 几何验收后停止重生成；文字/涂装走 Phase 4 重画。每次生成约 30 积分，别浪费在"再试一张就好了"上 |
| A8 | 下载回来的文件很小但 JSON 里看起来成功 | CDN 返回了错误页/截断 | 校验 `glb_valid`（前 4 字节 `glTF` 且 >1MB）；失败只看 HTTP 状态不够 |

## B. GLB 结构、坐标与重建

| # | 症状 | 根因 | 处方 |
|---|---|---|---|
| B1 | 换模型后原有坐标全部对不上 | 不同次生成的坐标系不同（旧版 X=车长；MCL40 新版 X=车宽、Y=高、Z=长、车头 +Z） | 每次新模型先 `glbio.py` 打 bbox + 渲染 5 个正交确认轴向，再写任何坐标 |
| B2 | 直接用 POSITION 算出的 bbox/位置与渲染不符 | 原始网格带节点变换（常见：绕 X 轴 90° 四元数 `[0.7071,0,0,0.7071]`，把 (x,y,z) 映成 (x,−z,y)） | 用 `glbio.geometry()`（已乘节点世界矩阵，与 three.js 根空间一致）；`mesh_world_matrix()` 支持 matrix/TRS 节点链 |
| B3 | 用 float 读 indices 导致三角形统计错误 | 索引 accessor `componentType=5125`（UNSIGNED_INT） | 按 accessor 声明的类型读：5121→uint8，5123→uint16，5125→uint32（已内置） |
| B4 | 替换贴图后把 image 索引当 bufferView 索引 → 截出的"图"其实是几何字节（长度像、内容不是 PNG） | `images[i].bufferView` 才是 bufferView 索引，两者编号不通用（MCL40: images 0/1/2 → bufferViews 4/5/6） | 一律 `js["images"][img_idx]["bufferView"]`；`glbio.image_bytes()` 已封装；贴图槽位用 `glbio.tex_indices()` 从材质读 |
| B5 | 改完贴图 GLB 损坏/花屏/长度自相矛盾 | 新 PNG 长度不同，后面的 bufferView 偏移没平移；或 `buffers[0].byteLength` 在 JSON 序列化之后才改（写入的是旧值）；或 JSON/BIN 块没 4 字节对齐 | `glbio.replace_image()` 重建整个 BIN 逐块对齐；`save_glb()` 先更新 `byteLength` 再编码 JSON；保存后读回写自检（内嵌字节 == 新 PNG） |
| B6 | viewer 打开一直"加载中 0%" | `lib/` 或 `utils/BufferGeometryUtils.js` 缺失（GLTFLoader 依赖它）；或用了 `file://` | 保证 `lib/three.module.js`、`lib/GLTFLoader.js`、`lib/OrbitControls.js`、`utils/BufferGeometryUtils.js` 与 `viewer.html` 同级；通过 `python -m http.server` 打开 |
| B7 | 加载很慢/无头渲染超时 | 40~50MB GLB + 4K 贴图解析需要几十秒 | `shot.js` timeout 给 ≥120000ms；不要用短超时误判 |

## C. 无头渲染与验证

| # | 症状 | 根因 | 处方 |
|---|---|---|---|
| C1 | CDP 连不上 `127.0.0.1:<port>` 或 `chrome devtools not reachable` | 系统代理/Clash TUN 把 localhost 请求也接管了 | Chrome 启动参数必须带 `--no-proxy-server`（`shot.js` 已内置） |
| C2 | 改了 GLB 但渲染/查看器还是旧画面 | 浏览器缓存了同名 GLB | 渲染 URL 加 `?v=$(date +%s)`；`viewer.html` 的模型 URL 每次交付递增版本号（如 `?v=20261221b`）；`shot.js` 每次用全新临时 profile 规避 |
| C3 | albedo 投影图与渲染图方向对不上 | albedo top 约定 x 向右、z 向上；`render_dbg` 的 top 视图车头朝下 | 别混用；比对时用 `view=left/right` 与侧视 albedo 对齐 |
| C4 | 浏览器 MCP 会话失效，无法交互验证 | 工具会话断开 | 用 `shot.js`（Node 22 内置 WebSocket 裸 CDP：`Target.createTarget` → `attachToTarget(flatten)` → `Page.navigate` → 轮询 `window.__ready` → `Page.captureScreenshot`）替代，不依赖浏览器 MCP |
| C5 | 截图是空白/模型没加载完 | 页面还没 ready 就截 | 页面在 `requestAnimationFrame` 后再 render 一次并设 `window.__ready=true`；`shot.js` 轮询该标志并额外等 0.5s |

## D. 3D 投影贴花

| # | 症状 | 根因 | 处方 |
|---|---|---|---|
| D1 | 文字整体镜像 + 上下颠倒（前翼 ONEflight） | `plane_decal` 法线取了 `cross(U, X)`，手性反了 | `N = cross(X, U)`：`X`=阅读方向（左→右），`U`=字形向上；`Y=-U`（贴图行向下） |
| D2 | 右侧文字倾斜方向与左侧物理方向不一致 | 右视图坐标 `h = -z` 需要取反倾斜角 | `side_decal` 右侧 `th = -θ`，且 `X.z` 取反；已验证左右从外看都正向 |
| D3 | 右侧文字左右顺序不对/与参考图不符 | 右侧是镜像布局 | 画稿 `rev=True`：元素左右顺序反转、字形不翻；`img_gemini / img_sweep / img_dpworld / img_dropbox` 等支持 rev |
| D4 | 贴花印到了不该出现的面（如顶面/相邻板件） | `depth` 太大穿透多个壳层，或 `ndot` 放行了别的朝向面 | 显式 `x0` + `depth0`（侧壁只包 0.006~0.023）；`ymin/ymax` 限制高度；`ndot` 先 0.28~0.45 再逐步放宽 |
| D5 | `RICHARD MILLE` 字顶溢出到鼻锥顶边 | 贴花深度 0.02 沿 x 穿透到顶面，且 yc 偏高 | 收窄到鼻锥侧壁：`x0=0.058, depth0=0.0065, yc=0.1575, h=0.013, zc=0.215` |
| D6 | 贴花周围残留旧白字/旧乱码，越擦越多 | `bg="auto"` 去原始贴图 `src` 里采中值，把旧字又采了回来 | `_auto_bg` 只采"当前已绘制缓冲" `self.arr`；清理层必须在 decal 之前 |
| D7 | 颜色擦干净了，但斜光下还能看到浮雕旧字 | 法线贴图里还有压印字形 | 每个 decal/清理区把 `nrmap` 压平为 `(128,128,255)`（`flat=True` 默认开） |
| D8 | 大面去乱码后橙色块被误判成碳黑（或反之），出现斑块 | 证据分数 F 在密字区被墨迹压低（thr=0.30） | `force_pad` 用折线 `knots=[(z, halfwidth),...]` 按几何强制橙色带（驾驶舱侧箱垫、尾翼下后甲板、鼻锥 ±w(z)）；`thr` 默认 0.30 不要随意降 |
| D9 | 蓝色赞助块（DP WORLD）被当墨迹擦掉 | 分类里蓝色不算 special | `inpaint_top(..., blue=True)`；`side_cover` 用 `bg_filter="blue"`/`"orange"`/`"dark"` 分色取样 |
| D10 | 荧光绿/黄特殊色（如 VELO 块）被重涂成橙 | 同上 | `_inpaint` 内置 lgreen 保护；清理 `cover` 时避开该区域或 `bg="keep"` |
| D11 | 日志出现 `EMPTY MASK` | 投影区域没有任何 texel 落上（轴/原点/深度/法线条件错） | 打印 `cand` 分位数，核对轴向；`ndot` 放宽；检查 `origin` 是否按 `X/Y/N` 约定算错 |
| D12 | 小字发糊、笔画粘连 | 图集约 2.7 texel/mm，小字 cap 太小或用了细体 | cap ≥ 2.2~2.6mm，用 `arialbd/ariblk`，放大 10~15% 比糊好；`PU=4500`、`SS=2` |
| D13 | 改了 `decals.py` 重跑很慢（90s+） | 每次都全量 | 用 `--only name1,name2` 只重绘改动层；全量用于出正式版 |

## E. 轮胎侧壁字标（极坐标环带）

| # | 症状 | 根因 | 处方 |
|---|---|---|---|
| E1 | 轮胎白字怎么"描"都糊、边缘发毛 | 图集在轮胎区域的纹素密度低，且原图自带一整圈模糊白字 + 抗锯齿脏边，原地改无法变清晰 | **整环重铺**：按干净橡胶像素估底色场 → 覆盖整带旧像素 → 叠 8000 px/m 高分辨率矢量字 → 法线压平（`Canvas._ring` + `img_tire_ring`） |
| E2 | 某侧轮胎字反了/方向错 | 右侧坐标需镜像角度 | `phi = atan2(-sd*dz, dy)`；两侧均"从外看、自顶部顺时针"；字顶朝外：0° PIRELLI 正立、90° 顶朝右、180° P ZERO 倒置、270° 顶朝左 |
| E3 | 文字跨 0°/360° 接缝被切断 | 画稿水平不 wrap | `_paste_wrap` 贴图环绕 + 采样 `u` 模 `IW` 回绕 |
| E4 | 内侧胎壁也被画上字 | 未限制外侧面 | 掩码加 `p.x*sd >= xmin`（MCL40：`xmin≈0.203`，外侧面在 `|x|≈0.22~0.23`） |
| E5 | 底色场发灰/有块状 | 干净橡胶像素太少（阈值太严或带内旧白字占比过高） | 阈值 `lum<105 & spread<30`，24×10 (φ×r) 中值网格 → 扩散补空 → 3×3 均值 → 双线性；打印的 `rubber-base lum≈64` 可作参考 |
| E6 | 轮心坐标不对，环带偏心 | 想当然用了轮毂中心 | 从 `pos` 探针实测定圆心与半径带（MCL40 前轮 `cy=0.086, cz=0.343`，后轮 `0.086, −0.355`；半径带前 `0.0615~0.0848`，后 `0.0625~0.0876`） |

## F. 交付与预览图

| # | 症状 | 根因 | 处方 |
|---|---|---|---|
| F1 | 透明底 `preview.png` 边缘有洋红/暗色毛边 | 直接挖透明 + 普通缩放，半透明边缘混入洋红底或黑底 | 渲染 `bg=ff00ff` → 通道键控出 alpha → 去预乘还原前景色 → 裁切 → 预乘 LANCZOS 缩放到 512（`make_thumb.py`） |
| F2 | 交付后用户仍看到旧模型 | 缓存/旧 tab | `viewer.html` URL 版本号 + 交付时把 `?v=` 一并给用户 |
| F3 | 覆盖正式版后无法回退 | 没备份 | 每次覆盖前 `cp <MODEL>.glb <MODEL>_pre<topic>_backup.glb`；镜像目录（如 `logoref/`）同步 |
| F4 | 预览图里的车很小 / 偏在角落 | 渲染距离太远 | 3/4 视角 `d≈7`、`w=h=1024`，`make_thumb` 自动裁到内容并留 5% 边距 |

## G. 后续做视频（延伸）

- 复用 `render_dbg.html` 的 URL 参数（`az/el/d/fov/w/h/bg/exp`）逐帧截图 → `ffmpeg -framerate 30 -i f_%04d.png -c:v libx264 -pix_fmt yuv420p -crf 16 -movflags +faststart out.mp4`。
- 每帧重开 Chrome 约 1~2 秒/帧；长镜头/60fps 改为常驻 Chrome 只加载一次模型、逐帧 `Runtime.evaluate` 移动相机再 `Page.captureScreenshot`。
- 竖屏 `w=1080&h=1920`；更锐可 2560×1440 或 4K；背景 `bg` 可换纯色。
