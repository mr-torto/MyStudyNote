#!/usr/bin/env python3
"""Local GUI validation lab. Python standard library only; no Android/LLM calls."""
import argparse
import copy
import json
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
SCENARIOS = {
    'failed': ('支付失败', 'PAYMENT_FAILED', '支付超时，订单尚未支付。请重新支付。', True),
    'paid': ('支付成功', 'PAID', '付款成功，我们正在为你准备发货。', False),
    'loading': ('加载中', 'LOADING', '正在获取订单信息…', False),
    'empty': ('空数据', 'EMPTY', '暂无订单，去发现喜欢的商品吧。', False),
    'error': ('网络异常', 'NETWORK_ERROR', '暂时无法获取订单，请检查网络后重试。', True),
    'long': ('长文案', 'PAYMENT_FAILED', '支付未完成：银行卡单笔交易额度不足，请更换支付方式，或联系发卡银行调整限额后重新支付。本订单将为你保留三十分钟。', True),
}
FAULTS = {'missing_button', 'wrong_amount', 'wrong_state', 'clip_text', 'stale_capture'}


def fixture(key):
    label, status, message, retry = SCENARIOS[key]
    return {'scenario': key, 'label': label, 'orderId': 'QA-20261017-001',
            'status': status, 'amountMinor': 12900, 'currency': 'CNY',
            'message': message, 'retryAllowed': retry,
            'product': '轻量城市通勤背包', 'version': 1}


def to_ui(business):
    return {'screen': 'OrderDetail', 'stateVersion': business['version'],
            'status': business['status'], 'amountMinor': business['amountMinor'],
            'message': business['message'], 'retryVisible': business['retryAllowed'],
            'retryEnabled': business['retryAllowed'], 'orderId': business['orderId']}


def wrap(text, columns=19):
    # Fixed cell layout is deliberate: geometry checks are reproducible, not OCR.
    return [text[i:i + columns] for i in range(0, len(text), columns)] or ['']


def render(ui, clip=False):
    """One renderer produces the displayed SVG and observable layout evidence."""
    labels = {'PAYMENT_FAILED': '支付失败', 'PAID': '支付成功',
              'LOADING': '加载中', 'EMPTY': '暂无订单', 'NETWORK_ERROR': '网络异常'}
    status = ui['status']
    color = '#D26936' if status == 'PAYMENT_FAILED' else '#28876B'
    lines = wrap(ui['message'])
    shown = lines[:1] if clip else lines
    has_order = status not in ('LOADING', 'EMPTY', 'NETWORK_ERROR')
    amount = f"¥{ui['amountMinor'] / 100:.2f}"
    button_y = 508
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="360" height="600" viewBox="0 0 360 600">',
             '<rect width="360" height="600" rx="22" fill="#F5F6F8"/>',
             '<g font-family="system-ui, sans-serif" fill="#1E2937">',
             '<text x="24" y="31" font-size="12">9:41</text>',
             '<text x="24" y="77" font-size="16">‹　订单详情</text>',
             f'<circle cx="180" cy="125" r="23" fill="{color}" opacity="0.12"/>',
             f'<text x="180" y="132" text-anchor="middle" font-size="23" fill="{color}">{"!" if status == "PAYMENT_FAILED" else "·"}</text>',
             f'<text id="status" x="180" y="179" text-anchor="middle" font-size="21" font-weight="600">{escape(labels[status])}</text>']
    for i, line in enumerate(shown):
        parts.append(f'<text x="28" y="{213 + i * 24}" font-size="16" fill="#677284">{escape(line)}</text>')
    if has_order:
        parts += ['<rect x="20" y="318" width="320" height="142" rx="14" fill="white"/>',
                  '<rect x="36" y="335" width="60" height="66" rx="9" fill="#E3EBE8"/>',
                  '<text x="66" y="376" text-anchor="middle" font-size="25" fill="#538572">▣</text>',
                  '<text x="110" y="356" font-size="16">轻量城市通勤背包</text>',
                  '<text x="110" y="383" font-size="13" fill="#677284">雾松绿 / 标准款 × 1</text>',
                  f'<text x="36" y="435" font-size="13" fill="#677284">实付金额</text><text id="amount" x="324" y="435" text-anchor="end" font-size="21">{amount}</text>']
    if ui['retryVisible']:
        parts += [f'<rect id="retry" x="24" y="{button_y}" width="312" height="48" rx="12" fill="#276F59"/>',
                  f'<text x="180" y="{button_y + 30}" text-anchor="middle" font-size="16" fill="white">{"重新支付" if status == "PAYMENT_FAILED" else "重新加载"}</text>']
    parts += ['<rect x="130" y="580" width="100" height="4" rx="2" fill="#CBD0D6"/>', '</g></svg>']
    observed = {'status': status, 'amountMinor': ui['amountMinor'] if has_order else None,
                'retryVisible': ui['retryVisible'], 'message': ''.join(shown),
                'textClipped': len(shown) < len(lines),
                'textBottom': 213 + (len(shown) - 1) * 24,
                'contentTop': 318 if has_order else None, 'buttonBounds': [24, 508, 312, 48] if ui['retryVisible'] else None}
    return ''.join(parts), observed


