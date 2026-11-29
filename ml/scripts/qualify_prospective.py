"""Qualify a small prospective pilot, without creating training partitions.

Observed outcomes remain distinct from data admissibility and distinct faults.
Repeated runs/clones of one project/commit always belong to one temporal group.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

if __package__:
    from .target_snapshot import readonly_snapshot, file_sha256
    from .prospective_features import _check_registry, _utc_ns, _begin_ns, calculate_features, canonical_json, POLICY as FEATURE_POLICY
    from .evaluate_comparisons import evaluate_run
else:
    from target_snapshot import readonly_snapshot, file_sha256
    from prospective_features import _check_registry, _utc_ns, _begin_ns, calculate_features, canonical_json, POLICY as FEATURE_POLICY
    from evaluate_comparisons import evaluate_run

ROOT=Path(__file__).resolve().parents[2]
POLICY='prospective-pilot-qualification-v1'
CLASS=re.compile(r'[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+\Z')


def _digest(value):
    return hashlib.sha256(canonical_json(value).encode('utf-8')).hexdigest()


def _decision(database,run):
    if not database.execute("SELECT 1 FROM sqlite_master WHERE name='decisions' AND type='table'").fetchone():
        return None,None
    row=database.execute('SELECT * FROM decisions WHERE run_id=?',(run['run_id'],)).fetchone()
    if row is None: return None,None
    payload=json.loads(row['payload_json'])
    if not isinstance(payload,dict) or _digest(payload)!=row['payload_sha256']:
        raise ValueError('Decision hash differs from its recorded payload')
    expected={key:run[key] for key in ('run_id','project','repository','head_sha','pom_sha256')}
    if (payload.get('target')!=expected or payload.get('cutoff')!=run['begun_at']
            or payload.get('kind')!='pre_execution_feature_snapshot'
            or payload.get('schema_version')!=1 or row['schema_version']!=1
            or payload.get('policy_version')!=FEATURE_POLICY or row['policy_version']!=FEATURE_POLICY
            or payload.get('recorded_at')!=row['recorded_at'] or payload.get('cutoff_ns')!=_begin_ns(run)
            or payload.get('recorded_at_ns')!=row['recorded_at_ns']
            or type(row['recorded_at_ns']) is not int
            or abs(_utc_ns(row['recorded_at'])-row['recorded_at_ns'])>1000):
        raise ValueError('Decision context differs from its run')
    if _digest(payload.get('history_snapshot'))!=payload.get('history_sha256'):
        raise ValueError('Recorded history hash differs from its snapshot')
    cutoff=_begin_ns(run)
    if not cutoff<=_utc_ns(row['recorded_at']):
        raise ValueError('Decision predates its run')
    if run['state']=='finished_with_reports':
        evidence={r['key']:json.loads(r['value_json']) for r in database.execute(
            "SELECT key,value_json FROM provenance WHERE scope=? AND key IN ('executor','process_exit')",(run['run_id'],))}
        executor,process=evidence.get('executor'),evidence.get('process_exit')
        if not executor or executor.get('kind')!='supervised_local_process' or not process:
            raise ValueError('Decision lacks supervised execution evidence')
        start,end=_utc_ns(process.get('started_at')),_utc_ns(process.get('ended_at'))
        if not _utc_ns(row['recorded_at'])<start<=end<=_utc_ns(run['observed_available_at']):
            raise ValueError('Decision was not recorded before execution and reception')
        if process.get('exit_code')!=run['exit_code']:
            raise ValueError('Process exit evidence differs from the run')
    history=payload['history_snapshot']
    if not isinstance(history,dict) or not isinstance(history.get('runs'),list):
        raise ValueError('Invalid recorded history inventory')
    for previous in history['runs']:
        if (not isinstance(previous,dict) or previous.get('project')!=run['project'] or previous.get('repository')!=run['repository']
                or _utc_ns(previous.get('observed_available_at'))>=cutoff):
            raise ValueError('History contains unavailable or foreign results')
    rebuilt=calculate_features(database,run['run_id'],payload['candidate_classes'])
    # Future rows can now appear in excluded_runs. Compare the actual frozen
    # features, not the reconstructed inventory of all excluded source rows.
    if rebuilt['features']!=payload.get('features'):
        raise ValueError('Recorded features differ from admissible prior observations')
    return payload,row['payload_sha256']


def qualify_snapshot(database_path:Path,expected_sha256:str|None=None)->dict:
    path=Path(database_path).resolve()
    records,run_summaries=[],[]
    with readonly_snapshot(path) as database:
        _check_registry(database)
        digest=file_sha256(path)
        if expected_sha256 is not None and expected_sha256!=digest:
            raise ValueError('Qualification snapshot does not match its expected SHA-256')
        runs=[dict(row) for row in database.execute('SELECT * FROM runs ORDER BY begun_at,run_id')]
        for run in runs:
            payload,decision_hash=_decision(database,run)
            executor_row=database.execute("SELECT value_json FROM provenance WHERE scope=? AND key='executor'",(run['run_id'],)).fetchone()
            executor=json.loads(executor_row[0]) if executor_row else {}
            diagnostic=(executor.get('phase_instrumentation') is not None
                        or executor.get('surefire_run_order') is not None
                        or executor.get('applied_test_order') is not None)
            evaluation=evaluate_run(database,run['run_id']) if payload and payload.get('comparison_plan') else None
            features={row['classname']:row for row in payload['features']} if payload else {}
            changes={row['classname']:row for row in payload.get('comparison_plan',{}).get('class_change_features',[])} if payload else {}
            grouped=defaultdict(list)
            for row in database.execute('SELECT o.*,p.run_id,p.sha256 AS report_sha256 FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=? ORDER BY o.observation_id',(run['run_id'],)):
                grouped[row['classname']].append(dict(row))
            names=list(payload['candidate_classes']) if payload else sorted(grouped)
            names+=sorted(set(grouped)-set(names))
            for name in names:
                values=grouped.get(name,[])
                reasons=[]
                if run['state']!='finished_with_reports': reasons.append('run_not_finished_with_reports')
                if not values: reasons.append('class_observation_missing')
                if len(values)>1: reasons.append('repeated_class_in_run')
                if not isinstance(name,str) or not CLASS.fullmatch(name): reasons.append('unqualified_class_name')
                if values and all(v['testcase_count']==v['skipped'] for v in values): reasons.append('all_methods_skipped')
                label=None
                if len(values)==1 and not reasons:
                    value=values[0]
                    counts=[value[key] for key in ('testcase_count','failures','errors','skipped')]
                    if any(type(n) is not int or n<0 for n in counts) or counts[0]<=0 or sum(counts[1:])>counts[0]:
                        raise ValueError('Inconsistent prospective observation counts')
                    label=int(bool(value['failures'] or value['errors']))
                if payload is None: reasons.append('no_pre_execution_decision')
                elif not payload.get('comparison_plan'): reasons.append('no_pre_execution_change_plan')
                elif evaluation['status']!='evaluated': reasons.append('comparison_context_not_evaluable:'+evaluation['reason'])
                if diagnostic: reasons.append('diagnostic_execution')
                if payload and name not in features: reasons.append('candidate_features_missing')
                if payload and payload.get('comparison_plan') and name not in changes: reasons.append('candidate_change_features_missing')
                records.append({'run_id':run['run_id'],'project':run['project'],'head_sha':run['head_sha'],
                    'repository':run['repository'],'pom_sha256':run['pom_sha256'],'classname':name,
                    'begun_at':run['begun_at'],'observed_available_at':run['observed_available_at'],
                    'observed_failure_label':label,'label_meaning':'observed class failure/error, not a distinct fault',
                    'observation_ids':[v['observation_id'] for v in values],
                    'reports':[{'report_id':v['report_id'],'sha256':v['report_sha256']} for v in values],
                    'counts':[{key:v[key] for key in ('testcase_count','failures','errors','skipped')} for v in values],
                    'execution_context':{key:executor.get(key) for key in ('java_home','java_max_heap_mb','surefire_fork_count','surefire_run_order','phase_instrumentation')},
                    'decision_sha256':decision_hash,'features':features.get(name),'change_features':changes.get(name),
                    'eligible_for_future_dataset':not reasons,'reasons':reasons})
            run_summaries.append({'run_id':run['run_id'],'state':run['state'],'project':run['project'],
                                  'head_sha':run['head_sha'],'diagnostic':diagnostic,'class_rows':len(names)})
    by_commit=defaultdict(list)
    for row in records: by_commit[(row['project'],row['head_sha'])].append(row)
    groups=[]
    for (project,head),rows in sorted(by_commit.items()):
        available=[row['observed_available_at'] for row in rows if row['observed_available_at'] is not None]
        groups.append({'group_key':_digest([project,head]),'project':project,'head_sha':head,
                       'run_ids':sorted(set(row['run_id'] for row in rows)),
                       'repositories':sorted(set(row['repository'] for row in rows)),
                       'first_begin':min((row['begun_at'] for row in rows),key=_utc_ns),
                       'last_available':max(available,key=_utc_ns) if available else None,
                       'row_count':len(rows),'eligible_row_count':sum(row['eligible_for_future_dataset'] for row in rows),
                       'has_observed_failure':any(row['observed_failure_label']==1 for row in rows)})
    return {'schema_version':1,'policy_version':POLICY,'generated_at':datetime.now(timezone.utc).isoformat(),
            'source':{'database':str(path),'sha256':digest},'runs':run_summaries,'records':records,'temporal_groups':groups,
            'counts':{'runs':len(runs),'class_rows':len(records),'projects':len(set(run['project'] for run in runs)),
                      'project_commit_groups':len(groups),'eligible_class_rows':sum(row['eligible_for_future_dataset'] for row in records),
                      'eligible_commit_groups':sum(group['eligible_row_count']>0 for group in groups),
                      'observed_failure_groups':sum(group['has_observed_failure'] for group in groups)},
            'readiness':{'training_ready':False,'partitions_created':False,
                         'reasons':['pilot_scope_only','temporal_partitions_not_preregistered','observed_failures_are_not_distinct_faults']},
            'limits':['Eligibility is row-level preparation, not validation of a training dataset.',
                      'Groups combine all observed clones/repeats of one project/commit; dates are local reception/decision dates, never Git dates.',
                      'A future split must keep every project/commit in one partition and ensure training-label availability precedes evaluated decisions.',
                      'Diagnostic executions remain excluded; XML archives and population should be verified independently.',
                      'No model, train/test split, APFD or CI speedup is produced.']}


def main()->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--expected-sha256')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        output=args.output.resolve()
        if output==args.database.resolve() or output.is_relative_to((ROOT/'data/raw').resolve()):
            raise ValueError('Output must be separate from the database and outside data/raw')
        result=qualify_snapshot(args.database,args.expected_sha256)
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open('x',encoding='utf-8',newline='\n') as stream:
            json.dump(result,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.write('\n')
    except (OSError,ValueError,sqlite3.Error) as exc:
        print(f'Qualification failed: {exc}',file=sys.stderr)
        return 1
    print(json.dumps(result['counts']))
    return 0


if __name__=='__main__': raise SystemExit(main())
