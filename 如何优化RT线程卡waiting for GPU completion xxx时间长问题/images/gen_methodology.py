#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新生成 case-locate-methodology.png - 清晰的方法论流程图"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.font_manager import FontProperties
import platform

# 中文字体
if platform.system() == 'Darwin':
    plt.rcParams['font.sans-serif'] = ['PingFang SC', 'Heiti SC', 'Arial Unicode MS']
else:
    plt.rcParams['font.sans-serif'] = ['Noto Sans CJK SC', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

fig, ax = plt.subplots(figsize=(14, 12))
fig.patch.set_facecolor('#1a1a2e')
ax.set_facecolor('#1a1a2e')
ax.set_xlim(0, 14)
ax.set_ylim(0, 24)
ax.axis('off')

# 颜色定义
C_START  = '#e74c3c'   # 起点(红)
C_STEP   = '#3498db'   # 常规步骤(蓝)
C_ACTION = '#9b59b6'   # 动作(紫)
C_DECIDE = '#f39c12'   # 判断(橙)
C_HIT    = '#2ecc71'   # 命中/成功(绿)
C_FIX    = '#1abc9c'   # 方案(青)
C_END    = '#e67e22'   # 结束/沉淀
C_ARROW  = '#888'
C_ARROW_YES = '#2ecc71'
C_ARROW_NO  = '#e74c3c'

def box(cx, cy, w, h, text, fc, tc='white', fs=10, weight='bold'):
    """圆角矩形"""
    b = patches.FancyBboxPatch((cx - w/2, cy - h/2), w, h,
                                boxstyle="round,pad=0.15",
                                facecolor=fc, edgecolor='white', linewidth=0.6, alpha=0.95)
    ax.add_patch(b)
    ax.text(cx, cy, text, fontsize=fs, ha='center', va='center', color=tc,
            fontweight=weight, linespacing=1.35)

def diamond(cx, cy, w, h, text, fc, tc='white', fs=9):
    """菱形判断"""
    pts = [[cx, cy + h/2], [cx + w/2, cy], [cx, cy - h/2], [cx - w/2, cy]]
    d = patches.Polygon(pts, facecolor=fc, edgecolor='white', linewidth=0.8, alpha=0.95)
    ax.add_patch(d)
    ax.text(cx, cy, text, fontsize=fs, ha='center', va='center', color=tc,
            fontweight='bold', linespacing=1.3)

def arrow(x1, y1, x2, y2, color=C_ARROW, label='', label_pos=0.5, label_offset=(0.25, 0), lw=1.6, style='-'):
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle='->', color=color, lw=lw, linestyle=style))
    if label:
        mx = x1 + (x2 - x1) * label_pos + label_offset[0]
        my = y1 + (y2 - y1) * label_pos + label_offset[1]
        ax.text(mx, my, label, fontsize=8.5, color=color, ha='center', va='center', fontweight='bold',
                bbox=dict(boxstyle='round,pad=0.15', facecolor='#1a1a2e', edgecolor='none'))

# 标题
ax.text(7, 23.3, '曲线定位完整闭环：从「卡 GPU」到「命中根因 + 方案落地」',
        fontsize=14, ha='center', color='white', fontweight='bold')

# ========== 阶段 1：建立基线 ==========
box(7, 22.0, 8.5, 0.9, '① 已确认卡 GPU：SF waiting for GPU completion / RT dequeueBuffer 变长', C_START, fs=10)
arrow(7, 21.55, 7, 20.95)

box(7, 20.4, 6, 0.9, '② 圈定页面 + 触发操作', C_STEP)
arrow(7, 19.95, 7, 19.35)

box(7, 18.8, 7, 0.9, '③ 抓 trace 建立基线\n（wait fence 时长 / 掉帧数 / 帧率）', C_STEP, fs=9.5)
arrow(7, 18.35, 7, 17.75)

# ========== 阶段 2：效果分类实验 ==========
box(7, 17.2, 10, 1.0,
    '④ 按高风险效果分类\nblur / 阴影 / 半透明 / 过度绘制 / 大图 / 自定义绘制 / 合成',
    C_ACTION, fs=9.5)
