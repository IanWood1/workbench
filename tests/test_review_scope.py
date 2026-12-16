import importlib.machinery
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('workspace_review', str(ROOT / 'scripts/workspace-peanut-review'))
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)

@pytest.mark.parametrize('relative,expected', [('', 'public-sessions'), ('projects/widget', 'public-sessions'), ('projects-emu/org/widget', 'sessions')])
def test_scope_ignores_stale_environment(tmp_path, monkeypatch, relative, expected):
    monkeypatch.setenv('PEANUT_REVIEW_ROOT', '/wrong')
    monkeypatch.delenv('PEANUT_SESSION', raising=False)
    argv, root = module.prepare(['start', '123', '--no-launch'], tmp_path, tmp_path, tmp_path / relative)
    assert argv[argv.index('--config') + 1] == str(tmp_path / 'config/peanut-review.json')
    assert root.name == expected

def test_external_requires_override(tmp_path):
    with pytest.raises(ValueError, match='Cannot infer'):
        module.prepare(['start', '123'], tmp_path, tmp_path, Path('/outside'))
    _, root = module.prepare(['--review-scope', 'internal', 'start', '123'], tmp_path, tmp_path, Path('/outside'))
    assert root.name == 'sessions'

def test_reject_new_external_session_but_reuse_legacy(tmp_path):
    legacy = tmp_path / 'legacy'
    argv = ['--session', str(legacy), 'init', '--workspace', str(tmp_path)]
    with pytest.raises(ValueError, match='New sessions'):
        module.prepare(argv, tmp_path, tmp_path, tmp_path)
    legacy.mkdir()
    (legacy / 'session.json').write_text('{}')
    assert module.prepare(argv, tmp_path, tmp_path, tmp_path)[0] == argv

def test_init_stays_in_selected_root(tmp_path, monkeypatch):
    monkeypatch.delenv('PEANUT_SESSION', raising=False)
    argv, root = module.prepare(['init', '--workspace', str(tmp_path), '--id', 'example'], tmp_path, tmp_path, tmp_path)
    assert argv[:2] == ['--session', str(root / 'example')]

def test_init_keeps_shared_reviewer_lineup(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(module, 'WORKSPACE', tmp_path)
    monkeypatch.setattr(module.Path, 'cwd', lambda: tmp_path)
    monkeypatch.setattr(module.subprocess, 'check_output', lambda *a, **k: f'worktree {tmp_path}\n')
    monkeypatch.delenv('PEANUT_SESSION', raising=False)
    config = tmp_path / 'config/peanut-review.json'
    config.parent.mkdir(parents=True)
    agents = json.loads((ROOT / 'config/peanut-review.json').read_text())['agents']
    config.write_text(json.dumps({'agents': agents}))
    captured = []
    monkeypatch.setattr(module.cli, 'main', lambda argv: captured.extend(argv) or 0)
    assert module.main(['init', '--workspace', str(tmp_path), '--id', 'example']) == 0
    assert json.loads(captured[captured.index('--agents') + 1]) == agents
