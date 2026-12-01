# 图面文案

Card 01:

- 主标题：一帧从应用到显示器的典型路径
- 副标题：不同帧的工作可以流水并行；不表示固定帧数或固定时序
- 模块 1：业务状态变化 / 输入 / 动画
- 模块 1 标签：请求下一帧
- 模块 2：App UI Thread
- 模块 2 标签：Choreographer · doFrame · traversal
- 模块 3：RenderThread + GPU
- 模块 3 标签：渲染命令 · GPU work
- 模块 3 标注：GPU completion fence
- 模块 4：BufferQueue
- 模块 4 标签：queueBuffer · 等待消费
- 模块 5：SurfaceFlinger
- 模块 5 标签：latchBuffer · commit · composition
- 模块 6：HWC / Display HAL / Panel
- 模块 6 标签：present · scan-out
- 时间轨道 1：App · Frame N
- 时间轨道 2：GPU · Frame N
- 时间轨道 3：SF · Frame N−1
- 时间轨道说明：不同帧的不同阶段可以并行
- 脚注：用 FrameTimeline token / flow、buffer、fence 和 present 验证具体帧

文案自检：

- 重复标题：无。
- 泛标题：无；标题说明对象和路径。
- 无依据判断：无；“典型路径”和“非固定时序”明确限制结论范围。
- AI 味/编辑语：无。