arrow(7, 16.7, 7, 16.05)

box(7, 15.5, 6.5, 0.9, '⑤ 按类别做单变量开关实验', C_ACTION)
arrow(7, 15.05, 7, 14.4)

# 判断 1
diamond(7, 13.6, 4.5, 1.6, 'wait fence\n是否明显下降？', C_DECIDE, fs=9)

# 否 → 回到第五步
arrow(4.75, 13.6, 1.5, 13.6, color=C_ARROW_NO, label='否', label_pos=0.5, label_offset=(0, 0.35))
arrow(1.5, 13.6, 1.5, 15.5, color=C_ARROW_NO)
arrow(1.5, 15.5, 3.75, 15.5, color=C_ARROW_NO, label='换下一类效果继续', label_pos=0.5, label_offset=(0, 0.35))

# 是 → 继续
arrow(7, 12.8, 7, 12.15, color=C_ARROW_YES, label='是', label_pos=0.5, label_offset=(0.3, 0))

# ========== 阶段 3：子模块下钻 ==========
box(7, 11.6, 4.5, 0.9, '⑥ 命中效果类别', C_HIT)
arrow(7, 11.15, 7, 10.5)

box(7, 9.95, 8.5, 0.9,
    '⑦ 页面内二分子模块：顶部 / 列表 item / 弹窗层 / 视频叠层',
    C_STEP, fs=9.5)
arrow(7, 9.5, 7, 8.85)

# 判断 2
diamond(7, 8.05, 5, 1.6, '是否收敛到\n具体子 View / 组件？', C_DECIDE, fs=9)

# 否 → 继续拆
arrow(4.5, 8.05, 1.2, 8.05, color=C_ARROW_NO, label='否', label_pos=0.5, label_offset=(0, 0.35))
arrow(1.2, 8.05, 1.2, 9.95, color=C_ARROW_NO)
arrow(1.2, 9.95, 2.75, 9.95, color=C_ARROW_NO, label='隐藏局部 View 再对比', label_pos=0.5, label_offset=(0, 0.35))

# 是 → 继续下钻
arrow(7, 7.25, 7, 6.65, color=C_ARROW_YES, label='是', label_pos=0.5, label_offset=(0.3, 0))

box(7, 6.1, 8.5, 0.9,
    '⑧ 下钻具体属性：圆角 / 阴影半径 / blur 半径 / 图片尺寸 / saveLayer',
    C_ACTION, fs=9)
arrow(7, 5.65, 7, 5.05)

# 判断 3
diamond(7, 4.25, 5.2, 1.6, '单属性回退能否\n恢复 wait fence？', C_DECIDE, fs=9)

# 否 → 回到子模块再拆
arrow(9.6, 4.25, 12.7, 4.25, color=C_ARROW_NO, label='否', label_pos=0.5, label_offset=(0, 0.35))
arrow(12.7, 4.25, 12.7, 9.95, color=C_ARROW_NO)
arrow(12.7, 9.95, 11.25, 9.95, color=C_ARROW_NO, label='属性非主因，回⑦继续', label_pos=0.5, label_offset=(0, 0.35))

# 是 → 确认根因
arrow(7, 3.45, 7, 2.85, color=C_ARROW_YES, label='是', label_pos=0.5, label_offset=(0.3, 0))

# ========== 阶段 4：方案 + 验收 ==========
box(7, 2.3, 5, 0.9, '⑨ 确认根因', C_HIT)
arrow(4.5, 2.3, 3.3, 2.3)

box(1.9, 2.3, 2.8, 0.9, '⑩ 输出低成本方案\n预计算 / 缓存 / 降采样', C_FIX, fs=8.5)
arrow(1.9, 1.85, 1.9, 1.25)

box(1.9, 0.75, 3.2, 0.9, '⑪ 灰度或本地落地方案', C_FIX, fs=9)

# 从⑪ 到 ⑫
arrow(3.5, 0.75, 6.35, 0.75)

