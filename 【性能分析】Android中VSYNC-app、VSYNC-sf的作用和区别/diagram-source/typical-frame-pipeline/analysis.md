# 信息结构分析

1. **图的目标**
   - 让读者一眼看清一帧从“业务请求绘制”到“面板扫描输出”的典型数据与控制路径，同时看见 GPU 异步和多帧流水并行。

2. **内容形状**
   - 横向顺序主路径（应用 → GPU → BufferQueue → SurfaceFlinger → HWC/Display → 面板），辅以底部 Perfetto 风格时间轨道说明“阶段可以重叠”。

3. **主元素（6 个）**
   - 业务状态/帧请求
   - App UI Thread / Choreographer
   - RenderThread + GPU
   - BufferQueue
   - SurfaceFlinger
   - HWC / Display HAL / Panel

4. **次级标注**
   - `doFrame`、`queueBuffer`、`GPU fence`、`latchBuffer`、`commit / composition`、`present`、`scan-out`。
   - 顶部标注“典型路径；不表示固定帧数或固定时序”。

5. **Perfetto-style tracks**
   - 底部三条细轨道：App Frame N、GPU Frame N、SF Frame N−1。
   - 利用重叠条表示并行/流水，不写具体毫秒或固定 VSYNC 编号，防止读者把示意图当作精确时序。

6. **取舍**
   - 不画真实硬件/桌面场景，不塞进 EventThread、Scheduler、fence 类型的实现细节。
   - 不用大块空白线框；核心用连续、颜色克制的阶段带和箭头表现，形成适合文章的技术信息图。
