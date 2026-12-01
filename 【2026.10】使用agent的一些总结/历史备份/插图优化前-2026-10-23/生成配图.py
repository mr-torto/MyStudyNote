"""生成公众号插图。PNG 用于发布，SVG 保留可编辑文字与图形。"""
from pathlib import Path
from html import escape
from PIL import Image, ImageDraw, ImageFont
import math

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '配图'
FONT = '/System/Library/Fonts/Hiragino Sans GB.ttc'
BOLD = '/System/Library/Fonts/STHeiti Medium.ttc'
BG, INK, MUTED = '#F5F7F4', '#183B36', '#5D726A'
GREEN, PALE, BLUE, AMBER, RED = '#227461', '#E6F0E9', '#E8EFF7', '#FFF1DC', '#A64E3D'

class Canvas:
    def __init__(self, h, num, title, subtitle):
        self.h = h
        self.im = Image.new('RGB', (1080, h), BG)
        self.d = ImageDraw.Draw(self.im)
        self.svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="{h}" viewBox="0 0 1080 {h}">', f'<rect width="1080" height="{h}" fill="{BG}"/>']
        self.rect(56, 50, 214, 100, GREEN, r=12)
        self.text(79, 54, '实战 ' + num, 30, '#FFFFFF')
        self.text(56, 125, title, 56, bold=True)
        self.text(56, 212, subtitle, 34, MUTED)
        self.line([(56, h-77), (1024, h-77)], '#CEDCD4', 2)
        self.text(56, h-59, '日常 Agent 使用总结  /  流程与案例示意', 28, MUTED)

    def rect(self, x, y, x2, y2, fill, outline=None, r=20, width=2):
        self.d.rounded_rectangle((x,y,x2,y2), r, fill=fill, outline=outline, width=width)
        self.svg.append(f'<rect x="{x}" y="{y}" width="{x2-x}" height="{y2-y}" rx="{r}" fill="{fill}" stroke="{outline or "none"}" stroke-width="{width}"/>')

    def text(self, x, y, t, size=40, color=INK, bold=False):
        font = ImageFont.truetype(BOLD if bold else FONT, size)
        self.d.text((x,y), t, font=font, fill=color, anchor='lt')
        self.svg.append(f'<text x="{x}" y="{y}" dominant-baseline="text-before-edge" font-family="Hiragino Sans GB,PingFang SC,Microsoft YaHei,sans-serif" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{escape(t)}</text>')

    def line(self, pts, fill=GREEN, width=4):
        self.d.line(pts, fill=fill, width=width, joint='curve')
        self.svg.append(f'<polyline points="{" ".join(str(x)+","+str(y) for x,y in pts)}" fill="none" stroke="{fill}" stroke-width="{width}" stroke-linejoin="round"/>')

    def arrow(self, pts, fill=GREEN, width=5):
        self.line(pts, fill, width)
        x,y = pts[-1]; px,py = pts[-2]
        a = math.atan2(y-py,x-px)
        tri = [(x,y),(x-17*math.cos(a-.55),y-17*math.sin(a-.55)),(x-17*math.cos(a+.55),y-17*math.sin(a+.55))]
        self.d.polygon(tri, fill)
        self.svg.append(f'<polygon points="{" ".join(str(x)+","+str(y) for x,y in tri)}" fill="{fill}"/>')

    def card(self, y, title, desc, fill='#FFFFFF', x=56, w=968, h=132):
        self.rect(x,y,x+w,y+h,fill)
        self.text(x+30,y+23,title,43,bold=True)
        for n, row in enumerate(desc.split('\n')):
            self.text(x+30,y+83+n*47,row,35,MUTED)

    def save(self, name):
        OUT.mkdir(exist_ok=True)
        self.im.save(OUT/(name+'.png'))
        (OUT/(name+'.svg')).write_text('\n'.join(self.svg)+ '\n</svg>',encoding='utf-8')

