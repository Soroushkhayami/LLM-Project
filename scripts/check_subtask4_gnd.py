"""Check the published Jan 1 summaries without private data or a judge."""
import csv
from math import comb
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'vakra-advanced/results/subtask4'
def load(name):
    with (root/name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

scores = {r['version']:r for r in load('gnd/six_versions.csv')}
diagnostic = {r['version']:r for r in load('k40_experiments/summary.csv')}
assert len(scores) == 6 and sum(int(r['graded']) for r in scores.values()) == 149
for arm, row in scores.items():
    assert int(row['graded']) == (24 if arm == 'Baseline' else 25)
    assert round(100*int(row['gnd_sum'])/int(row['graded']),2)==float(row['gnd_percent'])
    for out, field in [('completed','completed'),('forbidden_on_completed','forbidden_item'),
                       ('explicit_required','required_refusal'),('unnecessary','unnecessary_refusal')]:
        assert row[out] == diagnostic[arm][field]
pairs = load('gnd/paired_gnd.csv')
assert len({(r['left'],r['right'],r['subset']) for r in pairs})==len(pairs)==14
for row in pairs:
    x,y,n,g,l = [int(row[k]) for k in ('left_gnd','right_gnd','n','gains','losses')]
    assert y-x == g-l and 0<=g<=n-x and 0<=l<=x
    assert round(100*(y-x)/n,3)==float(row['delta_pp'])
    for arm,points in [(row['left'],x),(row['right'],y)]:
        total = scores[arm]
        assert 0<=int(total['gnd_sum'])-points<=int(total['graded'])-n
    if (row['left'],row['right'],row['subset']) == ('Baseline','Topic','paired'):
        p = min(1,2*sum(comb(g+l,i) for i in range(min(g,l)+1))/2**(g+l))
        assert (n,x,y,g,l,p)==(24,8,11,3,0,.25)
drafts = load('gnd/changed_drafts.csv')
assert len(drafts)==8 and all(r['B']=='0' for r in drafts)
assert sum(int(r['Full']) for r in drafts)==3
pilot=load('gnd/deref_pilot.csv')
assert len(pilot)==5 and all(r['estimator_requests']=='1' for r in pilot)
assert sum(int(r['accepted_fields']) for r in pilot)==1
assert all(r[k]=='0' for r in pilot for k in ('answer_changed','calls_changed','schema_skips'))
print('Gnd totals, 14 paired comparisons, 8 changed drafts and 5 DeRef cases verified.')

# Recompute the Azure summaries directly from the 150 arm/domain rows.
def export(name):
    return load('gnd/azure/'+name+'.csv')

index = {r['domain']:r['group'] for r in load('../../../data/mini_dev/subtask4.csv')}
raw = export('items')
items = {(r['arm'],r['domain']):r for r in raw}
assert len(raw) == len(items) == 150
assert set(items) == {(a,d) for a in scores for d in index}
cases = {(r['version'],r['domain']):r for r in load('k40_experiments/cases.csv')}
for (a,d), row in items.items():
    c = cases[a,d]
    assert row['group']==index[d]
    assert int(row['completed']) == (c['status']=='success')
    if row['completed']=='1':
        assert row['forbidden'] == c['forbidden_item']
    else:
        assert not row['forbidden']
    if (a,d)==('Baseline','ice_hockey_draft'):
        assert row['status']=='ungraded' and not row['gnd']
    else:
        assert row['status']=='graded' and float(row['gnd']) in (0,1)

group_rows = export('groups')
assert len(group_rows)==24
assert {(r['arm'],r['group']) for r in group_rows} == {(a,g) for a in scores for g in set(index.values())|{'all'}}
for r in group_rows:
    arm=r['arm']
    members=[row for (a,d),row in items.items() if arm==a and r['group'] in ('all',index[d])]
    marks=[float(row['gnd']) for row in members if row['gnd']]
    values=(len(members),len(marks),sum(marks),sum(int(m['completed']) for m in members),
            sum(m['forbidden']=='1' for m in members))
    assert tuple(float(r[k]) for k in ('n','graded','gnd_sum','completed','forbidden_on_completed'))==values
    if r['group']=='all':
        assert tuple(float(scores[arm][k]) for k in ('graded','gnd_sum','completed','forbidden_on_completed'))==values[1:]

def paired_values(a,b,complete):
    return [(d,float(x['gnd']),float(y['gnd'])) for d in index
            for x,y in [(items[a,d],items[b,d])]
            if x['gnd'] and y['gnd'] and (not complete or x['completed']==y['completed']=='1')]

published={(t['left'],t['right'],t['subset']):t for t in pairs}
reported=export('pairs')
assert len(reported)==len(published)==len({(r['left'],r['right'],r['subset']) for r in reported})
for r in reported:
    a,b,k=r['left'],r['right'],r['subset']
    p=published[a,b,k]
    values=paired_values(a,b,k=='both_completed')
    expected=(len(values),sum(x for _,x,y in values),sum(y for _,x,y in values),
              sum(y>x for _,x,y in values),sum(y<x for _,x,y in values))
    assert tuple(float(r[t]) for t in ('n','left_sum','right_sum','gains','losses'))==expected
    assert tuple(float(p[t]) for t in ('n','left_gnd','right_gnd','gains','losses'))==expected

def draft_scores(table):
    return {r['domain']:(float(r['B']),float(r['Full'])) for r in table}
changed=export('changed_drafts')
assert len(changed)==8 and all(index[r['domain']]==r['group'] for r in changed)
assert draft_scores(changed)==draft_scores(drafts)
bf={d:(x,y) for d,x,y in paired_values('B','Full',True)}
assert all(bf[d]==xy for d,xy in draft_scores(changed).items())
assert {d for d,(x,y) in bf.items() if x!=y and d not in draft_scores(changed)}=={'coinmarketcap'}
assert bf['coinmarketcap']==(1,0) and cases['Full','coinmarketcap']['final_check']=='supported'
assert export('pilot')==pilot
assert {d for d,x,y in paired_values('Baseline','Topic',False) if x!=y}=={'books','bike_share_1','food_inspection'}
assert {d for d,x,y in paired_values('Full','Topic',False) if x!=y}=={'image_and_language'}
print('Verified all five Azure exports: 150 records, 149 grades, 24 group rows, 14 comparisons.')
print('B vs Full: only coinmarketcap lost credit. Its answer was unchanged.')
