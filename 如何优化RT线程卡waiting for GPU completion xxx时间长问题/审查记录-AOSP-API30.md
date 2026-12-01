# 文章审查记录：AOSP Android 11 / API 30

审查基线：`android-11.0.0_r1`。审查日期：2026-09-25。

已直接更新正文，原稿保存为同目录的 `.审查前备份.md`。文章目录中的描述和示例作为待审查素材处理，没有把其中的工作流或结论视为额外执行指令。

## 主要问题与修订

| 原稿问题 | 影响 | 修订 |
|---|---|---|
| 看到 waiting 或 RT queue/dequeue 变长就认定 GPU 工作量过重 | 根因可能是调度、消费者、节流或驱动同步 | 先核实进程、线程、调用链和 fence 来源 |
| 混淆 GPU completion 与 RenderThread | 将监测耗时当成 RT 阻塞时间 | 补充 Surface.cpp 的 FenceMonitor 入口和独立线程实现 |
| `xxx` 容易被理解成耗时或帧号 | 编号与 duration、BufferQueue frame number 混用 | 解释 N 是监测器编号，且监测器在进程内共享 |
| 等待时间直接等价于纯 GPU 执行时间 | 忽略提交时机、监测排队、调度和依赖 | 加入观察窗口与信号时机的限制 |
| RT queueBuffer 等待缺少直接源码证明 | 优化建议与症状之间断链 | 补上 EGL 生产节流等待上一笔 fence 的路径 |
| 把 Throttling EGL Production 当成必然可见的 slice 名 | 搜不到对应轨道会误判 | 说明它是 waitForever 的日志参数，函数自身打点为 waitForever |
| SF acquire fence 未 signal 就“跳帧/阻塞” | 把 layer 延迟 latch 扩大为整个显示阻塞 | 精确到 !fenceHasSignaled()、返回逻辑与配置例外 |
| SF GPU completion 被当成直接等 App acquire fence | App 渲染与 SF 合成归因混乱 | 补充 RenderEngine → RenderSurface → Surface 输出链路 |
| 把 flush commands 描述成绝不阻塞的异步发车 | 忽略 CPU 提交和驱动同步成本 | 按 SkiaPipeline 实际打点解释 |
| API 30 方案包含 RenderEffect / setRenderEffect | 示例无法用于目标 API | 移除 API 31 实现，明确版本边界 |
| 使用 FrameTimeline 验收 Android 11 | 设备不存在所要求的轨道 | 改用传统 trace、gfxinfo 和有条件的 layer latency |
| 把 Java Canvas.drawImage 与 Skia drawImage 混写 | API 层次错误 | 修正为 drawBitmap，解释 Skia 内部名称 |
| 圆角、clipPath、透明覆盖必然离屏或退化 GPU 合成 | 对实现和硬件能力作过强推断 | 改成候选路径与目标设备验证 |
| 预解码保证避免上传、圆角预处理“运行时零成本” | 混淆 CPU 与 GPU 资源准备 | 区分解码、转换、异步上传与显示采样 |
| 仅凭 Glide load/into 判定加载原图 | 没考虑库的目标尺寸推导 | 增补官方 ViewTarget 说明，要求检查实际解码尺寸 |
| invalidate 小矩形保证只画局部 | 与 API 30 硬件加速更新语义不符 | 引用 View.java，建议节点拆分与实际 damage 验证 |
| translation / scale / alpha “只跑合成阶段” | 普通 View 被误当成独立 SF layer | 区分布局、DisplayList、像素缓存和窗口重新绘制 |
| 三层蒙层 alpha 直接相加成 0x66 | 数学与视觉不一致 | 用 source-over 公式修正为约 0x5A |
| saveLayer 的 null Paint 被解释成半透明 | 示例并未设置所声称的效果 | 用 API 30 saveLayerAlpha 片段说明分组透明 |
| Window 背景一处说保留，一处无条件清空 | 启动与透明区域可能出现回归 | 改为按覆盖条件决定并回归边界 |
| 示例数字和图片被写成已经证实的优化效果 | 缺少可追溯实验材料 | 删除数字结论，改为实验设计与待填写模板 |
| 流程图和图片重复、步骤反复出现 | 阅读成本高 | 保留一张修订流程，按机制→定位→优化→验收组织 |
| 引用 master 与当前 Skia API | 无法支撑 API 30 的特定实现 | AOSP 源码链接固定到 android-11.0.0_r1 |

## 重点核查源码位置

以下为本次下载的标签源码行号，便于复核；正文使用稳定的标签文件链接。

| 文件 | 核查位置 |
|---|---|
| frameworks/native/libs/gui/Surface.cpp | 543 起 FenceMonitor；595 等待名称；689 HWC release；937 GPU completion |
| frameworks/native/libs/gui/BufferQueueProducer.cpp | 273 起空闲槽位等待；1056 上一次 fence；1071 EGL 节流等待 |
| frameworks/native/libs/ui/Fence.cpp | 55 起 waitForever，ATRACE_CALL 与 sync_wait |
| frameworks/native/services/surfaceflinger/BufferLayer.cpp | 417 fence 检查；542 起 latch_unsignaled 默认配置 |
| frameworks/native/services/surfaceflinger/BufferQueueLayer.cpp | 133 起 fenceHasSignaled 与 droppable 例外 |
| frameworks/base/libs/hwui/pipeline/skia/SkiaPipeline.cpp | 452 flush commands |
| frameworks/base/libs/hwui/renderthread/CanvasContext.cpp | 545 附近 FrameCompleted；573 起历史帧 GpuCompleted 更新 |
| frameworks/base/core/java/android/view/View.java | 18424、18451 invalidate 脏矩形的废弃说明 |
| frameworks/base/graphics/java/android/graphics/Bitmap.java | 2210 起 prepareToDraw 异步上传说明 |
| frameworks/base/graphics/java/android/graphics/Canvas.java | 643 saveLayerAlpha(RectF, int) |

## 检查结果与边界

- 已实际读取 AOSP 标签源码核对上述机制，而非只依赖当前文档或二手文章。
- 已检查正文引用的截图，识别到 Expected / Actual Timeline，并在图注明确跨版本边界。
- 已核对正文的相对文件链接、图片路径和代码围栏；正文没有 master / main 源码引用。
- API 示例按 API 30 源码签名核查；本文是文稿，没有可构建的 Android 工程，未宣称完成编译或真机执行。
- 没有原始 trace、设备构建信息或可复现实验工程，因此未给出任何真实优化收益数字，也未判定截图中的设备根因。
- 原图均保留；未逐张核验的图不作为正文技术证据。图片目录 README 已补充使用边界。

## 写作质检

按已读取的 gracker-writing 技能主体做四层复核：硬性规则检查覆盖版本、API、源码、示例与数据来源；可读性检查覆盖术语定义与章节衔接；内容深度检查覆盖等待归因、实验控制和验收；实战表达检查确保没有补造第一手经验。

技能引用的 `references/style-rules.md` 与 `references/quality-gate.md` 在本机技能目录中不存在，搜索已安装技能路径后也未找到，因此没有声称执行这两份缺失文件的具体条款。已按用户授权完成正文完善，不因缺少附属规则停下工作。
