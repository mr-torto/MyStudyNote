"""用同一套视觉语言生成五种图式，并输出 PNG、SVG 和核对信息。"""
from pathlib import Path
from html import escape
from PIL import Image, ImageDraw, ImageFont
import json
import math

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '配图'
FONT = '/System/Library/Fonts/Hiragino Sans GB.ttc'
BOLD = '/System/Library/Fonts/STHeiti Medium.ttc'
LATIN = '/Users/yiyanggui/.codex/vendor_imports/20261023-skills-migration/packages/canvas-design-547c7a87f5/canvas-fonts/WorkSans-Bold.ttf'
BG, INK, MUTED, LINE = '#FAF9F5', '#172F2C', '#52655F', '#D4DDD6'
GREEN, GREEN_PALE = '#11765E', '#E5F0E7'
BLUE, BLUE_PALE = '#356494', '#E9EFF6'
AMBER, AMBER_PALE = '#985417', '#FAEEDB'
RED, RED_PALE = '#B04137', '#F9E9E4'
WHITE = '#FFFFFF'
SCALE = 2
CHECKS = []

class Canvas:
    def __init__(self, height, number, section, title, subtitle):
        self.h, self.number = height, number
        self.im = Image.new('RGB', (1080*SCALE, height*SCALE), BG)
        self.d = ImageDraw.Draw(self.im)
        self.svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="{height}" viewBox="0 0 1080 {height}">', f'<rect width="1080" height="{height}" fill="{BG}"/>']
        self.boxes = []
        self.rect(64, 49, 151, 102, GREEN, radius=13)
        self.text(107, 59, number, 34, WHITE, latin=True, align='center')
        self.text(175, 59, section, 34, MUTED)
        self.text(64, 140, title, 59, bold=True, max_width=952)
        self.text(64, 223, subtitle, 38, MUTED, max_width=952)
        self.line([(64, 283), (1016, 283)], LINE, 2)

    def xy(self, point):
        return tuple(round(v*SCALE) for v in point)

    def rect(self, x, y, x2, y2, fill, outline=None, radius=22, width=2):
        self.d.rounded_rectangle(self.xy((x,y,x2,y2)), radius=round(radius*SCALE), fill=fill, outline=outline, width=round(width*SCALE))
        self.svg.append(f'<rect x="{x}" y="{y}" width="{x2-x}" height="{y2-y}" rx="{radius}" fill="{fill}" stroke="{outline or "none"}" stroke-width="{width}"/>')

    def circle(self, x, y, r, fill, outline=None, width=2):
        self.d.ellipse(self.xy((x-r,y-r,x+r,y+r)), fill=fill, outline=outline, width=round(width*SCALE))
        self.svg.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{outline or "none"}" stroke-width="{width}"/>')

    def polygon(self, points, fill):
        self.d.polygon([self.xy(p) for p in points], fill=fill)
        self.svg.append(f'<polygon points="{" ".join(str(x)+","+str(y) for x,y in points)}" fill="{fill}"/>')

    def line(self, points, fill=GREEN, width=5):
        self.d.line([self.xy(p) for p in points], fill=fill, width=round(width*SCALE), joint='curve')
        self.svg.append(f'<polyline points="{" ".join(str(x)+","+str(y) for x,y in points)}" fill="none" stroke="{fill}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')

    def arrow(self, points, fill=GREEN, width=5):
        self.line(points, fill, width)
        x,y = points[-1]; px,py = points[-2]
        angle = math.atan2(y-py,x-px)
        self.polygon([(x,y),(x-18*math.cos(angle-.55),y-18*math.sin(angle-.55)),(x-18*math.cos(angle+.55),y-18*math.sin(angle+.55))],fill)

    def curve(self, p0, p1, p2, p3, fill=GREEN, width=5, arrow=False):
        points=[]
        for n in range(61):
            t=n/60; u=1-t
            points.append((u*u*u*p0[0]+3*u*u*t*p1[0]+3*u*t*t*p2[0]+t*t*t*p3[0],u*u*u*p0[1]+3*u*u*t*p1[1]+3*u*t*t*p2[1]+t*t*t*p3[1]))
        if arrow:self.arrow(points,fill,width)
        else:self.line(points,fill,width)

    def text(self, x, y, value, size=44, color=INK, bold=False, latin=False, align='left', max_width=None):
        font_path=LATIN if latin else (BOLD if bold else FONT)
        font=ImageFont.truetype(font_path,round(size*SCALE))
        width=font.getlength(value)/SCALE
        left=x-width/2 if align=='center' else x-width if align=='right' else x
        if max_width is not None:
            assert width<=max_width, f'图 {self.number} 文本超出容器：{value}，{width:.1f}>{max_width}'
        assert left>=20 and left+width<=1060, f'图 {self.number} 文字越界：{value}'
        assert y>=10 and y+size<=self.h-18, f'图 {self.number} 文字纵向越界：{value}'
        self.d.text(self.xy((left,y)),value,font=font,fill=color,anchor='lt')
        family='Work Sans,Arial,sans-serif' if latin else 'Hiragino Sans GB,PingFang SC,Microsoft YaHei,sans-serif'
        self.svg.append(f'<text x="{left:.2f}" y="{y}" dominant-baseline="text-before-edge" font-family="{family}" font-size="{size}" font-weight="{700 if bold or latin else 400}" fill="{color}">{escape(value)}</text>')
        self.boxes.append({'text':value,'left':round(left,2),'top':y,'width':round(width,2),'height':size,'font_size':size})

    def check(self,x,y,color=GREEN,scale=1):
        self.line([(x-14*scale,y),(x-3*scale,y+11*scale),(x+19*scale,y-14*scale)],color,5*scale)

    def cross(self,x,y,color=RED,scale=1):
        self.line([(x-12*scale,y-12*scale),(x+12*scale,y+12*scale)],color,5*scale)
        self.line([(x-12*scale,y+12*scale),(x+12*scale,y-12*scale)],color,5*scale)

    def magnify(self,x,y,color=GREEN):
        self.circle(x-5,y-5,19,WHITE,color,4)
        self.line([(x+9,y+9),(x+27,y+27)],color,5)

    def code(self,x,y,color=BLUE):
        self.line([(x-12,y-18),(x-31,y),(x-12,y+18)],color,5)
        self.line([(x+12,y-18),(x+31,y),(x+12,y+18)],color,5)

    def note(self,y,text,color=MUTED):
        self.text(64,y,text,36,color,max_width=952)

    def save(self,name):
        OUT.mkdir(exist_ok=True)
        self.im.resize((1080,self.h),Image.Resampling.LANCZOS).save(OUT/(name+'.png'),optimize=True)
        (OUT/(name+'.svg')).write_text('\n'.join(self.svg)+'\n</svg>',encoding='utf-8')
        CHECKS.append({'name':name,'width':1080,'height':self.h,'texts':self.boxes})


