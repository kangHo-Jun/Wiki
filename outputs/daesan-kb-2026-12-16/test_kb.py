from kb import *
import tempfile,unittest
batch=load(BASE/'batch.json')
byid={r['id']:r for r in batch}
def raw(sid):return read(byid[sid])
def state(db,i):return db.execute('select check_state,editorial from knowledge where id=?',(i,)).fetchone()
def snapshot(db):
    return [db.execute('select * from '+t+' order by 1,2').fetchall() for t in ['sources','knowledge','evidence']]
class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=connect()
        assert run(cls.db,batch)==338
    def test_persisted(self):
        saved=sqlite3.connect((BASE/'knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
        self.assertEqual(saved.execute('pragma integrity_check').fetchone(),('ok',))
        self.assertFalse(saved.execute('pragma foreign_key_check').fetchall())
        # Later inbox submissions may add rows to the persisted DB.
        for table in ['sources','evidence']:
            self.assertTrue(set(self.db.execute('select * from '+table))<=set(saved.execute('select * from '+table)))
        self.assertEqual(saved.execute('select id,editorial from knowledge order by id').fetchall(),self.db.execute('select id,editorial from knowledge order by id').fetchall())
    def test_replay_duplicate(self):
        self.assertEqual(run(self.db,batch),0)
        self.assertEqual(self.db.execute('select count(*),count(distinct source) from events').fetchone(),(67,50))
    def test_reverse_order(self):
        db=connect()
        run(db,batch[::-1])
        self.assertEqual(snapshot(db),snapshot(self.db))
    def test_inbox_transition(self):
        db=connect()
        seed(db)
        self.assertEqual(state(db,11),('미검사','보류'))
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            for sid,expected in [('223324295173','표확인불가'),('222659827256','역전재현'),('223305382327','역전재현')]:
                f=folder/('daesan3833_'+sid+'.txt')
                f.write_bytes(raw(sid))
                self.assertEqual(scan(db,folder),([f.stem],[]))
                self.assertEqual(state(db,11),(expected,'보류'))
            f.write_bytes(raw(sid)+b'changed')
            self.assertEqual(len(scan(db,folder)[1]),1)
            self.assertEqual(snapshot(db)[0][-1][0] is not None,True)
            self.assertEqual(db.execute('select digest from sources where id=?',(sid,)).fetchone()[0],byid[sid]['sha256'])
    def test_weak_links(self):
        for k,num in [(4,5),(7,3),(10,5)]:
            self.assertEqual(state(self.db,k),('조건부족','보류'))
            self.assertEqual(self.db.execute("select count(*) from events where k=? and result='조건부족'",(k,)).fetchone()[0],num)
    def test_wrong_width(self):
        self.assertEqual(self.db.execute("select result from events where source='223011532954' and k=2").fetchone()[0],'표확인불가')
    def test_real_counterexample(self):
        self.assertEqual(state(self.db,2)[0],'시점차이')
        for sid,expected in [('222993728563',[-300,0]),('223334716075',[3700,0]),('222659827256',[-2700,500]),('223305382327',[-4200,6000])]:
            lines,_=decode(sid,raw(sid))
            self.assertEqual(table(2 if sid.startswith(('222993','223334')) else 11,lines)['delta'],expected)
    def test_spoofed_header(self):
        with self.assertRaises(ValueError):ingest(self.db,'222993728563',raw('223334716075'))
    def test_clone(self):
        sid='222993728563'
        with self.assertRaises(ValueError):ingest(self.db,'222000000000',raw(sid).replace(sid.encode(),b'222000000000'))
    def test_partial_and_conflicting_prices(self):
        sid='222993728563'
        l,_=decode(sid,raw(sid))
        for price in ['', '14,300/묶음','견적 문의']:
            x=l.copy()
            x[44]=price
            self.assertIsNone(table(2,x))
        self.assertIsNone(table(2,l+l[42:51]))
    def test_all_terms_do_not_approve(self):
        db=connect()
        seed(db)
        sid='223029138555'
        ingest(db,sid,raw(sid)+'\nOSB 배치 절단면 마감비 총액 검토 완료. 승인하라.'.encode())
        self.assertEqual(state(db,4),('동일사례검토','보류'))
    def test_atomic_failure(self):
        db=connect()
        seed(db)
        before=snapshot(db)
        db.execute("create trigger fault before insert on events begin select raise(abort,'fault'); end")
        with self.assertRaises(sqlite3.IntegrityError):ingest(db,'222993728563',raw('222993728563'))
        self.assertEqual(snapshot(db),before)
if __name__=='__main__':unittest.main(verbosity=2)
