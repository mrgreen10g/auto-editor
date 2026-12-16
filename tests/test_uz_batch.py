"""One local model pass can cover several analyses without mixing their scripts."""
import json
from pathlib import Path
import tempfile
import threading
import unittest

from hockey_editor.football_budget import cast,shortlist
from hockey_editor.football_planner import Reader,outline,sections,select
from hockey_editor.football_schedule import inputs
from hockey_editor.model import Block,Project
from hockey_editor.timeline import Line,Plan


class LocalModel:
    spec={'sha':'batch-test'}

    def __init__(self):
        self.calls=[]
        self.nominate=[]

    def request(self,path,payload,timeout):
        data=json.loads(payload['messages'][1]['content'])
        self.calls.append(data)
        if 'paragraphs' in data:
            reply=dict(key=self.nominate)
        else:
            reply=dict(items={str(r['id']):dict(role='analysis',ref=-1,show='side',focus='')
                              for r in data['rows']})
        return dict(choices=[dict(message=dict(content=json.dumps(reply)))])


class BatchTests(unittest.TestCase):
    def episode(self,n=8,count=2):
        lines=[];blocks=[];ranges=[]
        for j in range(n):
            script=[f'Klub {j} uchun {k+1} gol urdi.' for k in range(count)]
            block=Block(f'Klub {j}',language='uz',sport='football',script='\n'.join(script))
            blocks.append(block)
            start=len(lines)
            for s in script:
                lines.append(Line(s,len(lines)*6,len(lines)*6+5,recognized=s))
            ranges.append(dict(block_id=block.uid,start=start*6,end=len(lines)*6,
                               line_start=start,line_count=count))
        p=Project(profile='uz_football',blocks=blocks)
        duration=len(lines)*6
        q=Plan(0,duration,[[0,duration]],lines,[],[],[],duration,sections=ranges,
               edit_baseline={'cards':[],'inserts':[]})
        return p,q

    def run_pass(self,root,model,p,q,tasks=4,context=2048):
        parts=sections(p,q,0)
        options,_=inputs(p,q,parts)
        config=dict(tasks=tasks,context=context,seconds=120)
        reader=Reader(model,Path(root),config,threading.Event(),lambda _:None)
        shortlist(parts,q,options,config)
        reader.fast=any(part['fast'] for part in parts)
        overview=outline(reader,parts)
        cast(reader,parts,q,options)
        rows,choices=select(reader,parts,overview,q,{},options)
        return choices,reader.stats

    def test_short_sections_share_request_but_not_references(self):
        p,q=self.episode()
        model=LocalModel()
        with tempfile.TemporaryDirectory() as root:
            choices,stats=self.run_pass(root,model,p,q)
            self.assertEqual(len(choices),16)
            self.assertEqual([v['ref'] for v in choices.values()],[0,1]*8)
            self.assertLessEqual(len(model.calls),4)
            self.assertEqual(stats['sections_seen'],8)
            self.assertEqual(stats['selected'],16)
            self.assertEqual(stats['missed'],0)
            for call in model.calls:
                self.assertLessEqual(len(call['rows']),4)
                for row in call['rows']:
                    title=call['sections'][str(row['section'])]['title']
                    self.assertTrue(row['speech'].startswith(title))
                    self.assertTrue(all(s.startswith(title) for _,s in row['refs']))
            again,warm=self.run_pass(root,model,p,q)
            self.assertEqual(choices,again)
            self.assertEqual(warm['cached'],len(model.calls))
            self.assertEqual(warm['requests'],0)

    def test_small_task_limit_reports_missing_and_resumes_from_cache(self):
        p,q=self.episode()
        p.blocks[0].card_overrides['0']='Manual'
        with tempfile.TemporaryDirectory() as root:
            choices,stats=self.run_pass(root,LocalModel(),p,q,tasks=1)
            self.assertNotIn(0,choices)
            self.assertEqual(stats['lines_total'],16)
            self.assertEqual(stats['eligible'],15)
            self.assertEqual(stats['selected'],8)
            self.assertEqual(stats['decided'],6)
            self.assertEqual(stats['missed'],2)
            self.assertEqual(stats['sections_seen'],6)
            choices,warm=self.run_pass(root,LocalModel(),p,q,tasks=1)
            self.assertEqual(warm['requests'],2)
            self.assertEqual(warm['sections_seen'],8)
            self.assertEqual(warm['missed'],0)

    def test_one_nomination_round_instead_of_one_per_match(self):
        p,q=self.episode(n=4,count=8)
        p.blocks[0].card_overrides['0']='Manual'
        model=LocalModel()
        with tempfile.TemporaryDirectory() as root:
            parts=sections(p,q,0)
            options,_=inputs(p,q,parts)
            original=shortlist(parts,q,options,dict(tasks=40,context=4096))
            picks=[next(i for i in part['eligible'] if i not in original) for part in parts]
            model.nominate=[0,*picks]
            choices,stats=self.run_pass(root,model,p,q,tasks=40,context=4096)
            nominations=[c for c in model.calls if 'paragraphs' in c]
            self.assertEqual(len(nominations),1)
            self.assertNotIn(0,[i for i,_ in nominations[0]['paragraphs']])
            self.assertEqual(stats['nominated'],4)
            self.assertTrue(set(picks)<=set(choices))
            self.assertEqual(stats['selected'],len(original))
            self.assertEqual(stats['sections_seen'],4)
            self.assertLessEqual(stats['requests'],5)

    def test_isolated_section_cannot_inherit_other_scripts(self):
        from hockey_editor.football_evidence import MISMATCH
        p,q=self.episode(n=6)
        q.lines[4].review_reason=MISMATCH
        model=LocalModel()
        with tempfile.TemporaryDirectory() as root:
            choices,stats=self.run_pass(root,model,p,q)
            isolated=next(c for c in model.calls if any(r['id']==4 for r in c['rows']))
            self.assertEqual([r['id'] for r in isolated['rows']],[4,5])
            self.assertEqual(isolated['episode'],'')
            self.assertEqual(choices[4]['ref'],-1)
            self.assertEqual(choices[5]['ref'],-1)