def ui():
    c=Canvas(1260,'01','完整需求开发','一个需求，落到整个项目','业务、数据、UI 和交互一起实现')
    c.rect(64,320,1016,465,INK)
    c.text(100,348,'一个完整需求',52,WHITE,bold=True)
    c.text(100,417,'需求说明 + 设计稿 + 验收要求',38,'#DCE8DF')
    c.arrow([(540,470),(540,520)],GREEN,6)
    c.rect(64,535,1016,968,WHITE,LINE,radius=24)
    c.text(96,558,'项目实现',38,MUTED)
    modules=[
        (88,620,524,759,GREEN_PALE,'业务逻辑','条件判断 / 状态流转'),
        (556,620,992,759,BLUE_PALE,'数据处理','读取 / 更新 / 保存'),
        (88,791,524,930,AMBER_PALE,'页面实现','MasterGo → XML/Java'),
        (556,791,992,930,'#ECECF4','交互反馈','操作 / 加载 / 异常'),
    ]
    for x,y,x2,y2,fill,title,desc in modules:
        c.rect(x,y,x2,y2,fill,radius=17)
        c.text(x+23,y+20,title,48,bold=True,max_width=x2-x-46)
        c.text(x+23,y+89,desc,34,max_width=x2-x-46)
    c.arrow([(540,974),(540,1022)],GREEN,6)
    c.rect(64,1038,1016,1158,GREEN_PALE)
    c.circle(124,1098,27,GREEN)
    c.check(124,1098,WHITE,.9)
    c.text(176,1077,'构建 · 测试 · 需求验收',47,GREEN,bold=True)
    c.note(1200,'按项目规范实现，按完整需求验收。')
    c.save('01-完整需求开发')


