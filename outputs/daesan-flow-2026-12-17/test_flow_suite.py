"""Comprehensive offline reproducible regression suite for flow.py (v2).

Runs purely in temporary directories and never modifies production wiki or
the original `db/` snapshot in this directory.
"""
import fcntl
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

import flow
from local_check import assert_no_private_leak, check_local_duplicates, default_scrub

SAMPLE_ID = '223016631054'
SAMPLE_ID_2 = '223016631099'
PRIVATE_SECRET_SPAN = '비공개예약글에만있는고유문장입니다테스트용민감데이터12345'


def make_engine_db(root, rows):
    db_path = Path(root) / 'engine.sqlite'
    with sqlite3.connect(db_path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS card(
                id text primary key,
                candidate text,
                decision text,
                hits text,
                state text
            );
            CREATE TABLE IF NOT EXISTS source(id text primary key, digest text);
        """)
        for doc_id, cand, dec, state in rows:
            db.execute(
                'INSERT OR REPLACE INTO card VALUES(?,?,?,?,?)',
                (doc_id, json.dumps(cand, ensure_ascii=False), json.dumps(dec, ensure_ascii=False), '{}', state),
            )


def make_doc(doc_id, digest='src_v1', rows=None):
    return {
        'id': doc_id,
        'digest': digest,
        'body': 'body_hash',
        'date': '2026-12-17',
        'rows': rows or {1: '제목', 5: '관찰 근거 문장', 6: '추가 설명'},
    }


def make_candidate(fact='선반 옆면 이음 노출 관찰', hyp='주 시야에 따라 승인 결과가 달라질 수 있음', act='옆면 노출 여부별 샘플 확인'):
    return {'id': SAMPLE_ID, 'rows': [5], 'fact': fact, 'hyp': hyp, 'test': '동일 조건 비교', 'act': act}


def make_decision(novel='신규', G=True, E=False):
    return {'id': SAMPLE_ID, 'G': G, 'E': E, 'F': True, 'V': 2, 'link': '', 'near': 'p1', 'novel': novel, 'relation': '없음', 'reason': '테스트'}


def valid_review(**overrides):
    base = {
        'grounded': True,
        'new': True,
        'useful': True,
        'safe': True,
        'testable': True,
        'duplicate': False,
        'reason': '원문 사실에 기반하며 반증 가능',
    }
    base.update(overrides)
    return base


def make_ask(review_dict=None, model=None, digest='dig_1', exc=None, raw_data=None):
    calls = []

    def ask(target, prompt):
        calls.append((target, prompt))
        if exc is not None:
            raise exc
        if prompt.startswith('인용된 행만 사용해'):
            return {'data': [{'supported': True, 'reason': '시험 근거'}], 'digest': digest, 'model': ['codex-test-model']}
        data = raw_data if raw_data is not None else [review_dict if review_dict is not None else valid_review()]
        return {'data': data, 'digest': digest, 'model': model if model is not None else ['codex-test-model']}

    ask.calls = calls
    return ask


def noop_cycle(folder, root, ask):
    return None


def make_accept(docs_by_name, fail_names=None):
    fail_names = fail_names or {}

    def accept(path):
        if path.name in fail_names:
            raise ValueError(fail_names[path.name])
        return docs_by_name[path.name]

    return accept


def test_normal_approval_and_idempotency():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inbox, dbdir = tmp / 'inbox', tmp / 'db'
        inbox.mkdir()
        (inbox / f'daesan3833_{SAMPLE_ID}.txt').write_text('dummy', encoding='utf-8')
        doc = make_doc(SAMPLE_ID)
        cand = make_candidate()
        dec = make_decision()
        make_engine_db_dir = dbdir
        dbdir.mkdir()
        make_engine_db(make_engine_db_dir, [(SAMPLE_ID, cand, dec, '현장 검증 후보')])

        hits = {'p1': {'score': 0.12, 'title': '공개글', 'state': 'published', 'span': '공개 비교 문장'}}
        ask = make_ask(model=['gpt-test'], digest='d_ok')
        flow.run(
            inbox,
            dbdir,
            ask=ask,
            cycle_fn=noop_cycle,
            accept_fn=make_accept({f'daesan3833_{SAMPLE_ID}.txt': doc}),
            rank_fn=lambda _c: hits,
            scrub_fn=default_scrub,
        )
        assert len(ask.calls) == 2

        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            ev = out.execute(
                'SELECT status, review_version, prompt_hash, index_hash, model, status_reason, issue FROM evaluation WHERE id=?',
                (SAMPLE_ID,),
            ).fetchone()
            assert ev[0] == '기획 검토'
            assert ev[1] == flow.REVIEW_VERSION
            assert ev[2] == flow.PROMPT_HASH
            assert len(ev[3]) == 64
            assert ev[4] == 'gpt-test'
            assert ev[5] == 'ok'
            issue = json.loads(ev[6])
            assert issue['search_scores_public'] == {'p1': 0.12}
            assert issue['local_hits'] == []
            assert issue['decision_flags'] == {'novel': '신규', 'G': True, 'E': False}

            cand_row = out.execute('SELECT id, proposal_fingerprint, review_version, source_hash FROM candidate WHERE id=?', (SAMPLE_ID,)).fetchone()
            assert cand_row[0] == SAMPLE_ID
            assert len(cand_row[1]) == 64
            assert cand_row[2] == flow.REVIEW_VERSION
            assert cand_row[3] == 'src_v1'
            assert out.execute('PRAGMA integrity_check').fetchone() == ('ok',)

        # Rerun must make zero model calls
        ask_rerun = make_ask(exc=AssertionError('unexpected model call'))
        flow.run(
            inbox,
            dbdir,
            ask=ask_rerun,
            cycle_fn=noop_cycle,
            accept_fn=make_accept({f'daesan3833_{SAMPLE_ID}.txt': doc}),
            rank_fn=lambda _c: hits,
            scrub_fn=default_scrub,
        )
        assert len(ask_rerun.calls) == 0


def test_failure_preserves_prior_candidate_and_retries():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inbox, dbdir = tmp / 'inbox', tmp / 'db'
        inbox.mkdir()
        dbdir.mkdir()
        fname = f'daesan3833_{SAMPLE_ID}.txt'
        (inbox / fname).write_text('dummy', encoding='utf-8')
        doc1 = make_doc(SAMPLE_ID, digest='src_v1')
        cand = make_candidate()
        dec = make_decision()
        make_engine_db(dbdir, [(SAMPLE_ID, cand, dec, '현장 검증 후보')])
        hits = {'p1': {'score': 0.1, 'title': '공개', 'state': 'published', 'span': '비교'}}

        # 1) Initial failure: inserts '실패' in evaluation, zero candidates
        flow.run(
            inbox, dbdir,
            ask=make_ask(exc=TimeoutError('cli timeout')),
            cycle_fn=noop_cycle,
            accept_fn=make_accept({fname: doc1}),
            rank_fn=lambda _c: hits,
            scrub_fn=default_scrub,
        )
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('SELECT status FROM evaluation WHERE id=?', (SAMPLE_ID,)).fetchone() == ('실패',)
            assert out.execute('SELECT count(*) FROM candidate').fetchone() == (0,)

        # 2) Retry succeeds: promotes to '기획 검토'
        flow.run(
            inbox, dbdir,
            ask=make_ask(digest='d_retry_ok'),
            cycle_fn=noop_cycle,
            accept_fn=make_accept({fname: doc1}),
            rank_fn=lambda _c: hits,
            scrub_fn=default_scrub,
        )
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('SELECT status FROM evaluation WHERE id=?', (SAMPLE_ID,)).fetchone() == ('기획 검토',)
            assert out.execute('SELECT count(*) FROM candidate WHERE id=?', (SAMPLE_ID,)).fetchone() == (1,)

        # 3) Source updates (cache invalidated) AND model crashes mid-way:
        #    prior valid candidate MUST be preserved!
        doc2 = make_doc(SAMPLE_ID, digest='src_v2')
        flow.run(
            inbox, dbdir,
            ask=make_ask(exc=RuntimeError('codex CLI exit 1')),
            cycle_fn=noop_cycle,
            accept_fn=make_accept({fname: doc2}),
            rank_fn=lambda _c: hits,
            scrub_fn=default_scrub,
        )
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('SELECT status, source_hash FROM evaluation WHERE id=?', (SAMPLE_ID,)).fetchone() == ('기획 검토', 'src_v1')
            assert out.execute('SELECT count(*) FROM candidate WHERE id=?', (SAMPLE_ID,)).fetchone() == (1,)
            events = [r[0] for r in out.execute('SELECT event FROM evaluation_history WHERE id=? ORDER BY seq', (SAMPLE_ID,))]
            assert events == ['evaluation_failed', 'evaluated', 'source_tampered', 'evaluation_failed']
            assert out.execute('SELECT count(*) FROM active_candidates').fetchone() == (0,)


def test_partial_and_invalid_responses():
    doc = make_doc(SAMPLE_ID)
    cand = make_candidate()
    dec = make_decision()
    hits = {'p1': {'score': 0.1, 'title': '공개', 'state': 'published', 'span': '비교'}}

    bad_payloads = [
        [],
        [valid_review(), valid_review()],
        [{'grounded': True}],
        [dict(valid_review(), extra=True)],
        [dict(valid_review(), safe='true')],
        [dict(valid_review(), reason='   ')],
        'not-a-list',
    ]
    for raw in bad_payloads:
        try:
            flow.evaluate(doc, cand, dec, make_ask(raw_data=raw), rank_fn=lambda _c: hits, scrub_fn=default_scrub)
            raise AssertionError(f'should have rejected payload: {raw}')
        except ValueError:
            pass


def test_index_hash_invalidation():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inbox, dbdir = tmp / 'inbox', tmp / 'db'
        inbox.mkdir()
        dbdir.mkdir()
        fname = f'daesan3833_{SAMPLE_ID}.txt'
        (inbox / fname).write_text('dummy', encoding='utf-8')
        doc = make_doc(SAMPLE_ID)
        cand = make_candidate()
        dec = make_decision()
        make_engine_db(dbdir, [(SAMPLE_ID, cand, dec, '현장 검증 후보')])

        ask1 = make_ask(digest='d1')
        flow.run(
            inbox, dbdir, ask=ask1, cycle_fn=noop_cycle,
            accept_fn=make_accept({fname: doc}),
            rank_fn=lambda _c: {'p1': {'score': 0.1, 'title': 'A', 'state': 'published', 'span': 'a'}},
            scrub_fn=default_scrub,
        )
        assert len(ask1.calls) == 2

        # Changed search baseline MUST trigger re-evaluation
        ask2 = make_ask(digest='d2')
        flow.run(
            inbox, dbdir, ask=ask2, cycle_fn=noop_cycle,
            accept_fn=make_accept({fname: doc}),
            rank_fn=lambda _c: {'p1': {'score': 0.1, 'title': 'A', 'state': 'published', 'span': 'a'},
                                'p2': {'score': 0.25, 'title': 'B', 'state': 'published', 'span': 'b'}},
            scrub_fn=default_scrub,
        )
        assert len(ask2.calls) == 2


def test_concurrent_lock():
    with tempfile.TemporaryDirectory() as tmp:
        dbdir = Path(tmp) / 'db'
        dbdir.mkdir()
        lock_path = dbdir / 'flow.lock'
        with lock_path.open('w') as holder:
            fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                with flow.acquire_lock(dbdir):
                    raise AssertionError('lock should have been busy')
            except RuntimeError as exc:
                assert 'flow lock busy' in str(exc)


def test_cross_id_duplicate_candidate():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inbox, dbdir = tmp / 'inbox', tmp / 'db'
        inbox.mkdir()
        dbdir.mkdir()
        f1 = f'daesan3833_{SAMPLE_ID}.txt'
        f2 = f'daesan3833_{SAMPLE_ID_2}.txt'
        (inbox / f1).write_text('1', encoding='utf-8')
        (inbox / f2).write_text('2', encoding='utf-8')

        cand1 = make_candidate(hyp='같은 가설 문구', act='같은 행동 문구')
        cand2 = dict(make_candidate(hyp='같은 가설 문구!', act='같은 행동 문구.'), id=SAMPLE_ID_2)
        dec1 = make_decision()
        dec2 = dict(make_decision(), id=SAMPLE_ID_2)
        make_engine_db(dbdir, [(SAMPLE_ID, cand1, dec1, '현장 검증 후보'), (SAMPLE_ID_2, cand2, dec2, '현장 검증 후보')])

        flow.run(
            inbox, dbdir,
            ask=make_ask(),
            cycle_fn=noop_cycle,
            accept_fn=make_accept({f1: make_doc(SAMPLE_ID, 'h1'), f2: make_doc(SAMPLE_ID_2, 'h2')}),
            rank_fn=lambda _c: {},
            scrub_fn=default_scrub,
        )
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            statuses = dict(out.execute('SELECT id, status FROM evaluation').fetchall())
            assert statuses[SAMPLE_ID] == '기획 검토'
            assert statuses[SAMPLE_ID_2] == '보류'
            issue2 = json.loads(out.execute('SELECT issue FROM evaluation WHERE id=?', (SAMPLE_ID_2,)).fetchone()[0])
            assert issue2['duplicate_of'] == SAMPLE_ID
            assert out.execute('SELECT count(*) FROM candidate').fetchone() == (1,)


def test_stale_missing_and_tampered_source():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inbox, dbdir = tmp / 'inbox', tmp / 'db'
        inbox.mkdir()
        dbdir.mkdir()
        fname = f'daesan3833_{SAMPLE_ID}.txt'
        (inbox / fname).write_text('ok', encoding='utf-8')
        make_engine_db(dbdir, [(SAMPLE_ID, make_candidate(), make_decision(), '현장 검증 후보')])

        flow.run(
            inbox, dbdir, ask=make_ask(), cycle_fn=noop_cycle,
            accept_fn=make_accept({fname: make_doc(SAMPLE_ID)}),
            rank_fn=lambda _c: {}, scrub_fn=default_scrub,
        )
        # Tampered file
        flow.run(
            inbox, dbdir, ask=make_ask(exc=AssertionError('must not call')), cycle_fn=noop_cycle,
            accept_fn=make_accept({}, fail_names={fname: 'archive'}),
            rank_fn=lambda _c: {}, scrub_fn=default_scrub,
        )
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('SELECT count(*) FROM candidate').fetchone() == (1,)
            assert out.execute('SELECT count(*) FROM active_candidates').fetchone() == (0,)
        # Deleted file
        (inbox / fname).unlink()
        flow.run(
            inbox, dbdir, ask=make_ask(exc=AssertionError('must not call')), cycle_fn=noop_cycle,
            accept_fn=make_accept({}), mode='full',
            rank_fn=lambda _c: {}, scrub_fn=default_scrub,
        )
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            events = [r[0] for r in out.execute('SELECT event FROM evaluation_history WHERE id=? ORDER BY seq', (SAMPLE_ID,))]
            assert events == ['evaluated', 'source_tampered', 'stale_missing']
            assert out.execute('SELECT count(*) FROM active_candidates').fetchone() == (0,)
        (inbox / fname).write_text('ok', encoding='utf-8')
        flow.run(inbox, dbdir, ask=make_ask(exc=AssertionError('must not call')), cycle_fn=noop_cycle,
                 accept_fn=make_accept({fname: make_doc(SAMPLE_ID)}), rank_fn=lambda _c: {}, scrub_fn=default_scrub)
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('SELECT count(*) FROM active_candidates').fetchone() == (1,)


def test_partial_and_full_scope():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        inbox, dbdir = root / 'inbox', root / 'db'
        inbox.mkdir()
        dbdir.mkdir()
        fname = f'daesan3833_{SAMPLE_ID}.txt'
        (inbox / fname).write_text('ok')
        make_engine_db(dbdir, [(SAMPLE_ID, make_candidate(), make_decision(), '현장 검증 후보')])
        kwargs = dict(cycle_fn=noop_cycle, accept_fn=make_accept({fname: make_doc(SAMPLE_ID)}),
                      rank_fn=lambda _c: {}, scrub_fn=default_scrub)
        flow.run(inbox, dbdir, ask=make_ask(), **kwargs)
        (inbox / fname).unlink()
        flow.run(inbox, dbdir, ask=make_ask(exc=AssertionError('unexpected')), mode='partial', **kwargs)
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('select count(*) from active_candidates').fetchone() == (1,)
        flow.run(inbox, dbdir, ask=make_ask(exc=AssertionError('unexpected')), mode='full', **kwargs)
        with sqlite3.connect(dbdir / 'candidates.sqlite') as out:
            assert out.execute('select count(*) from active_candidates').fetchone() == (0,)
            assert out.execute('select count(*) from candidate').fetchone() == (1,)
        try:
            flow.run(root / 'missing', dbdir, ask=make_ask(), mode='full', **kwargs)
            raise AssertionError('missing directory accepted')
        except ValueError:
            pass


def test_citation_requires_support():
    doc = make_doc(SAMPLE_ID)
    candidate = make_candidate()
    decision = make_decision()
    def ask(target, prompt):
        if prompt.startswith('인용된 행만 사용해'):
            return {'data': [{'supported': False, 'reason': '무관한 인용'}], 'digest': 'citation-digest'}
        return {'data': [valid_review()], 'digest': 'review-digest'}
    result = flow.evaluate(doc, candidate, decision, ask, rank_fn=lambda _c: {},
                           scrub_fn=default_scrub, return_meta=True)
    assert not result['approved']
    assert 'citation_not_supported' in result['reasons']
    assert result['citation_digest'] == 'citation-digest'


def test_local_private_paraphrase_and_privacy_guard():
    cand = make_candidate(
        fact='MDF 원공장이 한 곳인데 거래처가 여러 곳으로 보임',
        hyp='공급 중단 시 납품업체가 동시에 차질이 생길 수 있음',
        act='같은 공장 여부를 기준으로 매입창구를 분산 확인',
    )
    # Cosine is below 0.18, yet paraphrased decision axis '조달 위험' matches!
    hits = {
        'p1': {'score': 0.10, 'title': '공개글', 'state': 'published', 'span': '공개 텍스트'},
        'w9': {'score': 0.08, 'title': '비공개 예약글', 'state': 'reserved', 'span': PRIVATE_SECRET_SPAN + ' 단일 제조원 생산라인과 구매선 공급위험 점검'},
    }
    findings = check_local_duplicates(cand, hits)
    assert len(findings) == 1
    assert findings[0]['id'] == 'w9'
    assert 'decision_axis_match' in findings[0]['signals']
    assert '조달 위험' in findings[0]['axes']

    ask = make_ask()
    res = flow.evaluate(
        make_doc(SAMPLE_ID), cand, make_decision(), ask,
        rank_fn=lambda _c: hits, scrub_fn=default_scrub, return_meta=True,
    )
    assert not res['approved']
    assert 'local_private_overlap' in res['reasons']
    # Confirm private text NEVER appeared in outbound prompt
    assert PRIVATE_SECRET_SPAN not in ask.calls[0][1]

    # Leak detector itself must catch leaks
    try:
        assert_no_private_leak('leak ' + PRIVATE_SECRET_SPAN + ' 단일 제조원', hits)
        raise AssertionError('should detect leak')
    except ValueError as exc:
        assert 'private text leak' in str(exc)

    # Full local corpus scan catches overlap even when absent from top-2 hits
    extra = [{'id': 'w99', 'text': '방별 주문표에서 사양 누락 여부를 대조한다'}]
    cand_order = make_candidate(fact='방별 사양 누락', hyp='전도 위험', act='위치별 주문표 대조')
    found_extra = check_local_duplicates(cand_order, {}, local_corpus=extra)
    assert len(found_extra) == 1 and found_extra[0]['id'] == 'w99'
    assert '사양 대응' in found_extra[0]['axes']


def test_all_gate_rejections():
    doc = make_doc(SAMPLE_ID)
    cand = make_candidate()
    dec = make_decision()
    for key in ('grounded', 'new', 'useful', 'safe', 'testable'):
        assert not flow.evaluate(doc, cand, dec, make_ask(valid_review(**{key: False})), rank_fn=lambda _c: {}, scrub_fn=default_scrub)[2]
    assert not flow.evaluate(doc, cand, dec, make_ask(valid_review(duplicate=True)), rank_fn=lambda _c: {}, scrub_fn=default_scrub)[2]
    assert not flow.evaluate(doc, cand, make_decision(novel='보강'), make_ask(), rank_fn=lambda _c: {}, scrub_fn=default_scrub)[2]
    assert not flow.evaluate(doc, cand, make_decision(G=False), make_ask(), rank_fn=lambda _c: {}, scrub_fn=default_scrub)[2]
    assert not flow.evaluate(doc, cand, make_decision(E=True), make_ask(), rank_fn=lambda _c: {}, scrub_fn=default_scrub)[2]


def test_legacy_v1_db_migration():
    orig_db = flow.ROOT / 'db' / 'candidates.sqlite'
    if not orig_db.exists():
        print('SKIP legacy migration (original db not present)')
        return
    with tempfile.TemporaryDirectory() as tmp:
        copy_db = Path(tmp) / 'candidates.sqlite'
        shutil.copy2(orig_db, copy_db)
        with sqlite3.connect(copy_db) as out:
            before_ev = out.execute('SELECT id, status, source_hash, proposal_hash FROM evaluation ORDER BY id').fetchall()
            before_cand = out.execute('SELECT id, limitation FROM candidate ORDER BY id').fetchall()
            flow.ensure_schema(out)
            after_ev = out.execute('SELECT id, status, source_hash, proposal_hash FROM evaluation ORDER BY id').fetchall()
            after_cand = out.execute('SELECT id, limitation FROM candidate ORDER BY id').fetchall()
            assert before_ev == after_ev
            assert before_cand == after_cand
            assert out.execute('PRAGMA integrity_check').fetchone() == ('ok',)


def main():
    tests = [
        test_normal_approval_and_idempotency,
        test_failure_preserves_prior_candidate_and_retries,
        test_partial_and_invalid_responses,
        test_index_hash_invalidation,
        test_concurrent_lock,
        test_cross_id_duplicate_candidate,
        test_stale_missing_and_tampered_source,
        test_partial_and_full_scope,
        test_citation_requires_support,
        test_local_private_paraphrase_and_privacy_guard,
        test_all_gate_rejections,
        test_legacy_v1_db_migration,
    ]
    for fn in tests:
        fn()
        print('PASS', fn.__name__)
    print(f'ALL {len(tests)}/{len(tests)} TESTS PASSED')


if __name__ == '__main__':
    main()
