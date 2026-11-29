"""Prepare a retrospective grouped temporal split, without fitting any model.

Overlapping lifetimes of repeated commits form indivisible time components.
Recorded features retain progressive observed history with frozen future model
parameters; this is explicitly not a blind, batch-frozen-history evaluation.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import sys

if __package__:
    from .qualify_prospective import qualify_snapshot
    from .prospective_features import _begin_ns,_utc_ns,calculate_features,canonical_json
    from .target_snapshot import readonly_snapshot,file_sha256
else:
    from qualify_prospective import qualify_snapshot
    from prospective_features import _begin_ns,_utc_ns,calculate_features,canonical_json
    from target_snapshot import readonly_snapshot,file_sha256

ROOT=Path(__file__).resolve().parents[2]
POLICY='prospective-temporal-components-v1'
PARTITIONS=('train','validation','test')
HISTORY_FEATURES=('history_count','failed_history_count','failure_rate','duration_count',
                  'mean_duration_seconds','last_label','last_duration_seconds',
                  'last_observation_ambiguous','seconds_since_last_observation','seconds_since_last_failure')
CHANGE_FEATURES=('name_proximity_score','changed_java_file_count')
FEATURE_NAMES=HISTORY_FEATURES+CHANGE_FEATURES


def _digest(value):
    return hashlib.sha256(canonical_json(value).encode('utf-8')).hexdigest()


def _object(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError('Duplicate JSON key: '+key)
        result[key]=value
    return result


def load_protocol(path:Path)->dict:
    data=Path(path).read_bytes()
    if len(data)>65536: raise ValueError('Split protocol is too large')
    plan=json.loads(data.decode('utf-8'),object_pairs_hook=_object,
                    parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite protocol number')))
    if (not isinstance(plan,dict) or type(plan.get('schema_version')) is not int or plan['schema_version']!=1
            or plan.get('kind')!='temporal_split_protocol' or plan.get('policy_version')!=POLICY
            or plan.get('retrospective') is not True or plan.get('heldout_blind') is not False
            or plan.get('history_mode')!='progressive_observed_history_frozen_parameters'
            or plan.get('partition_unit')!='overlap_components_of_project_commit_groups'
            or plan.get('allocation_rule')!='floor_train_validation_min1_test_remainder_v1'
            or type(plan.get('allow_legacy_supervised_history')) is not bool
            or not isinstance(plan.get('source_sha256'),str)
            or not re.fullmatch(r'[0-9a-f]{64}',plan['source_sha256'])):
        raise ValueError('Unsupported temporal split protocol')
    _utc_ns(plan.get('recorded_at'))
    _weights(plan.get('weights'))
    support=plan.get('minimum_support')
    if not isinstance(support,dict) or set(support)!=set(PARTITIONS):
        raise ValueError('Explicit minimum support is required for all partitions')
    for value in support.values():
        if (not isinstance(value,dict) or set(value)!={'groups','positive_groups','negative_rows'}
                or any(type(n) is not int or n<1 for n in value.values())):
            raise ValueError('Minimum support must contain positive integer floors')
    return plan


def _weights(weights):
    if (not isinstance(weights,dict) or set(weights)!=set(PARTITIONS)
            or any(type(n) is not int or n<=0 for n in weights.values()) or sum(weights.values())!=100):
        raise ValueError('Partition weights must be positive integers summing to 100')


def allocate_components(count:int,weights:dict)->dict|None:
    """Floor train/validation, minimum one, reserve one test; rest goes to test."""
    _weights(weights)
    if type(count) is not int or count<0: raise ValueError('Invalid time component count')
    if count<3: return None
    train=max(1,count*weights['train']//100)
    validation=max(1,count*weights['validation']//100)
    while train+validation>count-1:
        if train>1: train-=1
        else: validation-=1
    return {'train':train,'validation':validation,'test':count-train-validation}


def merge_intervals(groups:list[dict])->list[dict]:
    """Merge touching intervals transitively; sorted labels are never consulted."""
    if not isinstance(groups,list) or any(not isinstance(group,dict) for group in groups):
        raise ValueError('Group intervals must be a list of objects')
    keys=set()
    for group in groups:
        if (not isinstance(group.get('group_key'),str) or group['group_key'] in keys
                or type(group.get('start_ns')) is not int or type(group.get('end_ns')) is not int
                or group['end_ns']<group['start_ns']):
            raise ValueError('Invalid or repeated group interval')
        keys.add(group['group_key'])
    components=[]
    for group in sorted(groups,key=lambda row:(row['start_ns'],row['end_ns'],row['group_key'])):
        if not components or group['start_ns']>components[-1]['end_ns']:
            components.append({'component_id':len(components),'start_ns':group['start_ns'],
                               'end_ns':group['end_ns'],'group_keys':[group['group_key']]})
        else:
            components[-1]['end_ns']=max(components[-1]['end_ns'],group['end_ns'])
            components[-1]['group_keys'].append(group['group_key'])
    return components


def _audit_histories(database,qualification,plan):
    """Check frozen contributing inventories and diagnostic provenance as well as aggregates."""
    runs={r['run_id']:dict(r) for r in database.execute('SELECT * FROM runs')}
    payloads={}
    evidence={}
    for row in database.execute("SELECT scope,value_json FROM provenance WHERE key='executor'"):
        evidence[row['scope']]=json.loads(row['value_json'])
    targets={r['run_id'] for r in qualification['records'] if r['eligible_for_future_dataset']}
    references={}
    legacy=set()
    for run_id in sorted(targets):
        row=database.execute('SELECT payload_json FROM decisions WHERE run_id=?',(run_id,)).fetchone()
        payload=json.loads(row[0]);payloads[run_id]=payload
        rebuilt=calculate_features(database,run_id,payload['candidate_classes'])
        frozen=payload['history_snapshot']
        # excluded_runs legitimately grows when later runs are collected.
        for key in ('available_run_ids','runs','groups'):
            if frozen.get(key)!=rebuilt['history_snapshot'].get(key):
                raise ValueError('Frozen history inventory differs from registry: '+run_id)
        for group in frozen['groups']:
            if group['status']!='eligible': continue
            source_id=group['run_id']
            source=runs.get(source_id)
            executor=evidence.get(source_id)
            if source is None or source['state']!='finished_with_reports':
                raise ValueError('Contributing history is absent or unfinished')
            if _utc_ns(source['observed_available_at'])>=_begin_ns(runs[run_id]):
                raise ValueError('History result was unavailable at the target cutoff')
            if not isinstance(executor,dict) or executor.get('kind')!='supervised_local_process':
                raise ValueError('Contributing history lacks supervised execution evidence')
            command=executor.get('command')
            if not isinstance(command,list) or not command or any(not isinstance(v,str) for v in command):
                raise ValueError('History command provenance is missing or invalid')
            if (executor.get('phase_instrumentation') is not None or executor.get('surefire_run_order') is not None
                    or executor.get('applied_test_order') is not None
                    or any(v.startswith(('-Dsurefire.runOrder=','-javaagent:')) for v in command)):
                raise ValueError('Diagnostic execution contributed to recorded history: '+source_id)
            if not {'phase_instrumentation','surefire_run_order'}<=set(executor):
                if not plan['allow_legacy_supervised_history']:
                    raise ValueError('Legacy history lacks explicit diagnostic context')
                legacy.add(source_id)
            references[(run_id,group['classname'])]=references.get((run_id,group['classname']),[])+[source_id]
    return runs,payloads,references,sorted(legacy)


def _feature_vector(row):
    output={}
    for names,source in ((HISTORY_FEATURES,row['features']),(CHANGE_FEATURES,row['change_features'])):
        if not isinstance(source,dict) or source.get('classname')!=row['classname']:
            raise ValueError('Missing or inconsistent recorded feature row')
        for name in names:
            if name not in source: raise ValueError('Missing required recorded feature: '+name)
            value=source[name]
            if name=='last_observation_ambiguous':
                if type(value) is not bool: raise ValueError('Invalid ambiguity feature')
            elif value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<0):
                raise ValueError('Invalid numeric recorded feature')
            output[name]=value
    return output


def partition_qualified(qualification:dict,runs:dict,weights:dict,minimum_support:dict)->dict:
    """Pure grouping/allocation stage. Runs use the authoritative registry timestamps."""
    _weights(weights)
    grouped=defaultdict(list)
    for row in qualification['records']: grouped[(row['project'],row['head_sha'])].append(row)
    groups=[]
    for (project,head),rows in sorted(grouped.items()):
        eligible=[r for r in rows if r['eligible_for_future_dataset']]
        members=[r for r in runs.values() if r['project']==project and r['head_sha']==head]
        if not members: raise ValueError('Group is absent from the registry')
        starts=[_begin_ns(run) for run in members]
        ends=[]
        for run in members:
            if run['observed_available_at'] is not None:
                end=_utc_ns(run['observed_available_at'])
                if end<_begin_ns(run): raise ValueError('Group availability predates its beginning')
                ends.append(end)
        reasons=[]
        if not eligible: reasons.append('no_eligible_rows')
        if len(ends)!=len(members): reasons.append('group_availability_unknown')
        groups.append({'group_key':_digest([project,head]),'project':project,'head_sha':head,
                       'run_ids':sorted(r['run_id'] for r in members),'row_count':len(rows),
                       'eligible_row_count':len(eligible),'start_ns':min(starts),
                       'end_ns':max(ends) if len(ends)==len(members) else None,
                       'partition':None,'component_id':None,'reasons':reasons})
    components=merge_intervals([g for g in groups if not g['reasons']])
    allocation=allocate_components(len(components),weights)
    assigned={}
    if allocation is not None:
        position=0
        for name in PARTITIONS:
            for component in components[position:position+allocation[name]]:
                component['partition']=name
                for key in component['group_keys']: assigned[key]=(name,component['component_id'])
            position+=allocation[name]
    for group in groups:
        if group['group_key'] in assigned:
            group['partition'],group['component_id']=assigned[group['group_key']]
        elif not group['reasons']:
            group['reasons'].append('fewer_than_three_time_components')
    index={(g['project'],g['head_sha']):g for g in groups}
    partitions={name:[] for name in PARTITIONS}
    exclusions=[]
    for row in qualification['records']:
        group=index[(row['project'],row['head_sha'])]
        if not row['eligible_for_future_dataset'] or group['partition'] is None:
            exclusions.append({'run_id':row['run_id'],'classname':row['classname'],
                               'group_key':group['group_key'],'observed_failure_label':row['observed_failure_label'],
                               'reasons':list(dict.fromkeys([*row['reasons'],*group['reasons']]))})
            continue
        label=row['observed_failure_label']
        if type(label) is not int or label not in (0,1): raise ValueError('Eligible row has an unknown label')
        partitions[group['partition']].append({
            'identity':{key:row[key] for key in ('run_id','project','head_sha','repository','classname')},
            'group_key':group['group_key'],'component_id':group['component_id'],
            'features':_feature_vector(row),'label':label,
            'cutoff_ns':_begin_ns(runs[row['run_id']]),'observed_available_at':row['observed_available_at'],
            'lineage':{'decision_sha256':row['decision_sha256'],'observation_ids':row['observation_ids'],
                       'reports':row['reports'],'execution_context':row['execution_context']}})
    stats={}
    failures=[]
    for name,rows in partitions.items():
        rows.sort(key=lambda r:(r['cutoff_ns'],r['identity']['run_id'],r['identity']['classname']))
        keys={row['group_key'] for row in rows}
        positive={row['group_key'] for row in rows if row['label']==1}
        stats[name]={'rows':len(rows),'groups':len(keys),'runs':len({r['identity']['run_id'] for r in rows}),
                     'components':sum(c.get('partition')==name for c in components),
                     'positive_rows':sum(r['label']==1 for r in rows),'negative_rows':sum(r['label']==0 for r in rows),
                     'positive_groups':len(positive),'projects':sorted({r['identity']['project'] for r in rows})}
        for field,minimum in minimum_support[name].items():
            if stats[name][field]<minimum: failures.append(name+':insufficient_'+field)
    boundaries=[]
    if allocation is not None:
        for before,after in (('train','validation'),('validation','test')):
            earlier=[g for g in groups if g['partition'] in PARTITIONS[:PARTITIONS.index(after)]]
            later=[g for g in groups if g['partition']==after]
            end=max(g['end_ns'] for g in earlier)
            start=min(g['start_ns'] for g in later)
            if not end<start: raise ValueError('Labels do not strictly precede the later partition')
            boundaries.append({'before':before,'after':after,'earlier_last_available_ns':end,
                               'later_first_cutoff_ns':start,'strictly_before':True})
    else: failures.append('fewer_than_three_time_components')
    return {'groups':groups,'components':components,'allocation':allocation,'partitions':partitions,
            'exclusions':exclusions,'support':stats,'support_failures':failures,'boundaries':boundaries,
            'partitions_created':allocation is not None}


def prepare_split(database_path:Path,protocol_path:Path)->dict:
    path,protocol_path=Path(database_path).resolve(),Path(protocol_path).resolve()
    protocol_hash=file_sha256(protocol_path)
    plan=load_protocol(protocol_path)
    qualification=qualify_snapshot(path,plan['source_sha256'])
    with readonly_snapshot(path) as database:
        if file_sha256(path)!=plan['source_sha256']: raise ValueError('Snapshot changed before split preparation')
        runs,payloads,references,legacy=_audit_histories(database,qualification,plan)
    result=partition_qualified(qualification,runs,plan['weights'],plan['minimum_support'])
    group_partitions={(g['project'],g['head_sha']):g['partition'] for g in result['groups']}
    history_audit=[]
    for partition,rows in result['partitions'].items():
        for row in rows:
            identity=row['identity']
            dependencies=[]
            for source_id in references.get((identity['run_id'],identity['classname']),[]):
                source=runs[source_id]
                source_partition=group_partitions.get((source['project'],source['head_sha']))
                if source_partition is None:
                    raise ValueError('An excluded group supplied recorded history: '+source_id)
                if PARTITIONS.index(source_partition)>PARTITIONS.index(partition):
                    raise ValueError('A future partition supplied recorded history')
                dependencies.append({'run_id':source_id,'partition':source_partition,
                                     'observed_available_at':source['observed_available_at']})
            row['lineage']['history_sources']=dependencies
            history_audit.append({'run_id':identity['run_id'],'classname':identity['classname'],
                                  'partition':partition,'contributing_run_count':len(dependencies),
                                  'same_partition_history':any(d['partition']==partition for d in dependencies)})
    if file_sha256(path)!=plan['source_sha256'] or file_sha256(protocol_path)!=protocol_hash:
        raise ValueError('Source or protocol changed during split preparation')
    reasons=['retrospective_preparation_only','outcomes_already_inspected',*result['support_failures']]
    projects={name:set(values['projects']) for name,values in result['support'].items()}
    if projects['train']!=projects['test']: reasons.append('time_and_project_shift_confounded')
    return {'schema_version':1,'policy_version':POLICY,'kind':'retrospective_temporal_split',
            'generated_at':datetime.now(timezone.utc).isoformat(),
            'source':{'database':str(path),'sha256':plan['source_sha256'],
                      'qualification_counts':qualification['counts'],
                      'qualification_sha256':_digest({k:v for k,v in qualification.items() if k!='generated_at'})},
            'protocol':{'path':str(protocol_path),'sha256':protocol_hash,'payload':plan},
            'feature_names':list(FEATURE_NAMES),**result,
            'history_audit':{'mode':plan['history_mode'],'rows':history_audit,
                             'legacy_supervised_sources_without_explicit_diagnostic_flags':legacy,
                             'legacy_context_is_attestation':False},
            'readiness':{'technical_split_valid':result['partitions_created'],'training_ready':False,
                         'blind_holdout':False,'model_trained':False,'reasons':reasons},
            'limits':['Allocation weights target counts of time components, not rows; all actual supports are reported.',
                      'Model fitting/tuning must not use test labels. Progressive history permits only already received outcomes with fixed model parameters.',
                      'No scaling, imputation, training, predictive metric, APFD or CI gain is computed.',
                      'The qualification stage supplies label eligibility; immutable XML hashes are lineage, not a new independent XML attestation.',
                      'Grouped repeats and unequal populations are retained explicitly; rows are not independent faults or equal-weight builds.']}


def main()->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--protocol',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        output=args.output.resolve()
        protected={args.database.resolve(),args.protocol.resolve(),
                   *(Path(str(args.database.resolve())+suffix) for suffix in ('-wal','-shm','-journal'))}
        if (output in protected
                or output.is_relative_to((ROOT/'data/raw').resolve())
                or any(parent.name.endswith('.reports') for parent in output.parents)):
            raise ValueError('Output must be separate from source/raw/XML archives')
        result=prepare_split(args.database,args.protocol)
        output.parent.mkdir(parents=True,exist_ok=True)
        with output.open('x',encoding='utf-8',newline='\n') as stream:
            json.dump(result,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.write('\n')
    except (OSError,ValueError,sqlite3.Error) as exc:
        print(f'Temporal split preparation failed: {exc}',file=sys.stderr)
        return 1
    print(json.dumps({'output':str(output),'support':result['support'],'training_ready':False}))
    return 0


if __name__=='__main__': raise SystemExit(main())