box(7.9, 0.75, 5.4, 0.9,
    '⑫ 再抓 trace 验收\n（wait fence / 掉帧 / 帧率 / 视觉）',
    C_STEP, fs=8.5)
arrow(10.6, 0.75, 11.85, 0.75)

diamond(12.7, 0.75, 1.5, 1.4, '通过？', C_DECIDE, fs=8)

# 否 → 调整方案
arrow(12.7, 1.45, 12.7, 2.3, color=C_ARROW_NO)
arrow(12.7, 2.3, 9.75, 2.3, color=C_ARROW_NO, label='方案调整或换方向', label_pos=0.5, label_offset=(0, 0.35))

# 通过 → 沉淀
arrow(13.5, 0.75, 13.85, 0.75, color=C_ARROW_YES)
ax.text(13.7, 0.35, '通过', fontsize=8, color=C_ARROW_YES, ha='center', fontweight='bold')

# 由于右边空间不足，把沉淀放在右侧顶部区域，通过弯箭头连
# 更清晰的做法：在图右下加"沉淀"框
box(12.4, -0.5, 3.0, 0.85, '⑬ 沉淀性能开关\n形成回归基线', C_END, fs=8.5)
# 从通过 → 沉淀
ax.annotate('', xy=(12.4, -0.15), xytext=(12.7, 0.05),
            arrowprops=dict(arrowstyle='->', color=C_ARROW_YES, lw=1.6))

# ========== 侧边说明 ==========
ax.text(0.3, 22.0, '起点', fontsize=8.5, color=C_START, ha='left', fontweight='bold')
ax.text(0.3, 20.4, '定位', fontsize=8.5, color=C_STEP, ha='left', fontweight='bold')
ax.text(0.3, 17.2, '实验', fontsize=8.5, color=C_ACTION, ha='left', fontweight='bold')
ax.text(0.3, 11.6, '命中', fontsize=8.5, color=C_HIT, ha='left', fontweight='bold')
ax.text(0.3, 2.3,  '方案', fontsize=8.5, color=C_FIX, ha='left', fontweight='bold')
ax.text(0.3, -0.5, '沉淀', fontsize=8.5, color=C_END, ha='left', fontweight='bold')

# 图例
legend_x, legend_y = 11, 22.5
ax.add_patch(patches.Rectangle((legend_x-0.15, legend_y-1.55), 3.15, 2.0,
             facecolor='#0d0d1a', edgecolor='#444', linewidth=0.6, alpha=0.9))
ax.text(legend_x+1.35, legend_y+0.15, '箭头说明', fontsize=9, color='white',
        ha='center', fontweight='bold')
ax.annotate('', xy=(legend_x+0.5, legend_y-0.35), xytext=(legend_x+0.1, legend_y-0.35),
            arrowprops=dict(arrowstyle='->', color=C_ARROW_YES, lw=1.5))
ax.text(legend_x+0.6, legend_y-0.35, '是 / 通过', fontsize=8, color=C_ARROW_YES, va='center')
ax.annotate('', xy=(legend_x+0.5, legend_y-0.85), xytext=(legend_x+0.1, legend_y-0.85),
            arrowprops=dict(arrowstyle='->', color=C_ARROW_NO, lw=1.5))
ax.text(legend_x+0.6, legend_y-0.85, '否 / 回退', fontsize=8, color=C_ARROW_NO, va='center')
ax.annotate('', xy=(legend_x+0.5, legend_y-1.35), xytext=(legend_x+0.1, legend_y-1.35),
            arrowprops=dict(arrowstyle='->', color=C_ARROW, lw=1.5))
ax.text(legend_x+0.6, legend_y-1.35, '流程流转', fontsize=8, color=C_ARROW, va='center')

plt.tight_layout()
out = '/Users/yiyanggui/Documents/文稿 - 伊扬贵的MacBook Pro/文章/如何优化RT线程卡waiting for GPU completion xxx时间长问题/images/case-locate-methodology.png'
plt.savefig(out, dpi=160, bbox_inches='tight', facecolor='#1a1a2e')
plt.close()
print("Done: case-locate-methodology.png")
