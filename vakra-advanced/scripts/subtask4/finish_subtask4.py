#!/usr/bin/env python3
"""Finish the existing VAKRA K=40 mini_dev comparison on the original Azure VM.
check/status are offline. grade runs the Groq judge via the previous evaluator.
No agent or final split. Original results and the V3 mirror are read-only.
"""
import argparse
import csv
import fcntl
import getpass
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

if sha(HERE / 'vakra4_allturns.py') != '96658cdd68bc7004f382292c3d1bc39ee94e0c56f6065d93e1713eac718d9f0f':
    sys.exit('Expected the original vakra4_allturns.py next to this file. No evaluation started.')
sys.path.insert(0, str(HERE))
import vakra4_allturns as v
from vakra4_allturns import check, load

HOME, OLD, PAIR = v.HOME, v.OUT, v.PAIR
NEW = HOME / 'vakra4-gnd-followup-v1'
PILOT = ('beer_factory','student_loan','world','bike_share_1','address')
AC = HOME/'vakra4-k40-ac-v1'
RUNS = {'Topic': HOME/'vakra4-k40-topic-v1/topic_v1', 'B': PAIR/'ablation-B-l39zbl0e',
        'A': AC/'A', 'C': AC/'C'}
BASE = {'Baseline': PAIR/'baseline', 'Full': PAIR/'improved'}
NEED = {'backend':'groq','judge':'openai/gpt-oss-120b','shortlist':40,
        'groundedness_k':1,'policy_judge':False,'reference_adapter':'all-turns-v3'}

def verify_references():
    audit = load(OLD/'reference_audit.json')['source_and_copy_sha256']
    check(len(audit)==25 and set(audit)=={p.stem for p in v.MIRROR.glob('*.json')}
          =={p.stem for p in v.GT.glob('*.json')}, 'Reference set changed')
    for d, pair in audit.items():
        name = d+'.json'
        check([sha(v.GT/name),sha(v.MIRROR/name)]==pair, 'Changed reference: '+d)
    return audit

def pilot(rows):
    results = []
    for d in PILOT:
        rec = []
        for directory in ('retry-v2/retry_v2','deref-v1/deref_v1'):
            row, = load(HOME/('vakra4-k40-'+directory)/(d+'.json'))
            turn, = row['output']
            ref = load(v.GT/(d+'.json'))[0]['output'][-1]
            check(row['uuid']==rows[d][0] and row['status']=='success'
                  and all(turn[k]==ref[k] for k in ('turn_id','query')), 'Check pilot '+d)
            rec.append((turn['answer'],turn['sequence']['tool_call']))
        dec = row['decision']
        a,b = rec
        results.append([d,dec.get('reference_calls'),dec['expected_fields'],dec['schema_skips'],
                        int(a[0]!=b[0]),int(a[1]!=b[1])])
    print('Pilot | estimator requests | accepted fields | schema skips | answer changed | calls changed')
    for r in results:
        print(*r,sep=' | ')
    return results

def write_table(name, header, rows):
    with tempfile.NamedTemporaryFile('w',dir=NEW,delete=False,newline='') as f:
        writer=csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    Path(f.name).replace(NEW/name)

def setup(label, src, known):
    v.PAIR = src.parent
    arm = src.name
    rows, digest = v.inspect_inputs(arm)
    manifest = dict(NEED,arm=arm,fingerprint=digest)
    folder = (OLD if known else NEW)/arm
    if known:
        check(load(folder/'manifest.json')==manifest,'Original V3 inputs or evaluator changed: '+label)
    else:
        folder.mkdir(exist_ok=True)
        v.save_once(folder/'manifest.json',manifest)
    current = folder/'current'
    if known or current.is_symlink():
        scores = v.validate(load(current/'results.json'),arm,rows)
    else:
        check(not current.exists(), 'Unexpected current folder: '+arm)
        scores = {}
    held = {} if known else v.detect_deferred(arm,rows,scores)
    print(f'{label}: {len(scores)}/25 validated | {sum(r[2] for r in rows.values())} completed'
          + (' | reconstructed drafts' if label=='B' else ''))
    for event in held.values():
        v.explain(event)
    return rows, scores, held

