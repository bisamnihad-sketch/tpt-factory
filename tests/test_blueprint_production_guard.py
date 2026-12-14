import ast, json, os, unittest
from pathlib import Path
from oakwonder import blueprints as bp, mqa

def a(t,title,skill,kind='literacy',std='PK.RF.2a',**kw):
    return dict(type=t,title=title,skill=skill,kind=kind,standard=std,why_this_level='Adult reads directions.',art='hat',**kw)

def failed_order():
    # Minimal projection of #8f350c7b, independent of private production data.
    examples=[a('find_and_color',title,'Find the target, then circle how many','readiness','PK.CC.3',instruction='Color the targets. Circle how many.') for title in ('Find Every Boot','Find Every Snowflake')]
    return dict(state='ready',term='january literacy preschool',grade='PreK',pages=2,blueprints=[dict(key='A',name='Winter Literacy',activities=examples)])

class BlueprintGuard(unittest.TestCase):
    def setUp(self):
        self.acts=[a('rhyme','Hear the Rhyme','Oral rhyme recognition'),a('trace_words','Trace Winter Words','Trace modeled words','writing','PK.W.1'),a('match_same','Match Winter Pictures','Match winter pictures','readiness'),a('category_sort','Sort Winter Pictures','Sort pictures','readiness')]
        self.plan={'name':'Winter Preschool Literacy','activities':self.acts}
        self.term='winter preschool literacy'
    def problems(self): return bp.production_problems(bp._content(self.plan,self.term,'PreK',len(self.acts)))
    def test_clean_production_contract(self): self.assertEqual(self.problems(),[])
    def test_original_failure(self):
        d=failed_order(); old=d['blueprints'][0]
        errs=bp.validate(old,d['term'],d['grade'],d['pages']); self.assertTrue(any('Find Every Boot' in x and 'Find Every Snowflake' in x and 'math activity' in x for x in errs),errs)
    def test_misclassified_task_and_oral_exception(self):
        self.acts[-1].update(instruction='Circle how many boots.'); self.assertTrue(any('math activity' in x for x in self.problems()))
        self.assertFalse(mqa._is_math(a('syllable_clap','Clap Words','Clap syllables',instruction='Circle how many syllables you hear.')))
    def test_explicit_overclaim(self):
        self.plan['name']='Winter Writing & Literacy'; self.assertTrue(any('writing pages' in x for x in self.problems()))
    def test_admin_derived_title_and_preset(self):
        try: from oakwonder import listing_copy
        except ImportError: self.skipTest('tenant classic renderer')
        self.assertEqual(listing_copy.subject_word(self.acts),'Literacy')
        self.acts[-1].update(type='label_picture',title='Label the Sled'); self.assertTrue(any('renders tracing, not labeling' in x for x in self.problems()))
    def test_approval_revalidates_without_writing(self):
        d=failed_order(); tree=ast.parse(Path(os.environ.get('SERVER', str(Path(__file__).resolve().parents[1]/'control-center/server.py'))).read_text()); fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='bp_choose')
        state={'rj':lambda *_: d,'bp_path':lambda *_: None,'BPL':bp}; exec(compile(ast.Module(body=[fn],type_ignores=[]),'<approval>','exec'),state)
        code,data=state['bp_choose']({},dict(id='fixture',term=d['term'],grades=[d['grade']],pages=d['pages']),'A'); self.assertEqual(code,409); self.assertIn('Find Every Boot',data['error'])
if __name__=='__main__': unittest.main()