def validate(business, ui, observed, capture_version):
    checks = []
    def add(code, ok, expected, actual, layer):
        checks.append({'code': code, 'passed': ok, 'expected': expected, 'actual': actual, 'layer': layer})
    add('capture_consistency', capture_version == ui['stateVersion'], ui['stateVersion'], capture_version, '证据一致性')
    if capture_version != ui['stateVersion']:
        return 'INCONCLUSIVE', checks
    add('business_to_ui', ui['status'] == business['status'], business['status'], ui['status'], '业务映射')
    has_order = business['status'] not in ('LOADING', 'EMPTY', 'NETWORK_ERROR')
    if has_order:
        add('amount_matches', observed['amountMinor'] == business['amountMinor'], business['amountMinor'], observed['amountMinor'], '业务数据')
    add('retry_visibility', observed['retryVisible'] == business['retryAllowed'], business['retryAllowed'], observed['retryVisible'], '展示规则')
    add('message_complete', observed['message'] == business['message'], business['message'], observed['message'], '渲染内容')
    if observed['contentTop'] is not None:
        add('message_clearance', observed['textBottom'] + 12 < observed['contentTop'], f"文字底部 + 12 < {observed['contentTop']}", observed['textBottom'] + 12, '布局规则')
    return ('PASS' if all(c['passed'] for c in checks) else 'FAIL'), checks


def run_case(scenario='failed', faults=None):
    if scenario not in SCENARIOS:
        raise ValueError('未知场景')
    faults = set(faults or [])
    if faults - FAULTS:
        raise ValueError('未知缺陷')
    business = fixture(scenario)
    expected_ui = to_ui(business)
    ui = copy.deepcopy(expected_ui)
    if 'wrong_state' in faults:
        ui['status'] = 'PAID' if business['status'] != 'PAID' else 'PAYMENT_FAILED'
    if 'wrong_amount' in faults:
        ui['amountMinor'] += 1000
    if 'missing_button' in faults:
        ui['retryVisible'] = False
    reference, _ = render(expected_ui)
    svg, observed = render(ui, 'clip_text' in faults)
    capture_version = 0 if 'stale_capture' in faults else ui['stateVersion']
    verdict, checks = validate(business, ui, observed, capture_version)
    run_id = uuid.uuid4().hex[:12]
    events = [
        ('prepare_scenario', '准备固定业务数据', business['orderId']),
        ('open_page', '打开订单页（模拟适配器）', scenario),
        ('capture_context', '采集 SVG 渲染结果及状态版本', f'capture={capture_version}, state={ui["stateVersion"]}'),
        ('get_business_record', '读取独立业务记录', business['status']),
        ('review', '规则验证器独立检查', verdict),
    ]
    return {'runId': run_id, 'capturedAt': datetime.now(timezone.utc).isoformat(),
            'mode': 'SIMULATED_ANDROID_RULE_REVIEWER', 'scenario': scenario,
            'injectedFaults': sorted(faults), 'business': business, 'uiState': ui,
            'capture': {'captureId': f'capture-{run_id}', 'stateVersion': capture_version,
                        'observed': observed, 'svg': svg},
            'reference': {'kind': 'fixture-derived-reference-not-designer-approved', 'svg': reference},
            'review': {'verdict': verdict, 'checks': checks,
                       'visualChanged': svg != reference,
                       'method': '字段断言 + 固定 SVG 渲染器布局规则；无 OCR / 像素 Diff / 大模型'},
            'trace': [{'step': i + 1, 'tool': t, 'action': a, 'result': r} for i, (t, a, r) in enumerate(events)]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        paths = {'/': ('index.html', 'text/html; charset=utf-8'),
                 '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if self.path == '/api/health':
            return self.send_json({'ok': True})
        if self.path not in paths:
            self.send_error(404)
            return
        name, mime = paths[self.path]
        data = (ROOT / 'web' / name).read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path != '/api/run':
            self.send_error(404)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 16384:
                raise ValueError('请求大小无效')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not isinstance(body.get('faults', []), list):
                raise ValueError('请求格式无效')
            result = run_case(body.get('scenario', 'failed'), body.get('faults', []))
            self.send_json(result)
        except (ValueError, TypeError, KeyError) as exc:
            self.send_json({'error': str(exc)}, 400)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'GUI Validation Lab: http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