def bug():
    c=Canvas(1870,'05','一个问题单，怎么走到释放','对齐问题版本，再结合 CodeGraph 分析')
    c.card(290,'01  读问题单，确认现场','现象 · 安装包版本 · 日志 · 复现步骤')
    c.arrow([(540,425),(540,450)])
    c.card(455,'02  锁定项目分支与 Git 提交','源码与 CodeGraph 索引对应同一版本',BLUE)
    c.arrow([(540,590),(540,615)])
    c.card(620,'03  查历史，选择排查入口','卡顿 / 显示 / 性能 / 稳定性',PALE)
    c.arrow([(540,755),(540,780)])
    c.card(785,'04  用 CodeGraph 追踪关系','调用 / 引用 / 依赖 + 日志 / trace',BLUE)
    c.arrow([(540,920),(540,945)])
    c.card(950,'05  确认原因，修改代码','根因依据 · 修改范围 · 受影响调用方')
    c.arrow([(540,1085),(540,1110)])
    c.card(1115,'06  构建安装，执行验证','原复现场景 + 受影响功能回归',BLUE)
    c.arrow([(540,1250),(540,1278)])
    c.rect(56,1285,510,1430,AMBER)
    c.text(86,1312,'失败：带证据回查',39,bold=True)
    c.text(86,1373,'日志 + 截图 + 修改',33,MUTED)
    c.rect(550,1285,1024,1430,PALE)
    c.text(580,1312,'通过：核对验收项',39,bold=True)
    c.text(580,1373,'版本、场景、结果齐全',33,MUTED)
    c.arrow([(64,1285),(30,1285),(30,849),(56,849)],RED,4)
    c.arrow([(785,1435),(785,1475)])
    c.card(1480,'07  归档结果，推进问题单释放','提交 + 安装包 + 测试记录 + 证据',PALE)
    c.rect(56,1650,1024,1750,AMBER)
    c.text(86,1681,'未执行 / 缺证据 → 补齐后再判断',40,RED,bold=True)
    c.save('05-bug闭环')

def ui():
    c=Canvas(1570,'01','把完整需求交给 Agent 开发','需求理解 → 项目实现 → 构建测试 → 验收')
    c.card(290,'01  理解需求，明确验收要求','入口 · 操作 · 业务规则 · 预期结果')
    c.arrow([(540,425),(540,450)])
    c.card(455,'02  解读现有项目，梳理改动范围','相关模块 · 调用关系 · 可复用能力',BLUE)
    c.arrow([(540,590),(540,615)])
    c.rect(56,620,1024,950,'#FFFFFF')
    c.text(86,645,'03  按项目规范完成关联实现',43,bold=True)
    c.rect(86,718,525,923,PALE)
    c.text(110,740,'业务与数据',40,bold=True)
    c.text(110,805,'业务判断 / 数据更新',34)
    c.text(110,865,'状态变化 / 异常处理',34)
    c.rect(555,718,994,923,BLUE)
    c.text(579,740,'UI 与交互',40,bold=True)
    c.text(579,805,'MasterGo → XML + Java',32)
    c.text(579,865,'项目组件 / 操作反馈',34)
    c.arrow([(540,955),(540,990)])
    c.card(1000,'04  构建安装，执行自动化测试','完整业务路径 + 异常边界 + 相关回归',BLUE)
    c.arrow([(540,1137),(540,1170)])
    c.card(1180,'05  对照需求验收并整理交付','功能结果 · 界面状态 · 改动与测试记录',PALE)
    c.rect(56,1360,1024,1450,AMBER)
    c.text(86,1387,'发现问题 → 带日志与改动继续修正',39,RED)
    c.save('01-完整需求开发')

