"""Contract fixtures for one pinned task across three independent candidate viewport runs."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from loop_factory import REGRESSION_AT, REPLAY_CAPTURE, SKILL, make_packet, replace_artifact, write_json
from test_loop_product_context import _add_artifact, attach_review
from test_loop_redefinition import AFTER, BEFORE, attach_redefinition
from uxloop.contracts import validate_packet
from uxloop.evidence import Evidence
from uxloop.io import GateStop, digest, sha
from uxloop.redefinition import _confirm_failed_target, _preflight_replay


def add_viewport(packet, root, device, width, height):
    source = packet['scenarios'][0]
    viewport = dict(width=width, height=height, device_scale_factor=1)
    scenario = dict(source, id='scenario-' + device, device=device, viewport=viewport)
    records = packet['bundle']['records']
    copies = [a for a in packet['artifacts'] if a['id'] == 'artifact-reference' or
              (a['id'].startswith(('artifact-baseline-', 'artifact-replay-')) and a['id'].count('-') == 2)]
    names = {a['id']: a['id'] + '-' + device for a in copies}
    names.update({source['id']: scenario['id'], source['device']: device, digest(source): digest(scenario)})
    for run in packet['browser_runs'][:2]:
        names[run['id']] = run['phase'] + '-' + device
        session = run['environment']['session_id']
        names[session] = session + '-' + device
    for check in packet['visual_checks'][:2]:
        names[check['id']] = check['id'] + '-' + device

    def rebind(value):
        if isinstance(value, str):
            return names.get(value, value)
        if isinstance(value, list):
            return [rebind(item) for item in value]
        if isinstance(value, dict):
            if value == source['viewport']:
                return viewport.copy()
            return {key: rebind(item) for key, item in value.items()}
        return value

    for item in copies:
        src = root / item['path']
        path = Path('artifacts') / (names[item['id']] + src.suffix)
        if item['kind'] == 'screenshot':
            image = src.read_text().replace('width="390" height="844"', f'width="{width}" height="{height}"')
            (root / path).write_text(image)
        else:
            write_json(root / path, rebind(json.loads(src.read_bytes())))
        packet['artifacts'].append(dict(item, id=names[item['id']], path=str(path), sha256=sha((root / path).read_bytes())))
    packet['scenarios'].append(scenario)
    packet['goal']['scenario_ids'].append(scenario['id'])
    records['scenarios'].append(rebind(records['scenarios'][0]))
    records['runs'].extend(rebind(records['runs'][:2]))
    packet['browser_runs'].extend(rebind(packet['browser_runs'][:2]))
    packet['visual_checks'].extend(rebind(packet['visual_checks'][:2]))
    packet['rounds'][0]['baseline_run_ids'].append(names['baseline-1'])
    replay = packet['replays'][0]
    replay['run_ids'].append(names['replay-1'])
    replay['regression']['scenario_ids'].append(scenario['id'])


def rendered_probe(viewport):
    return dict(ok=True, evidenceScope='rendered_viewport', viewport={'width': viewport['width'], 'height': viewport['height'],
                'scrollWidth': viewport['width'], 'isCoarse': False}, coarseTargetsOutsideViewport=0,
                visualViewport={'width': viewport['width'], 'height': viewport['height'], 'scale': 1},
                deviceWidth=True, initialScaleOne=True, horizontalOverflow=False, viewportFitCover=True, zoomLockViolation=False,
                coarseTouchTargetFailures=[], coarseInputFontFailures=[], nonOverlayShadowHits=[],
                missingAltImages=[], unnamedButtons=[], safeArea={'status': 'not_verified', 'targetCount': 1,
                'insets': {side: 0 for side in ('top', 'right', 'bottom', 'left')}, 'failures': []})


def source_audit():
    return dict(ok=True, evidenceScope='static_source', strict=True, summary={'errors': 0, 'warnings': 0, 'totalViolations': 0},
                violations=[], stack=dict(react=True, vite=True, baseUi=True, motion=True, tanstackQuery=True,
                    tanstackRouter=True, tanstackTable=True, zustand=True, ky=True, skeletonPresent=True,
                    storybook=True, motionDirPresent=True, forbiddenFramework=False, forbiddenUiKit=False,
                    storiesCount=2, motionImportViolations=0),
                surfaceAndResponsive=dict(safeAreaCss=True, dvhUsed=True, coarse16pxFloor=True, reducedMotionCss=True,
                    shadowViolations=0, inlineBoxShadowViolations=0, cardSoupViolations=0, raw100vhViolations=0,
                    glassOpacityZero=0, effectWaterfallHits=0),
                routes={'intro': {'status': 'not_verified'}, 'landing': dict(status='checked', file='index.html',
                                        canonicalOrigin='https://example.test', canonicalPath='/product', htmlPresent=True, deviceWidth=True,
                                        initialScaleOne=True, noZoomLock=True, viewportFitCover=True, ogTitle=True,
                                        ogDescription=True, ogImage=True, canonicalMatchesOgUrl=True, twitterCard=True,
                                        themeColor=True)})


class ResponsiveLoopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.site = self.root / 'site'
        self.site.mkdir()
        shutil.copyfile(SKILL / 'examples/loop/site/index.html', self.site / 'index.html')
        self.packet = p = make_packet(self.root)
        attach_redefinition(p, self.root)
        add_viewport(p, self.root, 'tablet', 768, 1024)
        add_viewport(p, self.root, 'desktop', 1440, 900)
        journey = dict(mobile='scenario-1', tablet='scenario-tablet', desktop='scenario-desktop',
                       head='landing', head_file='index.html', public_origin='https://example.test', story_id='result-link--focused')
        p['goal']['react_ui_journeys'] = [journey]
        pins = {}
        for device in ('tablet', 'desktop'):
            check = next(c for c in p['visual_checks'] if c['id'] == 'visual-baseline-' + device)
            ref = next(a for a in p['artifacts'] if a['id'] == check['reference_artifact_id'])
            pins['scenario-' + device] = dict(check_id=check['id'], preserve_aspects=['alignment', 'spacing'],
                                               reference_sha256=ref['sha256'])
        replace_artifact(p, self.root, 'artifact-redefinition', lambda v: v['items'][0].update(responsive_visual_baselines=pins))
        for run in p['browser_runs']:
            if run['phase'] == 'replay':
                probe = rendered_probe(run['environment']['viewport'])
                probe['capture'] = dict(run_id=run['id'], scenario_digest=run['scenario_digest'], code_revision=run['code_revision'],
                                        origin=run['environment']['origin'], pathname=run['environment']['route'], collected_at=REPLAY_CAPTURE)
                replace_artifact(p, self.root, run['evidence']['runtime'], lambda value: value.update(design_probe=probe))
        replay = p['replays'][0]
        story = {'kind': 'storybook_report', 'replay_id': replay['id'], 'code_revision': replay['regression']['code_revision'],
                 'runner': 'fixture-test-runner 1', 'stories': {journey['story_id']: {'play': 'passed', 'a11y': 'passed'}}}
        aid = _add_artifact(p, self.root, 'test-story', 'storybook_report', story, REGRESSION_AT)
        audit = source_audit()
        audit['capture'] = dict(replay_id=replay['id'], code_revision=replay['regression']['code_revision'], collected_at=REPLAY_CAPTURE)
        replace_artifact(p, self.root, 'artifact-regression', lambda v: v.update(
            run_ids=replay['run_ids'], scenario_ids=p['goal']['scenario_ids'], react_audit=audit, storybook_artifact_id=aid))
        attach_review(p, self.root)

    def cli(self, *args):
        pr = subprocess.run([sys.executable, str(SKILL / 'scripts/ux_loop.py'), *map(str, args)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf8', timeout=20)
        self.assertTrue(pr.stdout, pr.stderr)
        return pr.returncode, json.loads(pr.stdout)

    def improve(self, expected):
        packet = self.root / 'request.json'
        write_json(packet, self.packet)
        code, report = self.cli('improve', packet, '--evidence-root', self.root, '--workspace', self.site,
                                '--checkpoint', self.root / 'checkpoint.json', '--grant', 'code_write',
                                '--actor', 'fixture', '--reason', 'test the local synthetic patch')
        self.assertEqual(code, expected, report.get('reason'))
        return report

    def test_pinned_source_check_through_improve_and_three_viewports(self):
        code, card = self.cli('design-checks', 'PAT-01')
        self.assertEqual(code, 0)
        applied = dict(id=card['id'], application='Preserve the selected product as the layout changes.',
                       check_sha256=card['sha256'], step_id='step-keyboard')
        replace_artifact(self.packet, self.root, 'artifact-redefinition', lambda v: v['items'][0]['principles'].append(applied))
        report = self.improve(0)
        self.assertEqual(report['accepted_fix_ids'], ['fix-1'])
        self.assertFalse(report['product_complete'])
        checked = report['redefinitions'][0]['items'][0]['principles'][-1]
        self.assertEqual((checked['check_sha256'], checked['sources']), (card['sha256'], card['sources']))
        self.assertEqual(report['next_action']['react_ui_journeys'], self.packet['goal']['react_ui_journeys'])

    def test_native_review_card_reaches_existing_improve_and_replay(self):
        review_packet = self.root / 'review-input.json'
        write_json(review_packet, self.packet)
        code, review = self.cli('design-review', review_packet, '--evidence-root', self.root,
                                '--scenario', 'scenario-1', '--check', 'PAT-02')
        self.assertEqual(code, 0)
        self.assertEqual(review['remorswarm_verdict'], 'NOT_RUN')
        self.assertEqual(review['scenario_ids'], ['scenario-1'])
        self.assertEqual(review['unreviewed_scenario_ids'], ['scenario-tablet', 'scenario-desktop'])
        card = review['checks'][0]
        applied = dict(id=card['id'], application='Name the destination before the user commits.',
                       check_sha256=card['sha256'], step_id='step-keyboard')
        replace_artifact(self.packet, self.root, 'artifact-redefinition',
                         lambda v: v['items'][0]['principles'].append(applied))
        report = self.improve(0)
        self.assertEqual(report['accepted_fix_ids'], ['fix-1'])
        self.assertFalse(report['product_complete'])
        checked = report['redefinitions'][0]['items'][0]['principles'][-1]
        self.assertEqual((checked['check_sha256'], checked['sources']), (card['sha256'], card['sources']))
        self.assertEqual(report['next_action']['react_ui_journeys'], self.packet['goal']['react_ui_journeys'])

    def test_tablet_regression_blocks_acceptance_and_grounds_its_correction(self):
        run = next(r for r in self.packet['browser_runs'] if r['id'] == 'replay-tablet')
        run['steps'][1]['actual'] = BEFORE
        replace_artifact(self.packet, self.root, run['steps'][1]['artifact_ids'][0], lambda v: v.update(results=run['steps']))
        self.assertIn('replay-tablet/step-keyboard', self.improve(5)['reason'])

        state = json.loads((self.root / 'checkpoint.json').read_bytes())
        packet = state['packet']
        packet['rounds'].append({'id': 'corrective', 'number': 2})
        tablet = next(r for r in packet['browser_runs'] if r['id'] == 'baseline-tablet')
        current = copy.deepcopy(tablet)
        current.update(id='corrective-baseline', started_at=REGRESSION_AT, ended_at=REGRESSION_AT)
        step_art = 'corrective-steps'
        for step in current['steps']:
            step['artifact_ids'] = [step_art]
        _add_artifact(packet, self.root, step_art, 'steps', dict(kind='steps', run_id=current['id'],
                      scenario_digest=current['scenario_digest'], code_revision=current['code_revision'], results=current['steps']), REGRESSION_AT)
        packet['browser_runs'].append(current)
        evidence = Evidence(packet, self.root)
        original = {'round_id': 'round-1', 'artifact_id': 'artifact-redefinition', 'scenario_id': 'scenario-1'}
        check = {'step_id': 'step-keyboard', 'expected_actual': AFTER}
        proposed = {'round_id': 'corrective', 'baseline_run_id': 'corrective-baseline', 'scenario_id': 'scenario-tablet'}
        _confirm_failed_target(state, evidence, original, check, proposed, 'replay-set-1', None)
        proposed['scenario_id'] = 'scenario-desktop'
        with self.assertRaisesRegex(GateStop, 'predecessor target'):
            _confirm_failed_target(state, evidence, original, check, proposed, 'replay-set-1', None)
        proposed['scenario_id'] = 'scenario-tablet'
        current['steps'][1]['actual'] = AFTER
        replace_artifact(packet, self.root, step_art, lambda v: v.update(results=current['steps']))
        with self.assertRaisesRegex(GateStop, 'new corrective baseline'):
            _confirm_failed_target(state, evidence, original, check, proposed, 'replay-set-1', None)

    def test_tablet_replay_cannot_use_its_own_capture_as_reference(self):
        check = next(c for c in self.packet['visual_checks'] if c['run_id'] == 'replay-tablet')
        check['reference_artifact_id'] = check['actual_artifact_id']
        def substitute(value):
            value['comparison'] = check
            value['inspection']['viewed_artifact_ids'] = [check['actual_artifact_id'], check['reference_artifact_id']]
        replace_artifact(self.packet, self.root, check['comparison_artifact_id'], substitute)
        self.assertIn('approved reference', self.improve(4)['reason'])

    def test_preloaded_correction_cannot_use_incomplete_responsive_replay(self):
        replay = self.packet['replays'][0]
        run = next(r for r in self.packet['browser_runs'] if r['id'] == 'replay-tablet')
        replace_artifact(self.packet, self.root, run['evidence']['runtime'], lambda value: value.pop('design_probe'))
        with self.assertRaises(GateStop) as caught:
            _preflight_replay({'phase': 'plan'}, Evidence(self.packet, self.root), replay, {})
        self.assertEqual(caught.exception.status, 'unknown')

    def test_sourced_lookup_paginates_and_resolves_video_checks(self):
        _, index = self.cli('design-checks', '--surface', 'form')
        self.assertTrue(index['checks'])
        all_ids = []
        offset = 0
        while offset is not None:
            code, page = self.cli('design-checks', '--offset', offset)
            self.assertEqual(code, 0)
            all_ids.extend(row['id'] for row in page['checks'])
            offset = page['next_offset']
        self.assertEqual(len(set(all_ids)), page['total'])
        video_id = next(key for key in all_ids if key.startswith('VID-'))
        code, video = self.cli('design-checks', video_id)
        self.assertEqual(code, 0)
        self.assertTrue(all(s['url'].startswith('https://www.youtube.com/watch?') for s in video['sources']))
        self.assertEqual(len(video['sha256']), 64)

    def test_zero_insets_do_not_prove_notch_clearance(self):
        self.packet['goal']['react_ui_journeys'][0]['require_safe_area'] = True
        self.assertIn('nonzero inset', self.improve(4)['reason'])

    def test_stale_storybook_run_cannot_pass(self):
        replace_artifact(self.packet, self.root, 'test-story', lambda v: v.update(code_revision='0' * 64))
        self.assertIn('Storybook', self.improve(4)['reason'])

    def test_landing_head_for_a_different_page_is_not_evidence(self):
        replace_artifact(self.packet, self.root, 'artifact-regression',
                         lambda v: v['react_audit']['routes']['landing'].update(file='other.html'))
        self.assertEqual(self.improve(4)['status'], 'unknown')

    def test_source_audit_does_not_grant_report_or_patch_writes(self):
        path = self.site / 'package.json'
        path.write_bytes(b'{}\n')
        self.packet['goal']['react_audit_read_paths'] = ['package.json']
        packet = self.root / 'request.json'
        write_json(packet, self.packet)
        code, result = self.cli('improve', packet, '--evidence-root', self.root, '--workspace', self.site,
                                '--checkpoint', self.root / 'checkpoint.json', '--report', path)
        self.assertEqual(code, 2, result)
        self.assertEqual(path.read_bytes(), b'{}\n')
        self.assertFalse((self.root / 'checkpoint.json').exists())
        self.packet['fixes'][0]['changed_paths'].append('package.json')
        self.assertIn('code scope', ' '.join(validate_packet(self.packet)))

    def test_matrix_rejects_relabelled_width_or_unrelated_task(self):
        for change in (lambda p: p['goal']['react_ui_journeys'][0].update(desktop='scenario-tablet'),
                       lambda p: p['scenarios'][1].update(route='/settings')):
            p = copy.deepcopy(self.packet)
            change(p)
            errors = validate_packet(p)
            self.assertTrue(any('journey' in e or 'Responsive variants' in e for e in errors), errors)

    def test_rule_selection_requires_matching_digest_and_target_step(self):
        for field, bad in [('check_sha256', 'f' * 64), ('step_id', [])]:
            code, card = self.cli('design-checks', 'PAT-01')
            self.assertEqual(code, 0)
            applied = dict(id=card['id'], application='Keep the current selection.', check_sha256=card['sha256'], step_id='step-keyboard')
            applied[field] = bad
            replace_artifact(self.packet, self.root, 'artifact-redefinition', lambda v: v['items'][0].update(principles=[applied]))
            self.assertEqual(self.improve(3)['status'], 'blocked')
