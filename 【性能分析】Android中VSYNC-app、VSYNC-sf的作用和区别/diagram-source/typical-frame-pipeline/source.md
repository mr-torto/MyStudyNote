用户请求：为《Android 13 AOSP 中 VSYNC-app、VSYNC-sf 与 appSf connection：作用、边界和 Perfetto 分析方法》中“3. 一帧从应用到显示器的典型路径”替换现有 ASCII 线框流程图，制作一张美观、专业、技术准确的可视化信息图并嵌入 Markdown。

原段落要表达的事实：
- 这是固定刷新率下的典型路径，不是固定“1 帧”或“2 帧”时延公式。
- 起点是业务状态变化、输入或动画；产生 invalidate/requestLayout/Compose recomposition/FrameCallback。
- Choreographer#doFrame 处理 input、animation、traversal，并触发 View measure/layout/draw。
- RenderThread 和 GPU 渲染；GPU 完成通过 fence 体现。
- 生产者 queueBuffer 到 BufferQueue；SurfaceFlinger latchBuffer 后完成 commit、composition、HWC present。
- 最终经过 Display HAL / panel scan-out。
- 不同帧阶段可并行：应用、GPU 和 SF 不必属于同一帧或同一显示周期。
- 必须避免暗示“固定帧数”“严格同步”“composite 开始等于 VSYNC 到达”。