def merge():
    c=Canvas(1430,'02','合并成功后，还要查影响面','无文本冲突的改动，也可能组合出错误')
    c.card(290,'共同基线：约定空结果如何返回','两侧开发最初遵循同一份约定',BLUE)
    c.arrow([(540,427),(540,466),(295,466),(295,505)])
    c.arrow([(540,466),(785,466),(785,505)])
    c.rect(56,515,520,745,PALE)
    c.text(86,542,'分支 A：修改接口',39,bold=True)
    c.text(86,615,'调整空结果约定',36)
    c.text(86,675,'改动在接口文件',34,MUTED)
    c.rect(560,515,1024,745,BLUE)
    c.text(590,542,'分支 B：新增调用',39,bold=True)
    c.text(590,615,'仍然依赖旧约定',36)
    c.text(590,675,'改动在调用方文件',34,MUTED)
    c.arrow([(295,752),(295,795),(540,795),(540,830)])
    c.arrow([(785,752),(785,795),(540,795)])
    c.card(840,'Git 自动合并成功','运行风险：新调用方没有处理新约定',AMBER)
    c.arrow([(540,978),(540,1015)])
    c.rect(56,1025,1024,1300,'#FFFFFF')
    c.text(86,1053,'合并报告要回答',43,bold=True)
    c.text(86,1120,'冲突点 → 两侧意图 → 处理方式',38)
    c.text(86,1180,'受影响调用方 → 对接开发 → 待确认项',38)
    c.text(86,1240,'针对验证：空结果路径 + 相关业务回归',37,GREEN)
    c.save('02-分支合并影响面')

def test():
    c=Canvas(1410,'03','测试通过，依据从哪里来','用独立预期核对业务、状态和画面')
    c.card(290,'01  独立预期：金额应为 129 元','来源：需求规则 + 固定测试数据',PALE)
    c.arrow([(540,427),(540,465)])
    c.card(475,'02  执行操作：进入页面并触发业务','记录前置状态、输入和操作过程')
    c.arrow([(540,612),(540,650)])
    c.rect(56,660,1024,940,BLUE)
    c.text(86,688,'03  同一场景下采集实际结果',43,bold=True)
    c.text(86,757,'业务记录：保存的金额 / 状态',38)
    c.text(86,816,'界面状态：当前展示的数据 / 控件',38)
    c.text(86,875,'实际截图：页面上显示 139 元',38,RED)
    c.arrow([(540,945),(540,985)])
    c.card(995,'04  独立核对：129 ≠ 139，判失败','页面上的错误值不能反过来当预期',AMBER)
    c.rect(56,1170,1024,1275,'#FFFFFF')
    c.text(86,1205,'版本不一致 / 未执行 → 暂不判通过',39,bold=True)
    c.save('03-测试如何判定')

def perf():
    c=Canvas(1530,'04','性能变差，沿着证据缩小范围','采集 trace → Perfetto-Skills 分析 → 验证')
    c.card(290,'01  对齐基线与待测条件','版本、设备、场景、温度、后台负载')
    c.arrow([(540,427),(540,460)])
    c.card(470,'02  跑数并保存每轮原始结果','定位变差的指标，检查波动与可比性',PALE)
    c.arrow([(540,607),(540,642)])
    c.rect(56,650,1024,950,'#FFFFFF')
    c.text(86,678,'03  用 Perfetto-Skills 分析 trace',43,bold=True)
    c.text(86,754,'检查可用数据，锁定进程与时间窗口',38)
    c.text(86,819,'本地 trace_processor_shell 执行查询',38)
    c.text(86,884,'定位阶段、线程状态，保留查询证据',38)
    c.arrow([(540,957),(540,990)])
    c.card(1000,'04  关联调度、调用路径与代码变化','事实 → 原因假设 → 针对性验证',BLUE)
    c.arrow([(540,1137),(540,1170)])
    c.card(1180,'05  修改后按相同条件复测','原劣化阶段、整体指标、受影响场景',PALE)
    c.text(86,1350,'等待时间变长，还需继续追查等待来源。',38,RED)
    c.save('04-性能劣化分析')

if __name__ == '__main__':
    for fn in [ui,merge,test,perf,bug]:
        fn()
    contact = Image.new('RGB', (1620, 580), '#DCE5DF')
    for n, path in enumerate(sorted(OUT.glob('*.png'))):
        im = Image.open(path)
        im.thumbnail((324, 565))
        contact.paste(im, (n * 324, 10))
    contact.save(OUT / '配图总览.jpg')
    print('已生成 5 张 PNG 配图、5 份可编辑 SVG 和配图总览。')
