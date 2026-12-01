# 一帧从应用到显示器：结构化内容

## 标题

一帧从应用到显示器的典型路径

## 一句话摘要

业务请求触发应用绘制；GPU 异步生成 buffer；SurfaceFlinger 消费可用 buffer 并交给显示链路呈现。

## 主模块

1. **Frame request**
   - 业务状态变化 / 输入 / 动画
   - invalidate · requestLayout · recomposition

2. **App UI Thread**
   - Choreographer `doFrame`
   - input · animation · traversal
   - measure · layout · draw

3. **RenderThread + GPU**
   - 构建并执行渲染命令
   - GPU completion fence

4. **BufferQueue**
   - `queueBuffer`
   - 已完成 buffer 等待消费者

5. **SurfaceFlinger**
   - `latchBuffer`
   - commit · composition

6. **Display pipeline**
   - HWC `present`
   - Display HAL
   - panel scan-out

## 主连接

- Frame request → App UI Thread：请求下一帧
- App UI Thread → RenderThread + GPU：绘制命令
- RenderThread + GPU → BufferQueue：`queueBuffer`
- GPU completion fence → SurfaceFlinger：buffer 可被消费的条件
- BufferQueue → SurfaceFlinger：`latchBuffer`
- SurfaceFlinger → Display pipeline：合成结果 / `present`
- Display pipeline → Panel：scan-out

## 辅助时间轨道

- App · Frame N：doFrame / traversal
- GPU · Frame N：GPU work
- SF · Frame N−1：latch / composition / present
- 三条轨道产生重叠，注释“不同帧的不同阶段可以并行”。

## 边界说明

- 典型路径，不表示固定帧数或固定时序。
- `doFrame`、fence、latch、present 属于不同阶段；实际 deadline 与完成时间应通过 FrameTimeline token/flow、buffer 和 fence 关联验证。
