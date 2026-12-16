"""Provider conversation lifecycle with on-disk metadata and fake event streams."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from peanut_review import conversations, runtime
from peanut_review.models import AgentConfig, GitHubPR, Session


@pytest.fixture
def context(tmp_path, monkeypatch):
    directory = tmp_path / 'session'
    directory.mkdir()
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    codex_home = tmp_path / 'codex-home'
    codex_home.mkdir()
    monkeypatch.setenv('CODEX_HOME', str(codex_home))
    template = tmp_path / 'template.md'
    template.write_text('Stable review instructions')
    (directory / 'personas').mkdir()
    (directory / 'personas' / 'vera.md').write_text('Review correctness')
    agent = AgentConfig(name='vera', runner='codex', model='test-model', persona='vera.md')
    session = Session(workspace=str(workspace), current_head='head-one', base_ref='base-one',
                      github=GitHubPR(repo='example/repo', number=42), agents=[agent])
    return directory, session, agent, template


def record(directory, name='vera'):
    return json.loads((directory / 'conversations' / f'{name}.json').read_text())


def start(directory, session, agent, template, **kwargs):
    fingerprint = conversations.fingerprint(directory, session, agent, template)
    decision = conversations.prepare(directory, session, agent, fingerprint, **kwargs)
    runtime.update_agent_meta(directory, agent.name, {
        'runner': agent.runner, 'conversation_run_id': decision['run_id'],
        'requested_conversation_id': decision['conversation_id'],
    })
    return decision


def events(directory, name, *items):
    log = runtime.agent_log_dir(directory, name)
    log.mkdir(parents=True, exist_ok=True)
    (log / 'stream.jsonl').write_text('\n'.join(
        item if isinstance(item, str) else json.dumps(item) for item in items
    ) + '\n')


def identity(runner, value):
    if runner == 'codex':
        return {'type': 'thread.started', 'thread_id': value}
    return {'type': 'system', 'subtype': 'init', 'session_id': value}


@pytest.mark.parametrize('runner', ['codex', 'cursor'])
def test_two_compatible_passes_reuse_exact_observed_id(context, runner):
    directory, session, agent, template = context
    agent.runner = runner
    first = start(*context)
    assert first['conversation_mode'] == 'fresh'
    assert record(directory)['outcome'] == 'running'
    events(directory, agent.name, identity(runner, 'provider-exact-id'))
    assert conversations.observe(directory, agent.name) is None
    assert record(directory)['conversation_id'] == 'provider-exact-id'
    assert runtime.read_agent_meta(directory, agent.name)['conversation_verified'] is True
    assert conversations.finalize(directory, agent.name, successful=True) is None
    conversations.archive(directory, agent.name)
    session.current_head = 'head-two'
    second = start(*context)
    assert second['conversation_mode'] == 'resume'
    assert second['conversation_id'] == 'provider-exact-id'
    assert second['previous_outcome'] == 'done'
    assert second['previous_snapshot'] == {'head': 'head-one', 'base': 'base-one'}
    assert second['snapshot']['head'] == 'head-two'
    assert second['run_id'] != first['run_id']
    events(directory, agent.name, identity(runner, 'provider-exact-id'))
    assert conversations.finalize(directory, agent.name, successful=True) is None
    assert record(directory)['outcome'] == 'done'


@pytest.mark.parametrize('fresh', [False, True])
def test_fresh_or_incompatible_preserves_archive_and_resets_identity(context, fresh):
    directory, session, agent, template = context
    start(*context)
    events(directory, agent.name, identity(agent.runner, 'old-id'))
    conversations.finalize(directory, agent.name, successful=False)
    log = runtime.agent_log_dir(directory, agent.name)
    (log / 'output.md').write_text('previous reply')
    (directory / 'prompts').mkdir()
    (directory / 'prompts' / 'vera.md').write_text('previous prompt')
    (directory / 'log' / 'vera.log').write_text('previous launcher')
    conversations.archive(directory, agent.name)
    archive = next((directory / 'history' / 'vera').iterdir())
    assert (archive / 'log' / 'output.md').read_text() == 'previous reply'
    assert (archive / 'prompt.md').read_text() == 'previous prompt'
    assert (archive / 'launcher.log').read_text() == 'previous launcher'
    assert json.loads((archive / 'conversation.json').read_text())['conversation_id'] == 'old-id'
    assert not log.exists()
    if not fresh:
        agent.model = 'different-model'
    decision = start(*context, fresh=fresh)
    assert decision['conversation_mode'] == 'fresh'
    assert decision['conversation_id'] is None
    assert decision['previous_outcome'] == 'failed'
    assert record(directory)['conversation_id'] is None


def test_session_and_agent_isolation_and_dry_run(context, tmp_path):
    directory, session, agent, template = context
    start(*context)
    events(directory, agent.name, identity(agent.runner, 'private-id'))
    conversations.finalize(directory, agent.name, successful=True)
    other_agent = replace(agent, name='other')
    decision = conversations.prepare(directory, session, other_agent, 'same-fingerprint')
    assert decision['conversation_id'] is None
    other_session_dir = tmp_path / 'other-session'
    other_session_dir.mkdir()
    other = conversations.prepare(other_session_dir, session, agent, 'same-fingerprint')
    assert other['conversation_id'] is None
    original = (directory / 'conversations' / 'vera.json').read_bytes()
    conversations.prepare(directory, session, agent, 'changed', fresh=True, dry_run=True)
    assert (directory / 'conversations' / 'vera.json').read_bytes() == original


@pytest.mark.parametrize('changed', ['model', 'runner', 'reasoning_effort', 'fast_mode', 'role',
                                    'template', 'persona', 'rules', 'instructions', 'permissions', 'pr'])
def test_fingerprint_tracks_stable_configuration(context, changed):
    directory, session, agent, template = context
    permissions = directory / 'cli.json'
    permissions.write_text('{"permissions":{"deny":["Write(**)"]}}')
    kwargs = {'instructions': 'stable', 'cli_json': str(permissions)}
    before = conversations.fingerprint(*context, **kwargs)
    if changed in {'model', 'runner', 'reasoning_effort', 'fast_mode', 'role'}:
        setattr(agent, changed, {'fast_mode': True, 'runner': 'cursor'}.get(changed, 'changed'))
    elif changed == 'template':
        template.write_text('changed template')
    elif changed == 'persona':
        (directory / 'personas' / agent.persona).write_text('changed persona')
    elif changed == 'rules':
        (Path(session.workspace) / 'AGENTS.md').write_text('changed rules')
    elif changed == 'instructions':
        kwargs['instructions'] = 'changed'
    elif changed == 'permissions':
        permissions.write_text('{"permissions":{"deny":["Write(**)","Shell(**)"]}}')
    else:
        session.github.number += 1
    assert conversations.fingerprint(*context, **kwargs) != before


def test_fingerprint_excludes_changing_snapshot_but_includes_session_and_agent(context, tmp_path):
    directory, session, agent, template = context
    before = conversations.fingerprint(*context)
    session.current_head = 'new-head'
    session.base_ref = 'new-base'
    assert conversations.fingerprint(*context) == before
    assert conversations.fingerprint(tmp_path / 'other-session', session, agent, template) != before
    assert conversations.fingerprint(directory, session, replace(agent, name='other'), template) != before


@pytest.mark.parametrize('runner', ['codex', 'cursor'])
def test_unknown_malformed_stream_starts_fresh_next_time_with_warning(context, runner):
    directory, session, agent, template = context
    agent.runner = runner
    start(*context)
    events(directory, agent.name, '{bad', 'null', '[]', {'type': 'unknown'},
           identity(runner, None), identity(runner, 123), identity(runner, '  '))
    assert conversations.finalize(directory, agent.name, successful=True) is None
    assert 'next pass starts fresh' in runtime.read_agent_meta(directory, agent.name)['conversation_warning']
    conversations.archive(directory, agent.name)
    assert start(*context)['conversation_mode'] == 'fresh'


@pytest.mark.parametrize('returned', ['different-id', None])
@pytest.mark.parametrize('runner', ['codex', 'cursor'])
def test_resumed_identity_must_be_confirmed(context, runner, returned):
    directory, session, agent, template = context
    agent.runner = runner
    start(*context)
    events(directory, agent.name, identity(runner, 'original-id'))
    conversations.finalize(directory, agent.name, successful=True)
    conversations.archive(directory, agent.name)
    assert start(*context)['conversation_id'] == 'original-id'
    events(directory, agent.name, *([identity(runner, returned)] if returned else []))
    error = conversations.finalize(directory, agent.name, successful=True)
    assert error and 'no fresh retry was attempted' in error
    assert runtime.read_agent_meta(directory, agent.name)['conversation_error'] == error
    assert record(directory)['outcome'] == 'failed'
    assert record(directory)['conversation_id'] == 'original-id'


@pytest.mark.parametrize('successful', [False, True])
def test_observed_id_survives_failed_or_interrupted_process(context, successful):
    directory, session, agent, template = context
    start(*context)
    events(directory, agent.name, identity(agent.runner, 'observed-early'))
    conversations.observe(directory, agent.name)
    if not successful:
        conversations.finalize(directory, agent.name, successful=False)
    # No finalize simulates supervisor interruption after observation.
    conversations.archive(directory, agent.name)
    decision = start(*context)
    assert decision['conversation_id'] == 'observed-early'
    assert decision['previous_outcome'] == ('failed' if not successful else 'running')


@pytest.mark.parametrize('runner', ['codex', 'cursor'])
def test_usage_records_raw_counts_without_implying_cache_savings(context, runner):
    directory, session, agent, template = context
    agent.runner = runner
    start(*context)
    event_type = 'turn.completed' if runner == 'codex' else 'result'
    events(directory, agent.name, identity(runner, 'id'),
           {'type': event_type, 'usage': {'input_tokens': 100, 'cached_input_tokens': 70, 'output_tokens': 4}},
           {'type': event_type, 'usage': {'input_tokens': 20, 'cached_input_tokens': 10, 'output_tokens': 6}},
           {'type': event_type, 'usage': {'input_tokens': True, 'cached_input_tokens': -1, 'output_tokens': '9'}})
    conversations.finalize(directory, agent.name, successful=True)
    expected = {'input_tokens': 120, 'cached_input_tokens': 80, 'output_tokens': 10}
    assert runtime.read_agent_meta(directory, agent.name)['usage'] == expected
    assert record(directory)['usage'] == expected


@pytest.mark.parametrize('terminal', [True, False])
def test_cursor_terminal_result_or_interrupted_assistant_fallback(context, terminal):
    directory, session, agent, template = context
    agent.runner = 'cursor'
    start(*context)
    stream = [identity('cursor', 'cursor-id'),
              {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'first'}, {'type': 'tool_use', 'name': 'ignored'}]}},
              {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'second'}]}}]
    if terminal:
        stream.append({'type': 'result', 'session_id': 'cursor-id', 'result': 'terminal answer'})
    events(directory, agent.name, *stream)
    conversations.finalize(directory, agent.name, successful=True)
    assert (runtime.agent_log_dir(directory, agent.name) / 'output.md').read_text() == (
        'terminal answer\n' if terminal else 'first\nsecond\n')


@pytest.mark.parametrize('message', [None, 'bad-message', {'content': None}, {'content': 42}])
def test_malformed_cursor_assistant_event_does_not_discard_valid_state(context, message):
    directory, session, agent, template = context
    agent.runner = 'cursor'
    start(*context)
    events(directory, agent.name, identity('cursor', 'valid-id'),
           {'type': 'assistant', 'message': message},
           {'type': 'result', 'session_id': 'valid-id', 'result': 'valid reply'})
    assert conversations.finalize(directory, agent.name, successful=True) is None
    assert record(directory)['outcome'] == 'done'
    assert (runtime.agent_log_dir(directory, agent.name) / 'output.md').read_text() == 'valid reply\n'


@pytest.mark.parametrize('role', ['reviewer', 'curator'])
def test_followup_refreshes_current_records_and_handles_failed_rebase(context, role):
    directory, session, agent, template = context
    agent.role = role
    decision = {'previous_outcome': 'failed', 'previous_snapshot': {'head': 'old-head', 'base': 'old-base'},
                'snapshot': {'head': 'new-head', 'base': 'new-base'}}
    session.current_head = 'new-head'
    session.base_ref = 'new-base'
    prompt = conversations.followup(session, agent, decision, '/tool path/peanut-review', directory)
    assert 'Previous pass: failed' in prompt
    assert 'old-head' in prompt and 'new-head' in prompt
    assert 'comments --format json' in prompt
    assert 'rebase, base change, or missing old commit' in prompt
    assert 'reassess the full current PR diff' in prompt
    assert 'merge-base --is-ancestor old-head new-head' in prompt
    assert 'only if ancestry holds and the base is unchanged' in prompt
    assert 'diff new-base...new-head' in prompt
    assert 'Old completion signals and approvals do not complete this pass' in prompt
    assert 'signal round-done --author vera' in prompt
    if role == 'curator':
        assert 'comments --include-deleted --format json' in prompt
        assert 'do not act as a reviewer' in prompt
    else:
        assert 'notes --format json' in prompt
        assert 'Earlier unfinished work is not completed review coverage' in prompt


@pytest.mark.parametrize('runner,ssh_target', [('opencode', None), ('codex', 'remote'), ('cursor', 'remote')])
def test_unsupported_transport_never_persists_resumable_conversation(context, runner, ssh_target):
    directory, session, agent, template = context
    agent.runner = runner
    agent.ssh_target = ssh_target
    decision = conversations.prepare(directory, session, agent, 'fingerprint')
    assert decision['conversation_mode'] == 'fresh'
    assert decision['conversation_id'] is None
    assert 'unsupported' in decision['conversation_reason']
    assert not (directory / 'conversations' / 'vera.json').exists()


@pytest.mark.parametrize('runner', ['codex', 'cursor'])
def test_final_observation_detects_identity_change_after_initial_confirmation(context, runner):
    directory, session, agent, template = context
    agent.runner = runner
    start(*context)
    events(directory, agent.name, identity(runner, 'first-id'))
    assert conversations.observe(directory, agent.name) is None
    events(directory, agent.name, identity(runner, 'first-id'), identity(runner, 'different-id'))
    error = conversations.finalize(directory, agent.name, successful=True)
    assert error and 'different conversation ID' in error
    assert record(directory)['outcome'] == 'failed'


def test_old_run_cannot_overwrite_newer_durable_record(context):
    directory, session, agent, template = context
    old = start(*context)
    events(directory, agent.name, identity(agent.runner, 'old-run-id'))
    # A newer prepared invocation owns durable state; late old-supervisor writes
    # must not replace that invocation's identity or outcome.
    current = conversations.prepare(directory, session, agent, 'new-settings')
    assert current['run_id'] != old['run_id']
    assert conversations.observe(directory, agent.name) is None
    conversations.finalize(directory, agent.name, successful=False)
    persisted = record(directory)
    assert persisted['run_id'] == current['run_id']
    assert persisted['conversation_id'] is None
    assert persisted['outcome'] == 'running'


@pytest.mark.parametrize('contents', ['{bad', '[]', '{"version":99,"conversation_id":"untrusted"}'])
def test_corrupt_or_unknown_record_version_falls_back_to_fresh(context, contents):
    directory, session, agent, template = context
    path = directory / 'conversations' / 'vera.json'
    path.parent.mkdir()
    path.write_text(contents)
    decision = conversations.prepare(directory, session, agent, 'fingerprint')
    assert decision['conversation_mode'] == 'fresh'
    assert decision['conversation_id'] is None
    assert record(directory)['version'] == 1