def merge():
    c=Canvas(1290,'02','大规模分支合并','合并之后，行为还要对得上','两个分支分别成立，组合后仍要验证')
    c.text(540,324,'共同基线',44,align='center',bold=True)
    c.circle(540,405,15,INK)
    c.curve((540,420),(540,458),(290,418),(290,480),GREEN,6,True)
    c.curve((540,420),(540,458),(790,418),(790,480),BLUE,6,True)
    c.rect(64,495,516,701,GREEN_PALE)
    c.text(95,522,'分支 A',48,GREEN,bold=True)
    c.text(95,592,'改变空结果约定',42)
    c.text(95,650,'接口文件发生变化',34,MUTED)
    c.rect(564,495,1016,701,BLUE_PALE)
    c.text(595,522,'分支 B',48,BLUE,bold=True)
    c.text(595,592,'新增调用方',42)
    c.text(595,650,'仍然沿用旧约定',34,MUTED)
    c.curve((290,708),(290,768),(540,737),(540,795),GREEN,6,True)
    c.curve((790,708),(790,768),(540,737),(540,795),BLUE,6,True)
    c.rect(64,810,1016,977,INK)
    c.text(540,840,'Git 合并成功',54,WHITE,bold=True,align='center')
    c.text(540,916,'行为约定仍可能不一致',40,'#F2CCA5',align='center')
    c.arrow([(540,984),(540,1023)],AMBER,6)
    c.rect(64,1038,1016,1189,AMBER_PALE)
    c.polygon([(114,1070),(140,1115),(88,1115)],AMBER)
    c.text(114,1080,'!',29,WHITE,latin=True,align='center')
    c.text(176,1065,'检查空结果路径',47,AMBER,bold=True)
    c.text(176,1136,'核对调用方 + 针对性回归',40)
    c.note(1230,'示意 / 修改不同文件，也可能组合出问题。')
    c.save('02-分支合并影响面')


def test():
    c=Canvas(1150,'03','自动化测试','预期和实际，要分开核对','129 对 139，差异要被测试发现')
    c.rect(64,325,516,800,GREEN_PALE)
    c.text(96,360,'独立预期',48,GREEN,bold=True)
    c.text(96,430,'需求 / 测试数据',37)
    c.rect(112,500,468,758,WHITE,'#C1D9CB',radius=9,width=2)
    c.line([(148,542),(270,542)],'#C1D9CB',6)
    c.line([(148,567),(216,567)],'#C1D9CB',6)
    c.text(290,613,'¥129',116,GREEN,latin=True,align='center')
    c.rect(564,325,1016,800,RED_PALE)
    c.text(596,360,'实际页面',48,RED,bold=True)
    c.text(596,430,'运行后的显示',37)
    c.rect(633,495,947,774,WHITE,'#D8C3BC',radius=29,width=3)
    c.rect(752,511,828,519,'#D8C3BC',radius=4)
    c.text(790,556,'金额',36,MUTED,align='center')
    c.text(790,619,'¥139',108,RED,latin=True,align='center')
    c.circle(540,655,39,RED)
    c.text(540,628,'≠',61,WHITE,bold=True,align='center')
    c.rect(64,850,1016,1040,RED_PALE)
    c.circle(127,922,32,RED)
    c.cross(127,922,WHITE,.95)
    c.text(188,886,'判定失败',56,RED,bold=True)
    c.text(188,970,'页面错误值，不能当作预期值',40,max_width=790)
    c.note(1090,'金额示意 / 版本不一致时，先补证据。')
    c.save('03-测试如何判定')


def perf():
    c=Canvas(1360,'04','性能劣化分析','性能变差，先圈出慢在哪里','先对齐条件，再追查执行与等待')
    c.rect(64,325,1016,410,BLUE_PALE,radius=15)
    c.text(540,347,'同设备 · 同场景 · 同统计口径',41,align='center')
    c.text(64,449,'轨迹示意，非实测数据',33,MUTED)
    c.arrow([(227,500),(1002,500)],'#82968B',3)
    c.text(1002,439,'时间',34,MUTED,align='right')
    c.text(64,537,'基线',45,bold=True)
    c.text(64,695,'待测',45,bold=True)
    for x,x2,label,fill in [(226,431,'执行',BLUE),(439,590,'等待',AMBER),(598,790,'后续',GREEN)]:
        c.rect(x,520,x2,608,fill,radius=10)
        c.text((x+x2)/2,544,label,43,WHITE,align='center')
    c.rect(424,661,822,781,AMBER_PALE,AMBER,radius=16,width=3)
    for x,x2,label,fill in [(226,431,'执行',BLUE),(439,806,'等待',AMBER),(814,1006,'后续',GREEN)]:
        c.rect(x,677,x2,765,fill,radius=10)
        c.text((x+x2)/2,701,label,43,WHITE,align='center')
    c.line([(439,800),(439,820),(806,820),(806,800)],AMBER,3)
    c.text(622,842,'等待段变长',44,AMBER,bold=True,align='center')
    c.arrow([(622,904),(622,940)],GREEN,5)
    c.rect(64,957,1016,1236,INK)
    c.text(100,990,'Perfetto-Skills',58,WHITE,latin=True)
    c.text(100,1066,'查询进程 / 线程 / 时间窗口',43,'#E1EBE4')
    for x,label in [(100,'查询证据'),(400,'原因假设'),(700,'继续验证')]:
        c.rect(x,1149,x+248,1212,'#284943',radius=11)
        c.text(x+124,1165,label,37,WHITE,align='center')
    c.note(1295,'沿着等待关系追查，再用相同条件复测。')
    c.save('04-性能劣化分析')


