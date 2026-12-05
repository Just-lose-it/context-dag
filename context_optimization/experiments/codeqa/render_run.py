"""Render saved wire logs and all runtime events; no model calls or resampling."""
import argparse
import html
import json
from pathlib import Path


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def escape(value):
    return html.escape(str(value), quote=True)


def pre(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    return '<pre>' + escape(text) + '</pre>'


def detail(title, value, opened=False):
    return '<details' + (' open' if opened else '') + '><summary>' + escape(title) + '</summary>' + pre(value) + '</details>'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    results = read(run / 'results.json')
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>CodeQA 配对实验完整轨迹</title>',
             '<style>body{font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif;max-width:1180px;margin:30px auto;padding:0 20px;background:#f6f8fb;color:#14233b}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;border:1px solid #dce3ef;border-radius:8px;padding:15px;font:13px/1.55 Consolas,monospace}details{margin:12px 0}summary{padding:9px;background:#e9eff7;cursor:pointer;border-radius:5px}button{padding:8px 12px;margin:5px}a{color:#195ab4}</style>',
             '<h1>CodeQA：DAG 与普通 loop 的完整运行轨迹</h1>',
             '<p>仅展示已保存记录，不修改 prompt、原始日志或评分。所有请求、响应、工具观测及运行时事件均可展开。</p>',
             '<button onclick="document.querySelectorAll(\'details\').forEach(e=>e.open=true)">全部展开</button>',
             '<button onclick="document.querySelectorAll(\'details\').forEach(e=>e.open=false)">全部收起</button>',
             detail('冻结配置与执行顺序', read(run / 'experiment.lock.json'))]
    if (run / 'paired_report.json').exists():
        parts.append(detail('测量结果', read(run / 'paired_report.json'), True))
    for result in results:
        folder = run / result['case'] / result['arm']
        trajectory = read(folder / 'trajectory.json')
        parts += ['<hr><h2>' + escape(result['arm']) + ' · ' + escape(result['case']) + '</h2>',
                  detail('最终结果与独立评分', result, True), detail('隔离环境核验', read(folder / 'environment.json'))]
        wires = sorted((folder / 'provider').glob('call_[0-9][0-9][0-9].json'))
        assert len(wires) >= len(trajectory['requests'])
        seen = set()
        for wire in wires:
            payload = read(wire)
            system = payload['request']['messages'][0]['content']
            if system not in seen:
                parts.append(detail('实际 system prompt · 首次出现于 ' + wire.stem, system))
                seen.add(system)
        for i, wire in enumerate(wires, 1):
            payload = read(wire)
            accepted = i <= len(trajectory['requests'])
            if accepted:
                recorded = trajectory['requests'][i - 1]
                assert payload['request']['messages'] == recorded['messages']
                assert payload['response']['choices'][0]['message'] == recorded['reply']
                assert payload['request'].get('tools', []) == recorded['tools']
            else:
                # The transport may save a length-truncated reply and reject it
                # before returning it to the policy. Preserve that final wire call.
                recorded = {'reply': payload['response']['choices'][0]['message']}
            parts += ['<section><h3>调用 ' + str(i) + '</h3>',
                      '<p>' + ('已交给运行器处理' if accepted else '响应已保存，但在交给运行器前被拒绝；其中工具调用未执行。请检查 finish_reason 与最终错误。') + '</p>',
                      detail('模型完整响应', recorded['reply'], True),
                      detail('完整 API 请求：所有消息、工具 schema 和模型配置', payload['request']),
                      detail('完整 API 响应与耗时', {'response': payload['response'], 'elapsed_seconds': payload['elapsed_seconds']}),
                      '</section>']
        wire_ids = {wire.stem.removeprefix('call_') for wire in wires}
        for request in sorted(folder.glob('request_[0-9][0-9][0-9].json')):
            if request.stem.removeprefix('request_') not in wire_ids:
                parts.append(detail('已发送但未保存完整服务端响应的请求 · ' + request.name, read(request)))
        for error in sorted((folder / 'provider').glob('*error.json')):
            parts.append(detail('服务端错误 · ' + error.name, read(error)))
        parts.append('<h3>全部环境工具操作</h3>')
        for observation in sorted(folder.glob('observation_*.json')):
            parts.append(detail(observation.name, read(observation)))
        parts.append('<h3>全部运行时事件</h3>')
        for i, event in enumerate(trajectory['trace'], 1):
            parts.append(detail(str(i) + ' · ' + event.get('event', '') + ' · ' + str(event.get('node', '')), event))
    parts.append('</html>')
    output = run / 'complete_trajectory.html'
    output.write_text('\n'.join(parts), encoding='utf-8')
    print(str(output))


if __name__ == '__main__':
    main()