def summarize(runs):
    table, cases = [], []
    for name,(rows,scores,held) in runs.items():
        for d,(uid,g,ok,bad) in rows.items():
            cases.append([name,d,g,int(ok),None if bad is None else int(bad),scores.get(d),
                          'graded' if d in scores else '413' if held.get(d,{}).get('http')==413 else 'ungraded'])
        for group in (*v.GROUPS,'all'):
            ds = {d for d,t in rows.items() if group=='all' or t[1]==group}
            done = {d for d in ds if rows[d][2]}
            graded = ds & scores.keys()
            table.append([name,group,len(ds),len(graded),sum(scores[d] for d in graded) if graded else None,
                          len(done),sum(rows[d][3] is True for d in done)])
        missing = sorted(rows.keys()-scores.keys())
        print(name, 'Gnd', (f'{sum(scores.values()):g}/{len(scores)}' if scores else 'ungraded'),
              '| missing', ', '.join(missing) if len(missing)<=5 else len(missing))
    write_table('groups.csv',['arm','group','n','graded','gnd_sum','completed','forbidden_on_completed'],table)
    write_table('items.csv',['arm','domain','group','completed','forbidden','gnd','status'],cases)
    pairs=[]
    for x,y in [('Baseline','Full'),('Full','Topic'),('Baseline','Topic'),('A','B'),('A','C'),('B','Full'),('C','Full')]:
        rx,sx,_=runs[x]
        ry,sy,_=runs[y]
        shared=sx.keys() & sy.keys()
        for subset in ('paired','both_completed'):
            ds=sorted(d for d in shared if subset=='paired' or rx[d][2] and ry[d][2])
            if not ds:
                continue
            left,right=sum(sx[d] for d in ds),sum(sy[d] for d in ds)
            gain=sum(sy[d]>sx[d] for d in ds)
            loss=sum(sy[d]<sx[d] for d in ds)
            pairs.append([x,y,subset,len(ds),left,right,gain,loss])
            print(f'{x} -> {y} {subset}: {left:g}/{len(ds)} -> {right:g}/{len(ds)} (gains {gain}, losses {loss})')
    write_table('pairs.csv',['left','right','subset','n','left_sum','right_sum','gains','losses'],pairs)
    rb,sb,_=runs['B']
    rf,sf,_=runs['Full']
    changed=[]
    for d in sorted(sb.keys() & sf.keys()):
        if not rb[d][2] or not rf[d][2]:
            continue
        def pred(path):
            return load(path/(d+'.json'))[0]['output'][-1]
        b,f=pred(RUNS['B']),pred(BASE['Full'])
        if b['answer']!=f['answer']:
            changed.append([d,rb[d][1],sb[d],sf[d]])
            print(f'Changed draft {d}: B {sb[d]:g} -> Full {sf[d]:g}')
    write_table('changed_drafts.csv',['domain','group','B','Full'],changed)
    print('Private output:',NEW,'| B reconstructed. Policy judge off. Ungraded items excluded.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('check','grade','status'))
    args=parser.parse_args()
    os.umask(0o077)
    NEW.mkdir(exist_ok=True,mode=0o700)
    lock=(NEW/'.lock').open('a')
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit('Another follow-up is running.')
    v.OUT=NEW  # v.MIRROR still points to the audited V3 copy
    audit=verify_references()
    v.save_once(NEW/'reference_hashes.json',audit)
    runs={label:setup(label,src,label in BASE) for label,src in {**BASE,**RUNS}.items()}
    reference=runs['Baseline'][0]
    for name,(rows,_,_) in runs.items():
        check(all(rows[d][:2]==ref[:2] for d,ref in reference.items()),'ID/group mismatch '+name)
    check(runs['B'][0]==runs['Full'][0],'Reconstruction differs from Full statuses or policy diagnostics')
    for d in reference:
        def without_answer(src):
            p,=load(src/(d+'.json'))
            p.pop('decision',None)
            p['output'][-1].pop('answer')
            return p
        check(without_answer(RUNS['B'])==without_answer(BASE['Full']), 'Non-answer change in B: '+d)
    results=pilot(reference)
    write_table('pilot.csv',['domain','estimator_requests','accepted_fields','schema_skips','answer_changed','calls_changed'],results)
    def remaining():
        return sum(len(rows.keys()-scores.keys()-held.keys()) for n,(rows,scores,held) in runs.items() if n in RUNS)
    print('Follow-up ready:',remaining(),'items. Previous results read-only.')
    if args.mode!='grade' or not remaining():
        summarize(runs)
        print('CHECK OK. No model request.' if args.mode=='check' else 'No model request.')
        return
    check(v.PY.is_file() and sys.stdin.isatty(),'Use the Azure SSH terminal with the VAKRA environment installed.')
    for port in (8000,8001):
        subprocess.run(['docker','exec','capability_4_multiturn','curl','-sf','-m','5',
                        f'http://localhost:{port}/openapi.json'],stdout=subprocess.DEVNULL,check=True)
    counts=v.preflight()
    for d,info in counts.items():
        data,indices=v.adapt(d,info['required'])
        check(data==load(v.MIRROR/(d+'.json')) and [list(t) for t in indices]==info['aliases'],
              'Tool interface changed: '+d)
        if info['errors']:
            for n in RUNS:
                if d not in runs[n][1]:
                    runs[n][2].setdefault(d,{'status':'blocked'})
    if remaining():
        key=getpass.getpass('Groq API key: ').strip()
        check(key,'No key entered.')
        try:
            for n,src in RUNS.items():
                v.PAIR=src.parent
                rows,scores,held=runs[n]
                v.evaluate(src.name,rows,scores,key,held)
        finally:
            del key
            summarize(runs)
    else:
        summarize(runs)

if __name__=='__main__':
    try:
        main()
    except FileNotFoundError as e:
        sys.exit('Missing file or program: '+str(e.filename))
    except subprocess.CalledProcessError:
        sys.exit('Check Docker, container capability_4_multiturn and access to it.')
    except subprocess.TimeoutExpired:
        sys.exit('Tool preflight timed out.')
    except KeyboardInterrupt:
        sys.exit('Stopped. Repeat grade to resume validated items.')
