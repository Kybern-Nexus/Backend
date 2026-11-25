#!/usr/bin/env python3
"""Validate implementation records and render the progress dashboard; no app access."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'docs/implementation/tracking/work-items.json'
OUTPUT = ROOT / 'docs/implementation/status.md'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(rows, label):
    result = {row['id']: row for row in rows}
    require(len(result) == len(rows), f'Duplicate {label} IDs')
    return result


def validate(data):
    require(data['schema_version'] == 1, 'Unsupported tracker schema')
    tasks = unique(data['tasks'], 'task')
    decisions = unique(data['decisions'], 'decision')
    phases = unique(data['phases'], 'phase')
    evidence = unique(data['evidence'], 'evidence')
    require(data['current_focus'] in tasks, 'Unknown current focus')
    product = ROOT / data['requirements_document']
    require(product.is_file(), 'Missing current product specification')
    require((ROOT / data['readiness_document']).is_file(), 'Missing readiness contract')
    reqs = set(re.findall(r'^\| ((?!MP-)[A-Z]+-\d+) \|', product.read_text(), re.M))
    scenarios = set()
    for name in data['scenario_documents']:
        path = ROOT / name
        require(path.is_file(), f'Missing scenario document {name}')
        scenarios.update(re.findall(r'^\| ((?:MP|PP)-\d+) \|', path.read_text(), re.M))
    scenario_covered = set()
    covered = set()
    for e in evidence.values():
        require(e.get('result') in {'passed', 'failed'}, f"Invalid evidence result: {e['id']}")
        require(e.get('task_id') in tasks, f"Unknown evidence task: {e['id']}")
        for key in ['recorded_at', 'revision', 'environment', 'commands', 'report_paths']:
            require(e.get(key), f"Missing {key} in evidence {e['id']}")
        for p in e['report_paths']:
            require((ROOT / p).is_file(), f"Missing evidence report {p}")
    for d in decisions.values():
        require(d['status'] in {'open', 'resolved'}, f"Invalid decision state: {d['id']}")
        if d['status'] == 'resolved':
            require(d.get('resolution') and d.get('owner'), f"Unattributed resolution: {d['id']}")
    for t in tasks.values():
        ident = t['id']
        require(t['status'] in data['statuses'], f'Invalid status: {ident}')
        require(t['phase'] in phases, f'Unknown phase: {ident}')
        require(len(t['depends_on']) == len(set(t['depends_on'])), f'Duplicate dependency: {ident}')
        require(ident not in t['depends_on'], f'Self dependency: {ident}')
        require(all(p in tasks for p in t['depends_on']), f'Unknown dependency: {ident}')
        require(all(p in decisions for p in t['decision_dependencies']), f'Unknown decision: {ident}')
        require(t['acceptance_criteria'] and t['verification_plan'] and t['next_action'], f'Incomplete scope: {ident}')
        require([r['criterion'] for r in t['acceptance_results']] == list(range(1, len(t['acceptance_criteria']) + 1)), f'Acceptance checklist mismatch: {ident}')
        for pattern in t['requirements']:
            if pattern.endswith('-*'):
                matches = {r for r in reqs if r.startswith(pattern[:-1])}
            else:
                matches = {pattern} & reqs
            require(matches, f'Unknown requirement reference {pattern}: {ident}')
            covered.update(matches)
        for pattern in t['scenarios']:
            matches = {r for r in scenarios if r.startswith(pattern[:-1])} if pattern.endswith('-*') else {pattern} & scenarios
            require(matches, f'Unknown scenario reference {pattern}: {ident}')
            scenario_covered.update(matches)
        all_refs = t['evidence_refs'] + [ref for r in t['acceptance_results'] for ref in r['evidence_refs']]
        require(all(ref in evidence and evidence[ref]['task_id'] == ident for ref in all_refs), f'Invalid/misattributed evidence: {ident}')
        for r in t['acceptance_results']:
            require(r['status'] in {'pending', 'passed', 'failed'}, f'Invalid acceptance state: {ident}')
            if r['status'] == 'passed':
                require(r['evidence_refs'] and all(evidence[e].get('result') == 'passed' for e in r['evidence_refs']), f'Acceptance has no passing evidence: {ident}')
        if t['status'] == 'blocked':
            require(t.get('blocker'), f'Blocked task without explanation: {ident}')
        if t['status'] == 'verified':
            require(t.get('owner') and t['implementation_refs'] and t['evidence_refs'], f'Unowned/unevidenced completion: {ident}')
            require(all(r['status'] == 'passed' for r in t['acceptance_results']), f'Unverified acceptance criteria: {ident}')
            require(all(tasks[p]['status'] == 'verified' for p in t['depends_on']), f'Incomplete dependencies: {ident}')
            require(all(decisions[p]['status'] == 'resolved' for p in t['decision_dependencies']), f'Unresolved decisions: {ident}')
    require(reqs <= covered, 'Requirements missing planned coverage: ' + ', '.join(sorted(reqs - covered)))
    require(scenarios <= scenario_covered, 'Scenarios missing planned coverage: ' + ', '.join(sorted(scenarios - scenario_covered)))
    order, visiting, visited = [], set(), set()

    def visit(ident):
        require(ident not in visiting, f'Dependency cycle involving {ident}')
        if ident in visited:
            return
        visiting.add(ident)
        for dep in tasks[ident]['depends_on']:
            visit(dep)
        visiting.remove(ident)
        visited.add(ident)
        order.append(ident)

    for ident in tasks:
        visit(ident)
    gates = unique(data['release_gates'], 'gate')
    require(set(gates) == {f'G-{n:02}' for n in range(1, 9)}, 'Launch gate register mismatch')
    for g in gates.values():
        require(g['status'] in {'pending', 'passed', 'failed', 'accepted-risk'}, f"Invalid gate status: {g['id']}")
        if g['status'] != 'pending':
            require(g.get('owner') and g['evidence_refs'], f"Gate missing owner/evidence: {g['id']}")
            require(all(e in evidence for e in g['evidence_refs']), f"Gate has unknown evidence: {g['id']}")
            if g['status'] == 'passed':
                require(all(evidence[e]['result'] == 'passed' for e in g['evidence_refs']), f"Gate relies on failing evidence: {g['id']}")
            if g['status'] == 'accepted-risk':
                require(all(g.get(k) for k in ['risk', 'mitigation', 'reviewer', 'expires_at']), f"Incomplete risk acceptance: {g['id']}")
    for b in data['baseline_records']:
        require((ROOT / b['evidence']).is_file(), f"Missing historical baseline report: {b['id']}")
    return tasks, decisions, order, len(reqs)


def cell(value):
    return str(value).replace('|', '\\|').replace('\n', ' ')


def render(data, tasks, decisions, order):
    counts = Counter(t['status'] for t in tasks.values())

    def eligibility(t):
        waits = [i for i in t['depends_on'] if tasks[i]['status'] != 'verified']
        choices = [i for i in t['decision_dependencies'] if decisions[i]['status'] != 'resolved']
        if t['status'] == 'verified':
            return 'Verified'
        if t['status'] == 'blocked':
            return 'Blocked: ' + t['blocker']
        if t['status'] == 'deferred':
            return 'Deferred; does not satisfy dependencies'
        parts = []
        if waits:
            parts.append('Needs ' + ', '.join(waits))
        if choices:
            parts.append('Resolve ' + ', '.join(choices))
        return '; '.join(parts) or 'Ready to start / continue'

    def link(path):
        return os.path.relpath(ROOT / path, OUTPUT.parent)

    lines = ['# MartsPlaza implementation status', '',
        '> Generated from tracking/work-items.json. Update the source and regenerate; do not edit this dashboard by hand.', '',
        f"Snapshot updated: {data['last_updated']}. Plan: {data['plan_version']}. Current focus: **{data['current_focus']} — {tasks[data['current_focus']]['title']}**.", '',
        f"**{counts['verified']} of {len(tasks)} new-baseline tasks verified.** This counts verified tasks, not feature completeness or launch approval. Historical baseline checks are recorded separately.", '',
        'No code scan, provider call, test execution or deployment is performed by this generator. A referenced report must be reviewed; structural validation cannot prove that its claims are true.', '',
        '## What comes next', '', eligibility(tasks[data['current_focus']]) + '.', '',
        tasks[data['current_focus']]['next_action'], '',
        'See [incoming review issues 1–8](upstream-review-status.md) for scoped fixes and remaining acceptance.', '',
        ' → '.join(order), '',
        'The line above is one valid topological order, not a mandatory serial schedule. Ready work can proceed when its own dependencies/decisions are satisfied. Phase groups are for readability; notification foundations can begin before all transactional features finish.', '',
        '## Current state counts', '', '| State | Tasks |', '| --- | --- |']
    for status in data['statuses']:
        lines.append(f'| {status} | {counts[status]} |')
    lines += ['', '`planned`: not started under this baseline. `in_progress`: active work or acceptance. `blocked`: an explicit obstacle remains. `implemented`: scoped code exists; full acceptance is incomplete. `verified`: recorded scope and prerequisites have passing evidence. `deferred`: explicitly postponed and cannot unblock dependants. None of these states alone authorizes launch.', '', '## Historically verified development baseline', '', '| Record | Evidence | What it does not establish |', '| --- | --- | --- |']
    for b in data['baseline_records']:
        lines.append(f"| {b['id']} — {cell(b['title'])} | [Historical report]({link(b['evidence'])}) | {cell(b['limitation'])} |")
    for phase in data['phases']:
        lines += ['', '## ' + phase['title'], '', phase['milestone'], '', '| Task | State | Owner | Prerequisites / readiness |', '| --- | --- | --- | --- |']
        for t in data['tasks']:
            if t['phase'] == phase['id']:
                lines.append(f"| [{t['id']} — {cell(t['title'])}](#{t['id'].lower()}) | {t['status']} | {cell(t['owner'] or 'Unassigned (' + t['owner_role'] + ')')} | {cell(eligibility(t))} |")
    lines += ['', '## Decision register', '', 'Resolve engineering details within the affected slice. Product, financial or legal changes need the appropriate accountable decision; no provider capability is assumed.', '', '| Decision | State / owner | Required resolution | Directly gates |', '| --- | --- | --- | --- |']
    for d in data['decisions']:
        gated = ', '.join(t['id'] for t in data['tasks'] if d['id'] in t['decision_dependencies'])
        lines.append(f"| {d['id']} — {cell(d['title'])} | {d['status']} / {cell(d['owner'] or 'Unassigned (' + d['owner_role'] + ')')} | {cell(d['resolution'] or d['next_action'])} | {gated} |")
    lines += ['', '## Task scope and evidence', '', 'Requirement references below are planned coverage, not automatic proof that a requirement is complete. Every acceptance criterion needs its own passing evidence before verification. Shared security/telemetry work still belongs to each relevant slice.', '']
    for t in data['tasks']:
        lines += ['### ' + t['id'], '', '**' + t['title'] + '**', '',
                  'Repositories: ' + ', '.join(t['repositories']) + '. Requirements: ' + ', '.join(t['requirements']) + '.', '',
                  'Scenarios: ' + (', '.join(t['scenarios']) or 'Foundation / cross-cutting checks.') + '.', '',
                  'Next action: ' + t['next_action'], '', 'Acceptance:', '']
        for result, criterion in zip(t['acceptance_results'], t['acceptance_criteria']):
            lines.append(f"- [{'x' if result['status'] == 'passed' else ' '}] {criterion} ({result['status']})")
        lines += ['', 'Verification plan:', ''] + ['- ' + x for x in t['verification_plan']]
        lines += ['', 'Implementation references: ' + (', '.join(t['implementation_refs']) or 'None recorded.'),
                  'Evidence: ' + (', '.join(t['evidence_refs']) or 'None recorded.'), '']
    lines += ['## Release gates', '', f"See [readiness contract]({link(data['readiness_document'])}). All gates remain independently accountable; an engineering task count cannot authorize production.", '', '| Gate | State | Owner | Evidence |', '| --- | --- | --- | --- |']
    for g in data['release_gates']:
        lines.append(f"| {g['id']} | {g['status']} | {cell(g['owner'] or 'Unassigned')} | {', '.join(g['evidence_refs']) or 'None'} |")
    lines += ['', '## Updating progress', '', 'Edit `tracking/work-items.json`, add real acceptance/evidence records, then run:', '', '```sh', '.venv/bin/python scripts/update_implementation_tracker.py --write', '.venv/bin/python scripts/update_implementation_tracker.py --check', '```', '', 'Run these from the backend repository. Verified status requires an owner, implementation references, completed prerequisites/decisions and passing evidence for every acceptance item. Never put secrets, raw chat/bank details or unrestricted security reports in tracker records.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--write', action='store_true', help='validate and regenerate the progress dashboard')
    mode.add_argument('--check', action='store_true', help='validate and fail if dashboard is stale')
    args = parser.parse_args()
    try:
        data = json.loads(SOURCE.read_text())
        tasks, decisions, order, coverage = validate(data)
        text = render(data, tasks, decisions, order)
        if args.write:
            OUTPUT.write_text(text)
        else:
            require(OUTPUT.is_file() and OUTPUT.read_text() == text, 'Dashboard is stale; regenerate with --write')
        print(f'Tracker valid: {len(tasks)} tasks, {len(decisions)} decisions, {coverage} requirements mapped; dependency graph acyclic.')
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f'Tracker validation failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