def bug():
    c=Canvas(1500,'05','问题单自动闭环','问题单，从现场走到释放','失败回查，验收通过后再释放')
    c.rect(64,325,1016,466,INK)
    c.text(100,352,'先锁定同一版本',46,WHITE,bold=True)
    c.text(100,419,'项目分支 + Git 提交 + GitNexus 索引',40,'#DFEAE2')
    c.text(64,510,'图谱提供线索，日志 / trace 核对运行事实',38,MUTED,max_width=952)
    c.arrow([(1016,395),(1044,395),(1044,574),(267,574),(267,620)],GREEN,5)
    c.rect(64,637,470,807,GREEN_PALE)
    c.magnify(127,688)
    c.text(185,662,'分析',54,GREEN,bold=True)
    c.text(96,749,'历史聚类 + 现场证据',34)
    c.rect(610,637,1016,807,BLUE_PALE)
    c.code(673,687)
    c.text(737,662,'修改',54,BLUE,bold=True)
    c.text(642,749,'代码修复 / 影响范围',34)
    c.arrow([(477,716),(603,716)],GREEN,6)
    c.text(540,653,'定位',35,MUTED,align='center')
    c.arrow([(813,814),(813,906)],BLUE,6)
    c.text(869,845,'复验',37,BLUE)
    c.rect(610,922,1016,1092,AMBER_PALE)
    c.circle(671,973,25,WHITE)
    c.circle(671,973,13,WHITE,AMBER,4)
    c.circle(671,973,4,AMBER)
    c.text(737,947,'验证',54,AMBER,bold=True)
    c.text(642,1034,'原问题 + 相关回归',34)
    c.arrow([(603,1007),(267,1007),(267,814)],RED,6)
    c.text(403,950,'失败回查',42,RED,bold=True,align='center')
    c.arrow([(610,1048),(520,1048),(520,1147),(477,1147)],AMBER,4)
    c.rect(64,1084,470,1211,AMBER_PALE,radius=18)
    c.text(267,1106,'未执行 / 缺证据',35,AMBER,align='center')
    c.text(267,1163,'补齐后再判断',35,AMBER,align='center')
    c.arrow([(813,1098),(813,1189),(540,1189),(540,1267)],GREEN,6)
    c.text(790,1221,'验收通过',38,GREEN,bold=True,align='center')
    c.rect(64,1283,1016,1417,GREEN_PALE)
    c.circle(125,1350,29,GREEN)
    c.check(125,1350,WHITE,.95)
    c.text(185,1318,'证据归档，推进问题单释放',47,GREEN,bold=True,max_width=790)
    c.text(185,1381,'提交 · 安装包 · 测试记录',32,MUTED)
    c.note(1442,'版本、场景与验收项，需要一起核对。')
    c.save('05-bug闭环')


if __name__ == '__main__':
    for fn in [ui,merge,test,perf,bug]:
        fn()
    contact=Image.new('RGB',(1140,2160),'#E9EDE7')
    row_tops=[20,685,1385]
    for n,path in enumerate(sorted(OUT.glob('*.png'))):
        im=Image.open(path)
        im=im.resize((540,round(im.height/2)),Image.Resampling.LANCZOS)
        # 总览统一缩放比例，不替代原图和手机实显核对。
        contact.paste(im,(20+(n%2)*560,row_tops[n//2]))
    contact.save(OUT/'配图总览.jpg',quality=94)
    (OUT/'配图布局检查.json').write_text(json.dumps(CHECKS,ensure_ascii=False,indent=2),encoding='utf-8')
    print('已生成五种图式的 PNG、可编辑 SVG、总览和文字边界核对信息。')
