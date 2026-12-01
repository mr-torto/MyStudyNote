# -*- coding: utf-8 -*-
"""为文章生成机制示意图，不包含未经测量的基准数据。"""
import os

import plotly.graph_objects as go

HERE = os.path.dirname(os.path.abspath(__file__))
CHART_DIR = os.path.join(HERE, "charts")
os.makedirs(CHART_DIR, exist_ok=True)

BG = "#ffffff"
BLUE = "#2563eb"
ORANGE = "#f59e0b"
GREEN = "#10b981"
RED = "#ef4444"
GRAY = "#64748b"
FONT = dict(family="PingFang SC, Microsoft YaHei, sans-serif", size=14, color="#1f2937")


def save(fig, name, height=520):
    fig.update_layout(height=height, font=FONT, paper_bgcolor=BG, plot_bgcolor=BG)
    fig.write_html(os.path.join(CHART_DIR, f"{name}.html"), include_plotlyjs="cdn")
    fig.write_image(os.path.join(CHART_DIR, f"{name}.png"), width=900, height=height, scale=2)


def add_box(fig, x, y, title, text, color, width=0.2, height=0.2):
    fig.add_shape(
        type="rect", x0=x - width / 2, x1=x + width / 2,
        y0=y - height / 2, y1=y + height / 2,
        fillcolor=color, line=dict(color="#ffffff", width=2), opacity=0.95,
    )
    fig.add_annotation(
        x=x, y=y, text=f"<b>{title}</b><br>{text}", showarrow=False,
        align="center", font=dict(size=13, color="#ffffff"),
    )


# 图1：上下文来源示意。各模块没有比例含义。
fig1 = go.Figure()
items = [
    (0.16, "项目指令", "CLAUDE.md<br>Rules / Skills", ORANGE),
    (0.39, "会话历史", "用户消息<br>Agent 回复", BLUE),
    (0.62, "工具信息", "工具定义<br>工具调用结果", RED),
    (0.85, "当前任务", "本轮输入<br>输出预留", GREEN),
]
for x, title, text, color in items:
    add_box(fig1, x, 0.62, title, text, color, width=0.2, height=0.28)
    fig1.add_annotation(x=x, y=0.35, ax=x, ay=0.49, text="", showarrow=True,
                        arrowhead=2, arrowwidth=2, arrowcolor=GRAY)
add_box(fig1, 0.5, 0.22, "本轮上下文", "由客户端按当前状态构造<br>实际占用随任务与版本变化", GRAY, width=0.56, height=0.2)
fig1.update_layout(
    title="图1  Claude Code 本轮上下文的主要来源（机制示意，非占比统计）",
    xaxis=dict(visible=False, range=[0, 1]), yaxis=dict(visible=False, range=[0, 1]),
    margin=dict(t=70, b=20, l=20, r=20),
)
save(fig1, "chart_context_composition")


# 图2：长会话的变化路径。纵轴只表示相对趋势。
rounds = list(range(1, 13))
without_management = [1.0, 1.4, 2.0, 2.8, 3.9, 5.2, 6.8, 8.6, 10.7, 13.0, 15.6, 18.5]
with_compaction = [1.0, 1.4, 2.0, 2.8, 1.8, 2.5, 3.4, 4.5, 2.6, 3.4, 4.3, 5.4]
with_isolation = [1.0, 1.2, 1.5, 1.8, 1.3, 1.6, 1.9, 2.2, 1.5, 1.8, 2.1, 2.4]
fig2 = go.Figure()
fig2.add_trace(go.Scatter(x=rounds, y=without_management, name="持续保留大量原始输出",
                          line=dict(color=RED, width=3)))
fig2.add_trace(go.Scatter(x=rounds, y=with_compaction, name="定期压缩",
                          line=dict(color=ORANGE, width=3, dash="dash")))
fig2.add_trace(go.Scatter(x=rounds, y=with_isolation, name="压缩 + 子代理隔离",
                          line=dict(color=GREEN, width=3, dash="dot")))
fig2.update_layout(
    title="图2  不同上下文管理方式下的相对变化（机制示意，非性能基准）",
    xaxis_title="任务推进阶段", yaxis_title="主上下文相对规模（无单位）",
    yaxis=dict(showticklabels=False), legend=dict(x=0.02, y=0.98),
    margin=dict(t=70, b=50, l=60, r=30),
)
save(fig2, "chart_rounds_growth")


# 图3：四层管理策略。
fig3 = go.Figure()
layers = [
    ("交接层", "feature list + progress + Git\n跨会话恢复任务状态", GREEN),
    ("分层加载层", "Skills 按需加载\n减少常驻指令", ORANGE),
    ("隔离层", "Sub-agent 独立上下文\n主会话只接收结果", BLUE),
    ("压缩层", "/compact / 自动压缩\n释放当前窗口空间", RED),
]
for index, (title, text, color) in enumerate(layers):
    y = 0.84 - index * 0.22
    add_box(fig3, 0.5, y, title, text, color, width=0.78, height=0.16)
fig3.update_layout(
    title="图3  四层上下文管理策略：每一层解决不同问题",
    xaxis=dict(visible=False, range=[0, 1]), yaxis=dict(visible=False, range=[0, 1]),
    margin=dict(t=70, b=20, l=20, r=20),
)
save(fig3, "chart_four_layers")


# 图4：Sub-agent 结果回传链路。
fig4 = go.Figure()
add_box(fig4, 0.13, 0.56, "主 Agent", "定义任务边界<br>提供必要背景", BLUE, width=0.2, height=0.26)
add_box(fig4, 0.39, 0.56, "Agent 工具", "创建独立调用<br>传递任务说明", GRAY, width=0.2, height=0.26)
add_box(fig4, 0.65, 0.56, "Sub-agent", "独立上下文中<br>搜索、读取、分析", ORANGE, width=0.2, height=0.26)
add_box(fig4, 0.87, 0.56, "最终响应", "结论 + 证据位置<br>作为工具结果返回", GREEN, width=0.2, height=0.26)
for x0, x1 in [(0.23, 0.29), (0.49, 0.55), (0.75, 0.77)]:
    fig4.add_annotation(x=x1, y=0.56, ax=x0, ay=0.56, text="", showarrow=True,
                        arrowhead=2, arrowwidth=2, arrowcolor=GRAY)
fig4.add_annotation(
    x=0.5, y=0.2,
    text="中间工具输出留在子上下文；默认共享项目文件系统，写操作仍需协调",
    showarrow=False, font=dict(size=14, color="#334155"),
)
fig4.update_layout(
    title="图4  Sub-agent 如何把探索结论带回主上下文",
    xaxis=dict(visible=False, range=[0, 1]), yaxis=dict(visible=False, range=[0, 1]),
    margin=dict(t=70, b=20, l=20, r=20),
)
save(fig4, "chart_before_after")

print("图表已生成至:", CHART_DIR)
