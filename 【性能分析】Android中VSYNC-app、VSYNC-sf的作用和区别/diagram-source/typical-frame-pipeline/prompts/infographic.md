A polished technical pipeline infographic in Chinese, 16:9 landscape, designed for an Android graphics performance analysis article. This must look like a refined engineering diagram, NOT a wireframe flowchart and NOT a corporate UI. Use a deep charcoal-blue background (#101922) with a subtle grid, thin luminous connector paths, restrained colors, high contrast Noto Sans CJK SC Chinese typography, and no gradients, no 3D, no device mockups, no decorative stock imagery.

Composition: one clear horizontal main flow across the center, six substantial visual stage panels with lightly rounded corners, dark surfaces, subtle border glow, each stage has a minimal line icon and a bold Chinese label. The panels are visually integrated with a continuous circuit-like arrow path, rather than isolated empty boxes. Use colors only by function: blue for application stages, violet for GPU, cyan for buffer transport, amber for SurfaceFlinger, green for display output. Add a compact Perfetto-style three-track timeline across the bottom, composed of solid colored bars that overlap to explain pipelining.

Top-left small title: “一帧从应用到显示器的典型路径”
Under title small subtitle: “不同帧的工作可以流水并行；不表示固定帧数或固定时序”

Main flow, left to right:
1. Blue stage with small event/spark icon. Title: “业务状态变化”  Subtitle: “输入 · 动画 · 数据更新”  Connector label to next: “请求下一帧”
2. Blue stage with a minimal app/window icon. Title: “App UI Thread” Subtitle: “Choreographer · doFrame · traversal” Small line below: “measure · layout · draw”
3. Violet stage with chip/GPU icon. Title: “RenderThread + GPU” Subtitle: “渲染命令 · GPU work” An upward/right small curved but clean callout path with label: “GPU completion fence” toward the SurfaceFlinger stage; this must visually convey asynchronous completion.
4. Cyan stage with queue/stack icon. Title: “BufferQueue” Subtitle: “queueBuffer · 等待消费”
5. Amber stage with layer-stack icon. Title: “SurfaceFlinger” Subtitle: “latchBuffer · commit · composition”
6. Green stage with display/panel icon. Title: “HWC / Display HAL / Panel” Subtitle: “present · scan-out”

Arrows: exactly five clean left-to-right directional arrows between each main stage, labels near the relevant arrows: RenderThread/GPU to BufferQueue “queueBuffer”; BufferQueue to SurfaceFlinger “latchBuffer”; SurfaceFlinger to HWC/Display “present”. The GPU completion fence should be a separate thin violet signal path that reaches SurfaceFlinger before it can consume the buffer. Do not depict that arrow as a strict timing guarantee.

Bottom Perfetto-style timeline: three labeled tracks on dark background, left labels “App · Frame N”, “GPU · Frame N”, “SF · Frame N−1”. Use blue bar on App track labelled “doFrame / traversal”, violet bar on GPU track labelled “GPU work”, amber bar on SF track labelled “latch / composition / present”. Bars should be visibly horizontally offset and overlapping, conveying pipeline concurrency. Place centered annotation below tracks: “不同帧的不同阶段可以并行”.

Bottom-right muted technical footnote: “具体帧：用 FrameTimeline token / flow、buffer、fence、present 验证”

Accuracy constraints: portray this as a typical rendering path only. Do not show numbered VSync periods, fixed milliseconds, “1 frame”, “2 frames”, or claims that doFrame/composite/present occur simultaneously. All Chinese text must be fully legible, exact, and free of garbled characters.
