"""Offline smoke checks for both text pilot paths."""

import io
import json
from unittest.mock import patch

import pytest

import bench_text_adapter as adapter
from test_supervision81 import Fake


@pytest.mark.parametrize('arm', ['V0', 'V1'])
def test_text_adapter_offline(arm, tmp_path, monkeypatch, capsys):
    packet = dict(model='gpt-6.3-astra', budget=dict(minutes=12, max_calls=15),
                  task_id='pilot', variant=arm, goal='计算 1+2 的结果。',
                  criteria=[{'id': 'AC01', 'text': '用 JSON 的 result 键返回整数结果。'}])
    root = tmp_path / arm
    answer = '{"result":3}'

    def modify(ctx, obj):
        if 'draft' in obj:
            obj['draft'] = answer
        if 'checks' in obj:
            obj['checks']['AC01']['quote'] = 'result'
        return obj

    fake = Fake(modify)
    monkeypatch.setattr(adapter.sys, 'stdin', io.StringIO(json.dumps(packet)))
    with patch('engines5.installed', return_value={'codex': True}), patch('engines5.turn') as turn:
        if arm == 'V0':
            turn.side_effect = fake
        else:
            turn.return_value = ('test', answer)
        adapter.main(root, arm)
        for call in turn.call_args_list:
            assert packet['goal'] in call.args[4]
            assert 'private-check' not in call.args[4]
        assert turn.call_count == (8 if arm == 'V0' else 1)
    assert capsys.readouterr().out == answer == (root / 'candidate.txt').read_text()
    stats = json.loads((root / 'usage.json').read_text())
    assert stats['calls'] == turn.call_count
    if arm == 'V0':
        assert stats['ticket'] == 'final' and stats['status'] == 'OWNER'


def test_codex_invocation_constrains_tools(tmp_path, monkeypatch):
    home = tmp_path / 'config'
    home.mkdir()
    (home / 'config.toml').write_text('[mcp_servers.fixture]\nenabled=true\n')
    monkeypatch.setenv('CODEX_HOME', str(home))
    monkeypatch.setattr(adapter.engines5.shutil, 'which', lambda name: '/bin/codex')
    with patch('engines5.invoke', side_effect=TimeoutError) as invoke:
        with pytest.raises(TimeoutError):
            adapter.engines5.turn(tmp_path, 'codex', 'gpt-6.3-astra', None, 'public', 5, lambda: False)
    argv, cwd, _, body, *_ = invoke.call_args.args
    assert cwd == tmp_path and body == b'public'
    assert argv[argv.index('--sandbox')+1] == 'read-only'
    assert 'mcp_servers.fixture.enabled=false' in argv and 'web_search="disabled"' in argv
    disabled = {argv[i+1] for i, token in enumerate(argv) if token == '--disable'}
    assert {'shell_tool','unified_exec','memories','multi_agent','multi_agent_v2','plugins'} <= disabled
