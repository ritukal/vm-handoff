import json, copy, unittest, subprocess, sys
from pathlib import Path

from handoff import evaluate

NOW='2025-01-01T00:03:00Z'
VER='2025-01-01T00:00:00Z'
READ='2025-01-01T00:02:00Z'
OLD='2024-12-31T21:00:00Z'

def sample():
    seat=dict(updated_at=READ, working=False, status='standby',quota_5h_pct=0,quota_week_pct=10)
    return dict(claims={'claims':[dict(id='demo-01',seat='Demo-A',status='handover',updated=VER,
          checkpoint='検品済み',next='担当を確認',lease_until=None)]},
          limits={'seats':{'Demo-A':dict(seat,status='limit'),'Demo-B':seat}},
          observation=dict(source='direct:claims.json',complete=True,read_at=READ,
             task_id='demo-01',eligible_seat='Demo-B',
             receipt=dict(type='seat_accept',verified=True,task_id='demo-01',seat='Demo-B',at=NOW,claim_updated=VER)))

class Tests(unittest.TestCase):
    def check(self,d,reason,expected='hold',now=NOW):
        before=copy.deepcopy(d)
        ret=evaluate(**d,now=now)
        self.assertEqual((ret['reason'],ret['state'],ret['executable']),(reason,expected,False))
        self.assertEqual(before,d)
        if expected=='hold':
            self.assertIsNone(ret['candidate'])
        self.assertNotIn('検品済み',str(ret))
    def test_advisory(self):
        example = Path(__file__).with_name('examples') / 'example.json'
        data = json.loads(example.read_text(encoding='utf-8'))
        self.check(data, 'review', 'proposed', now=NOW)
    def test_missing(self):
        d=sample(); d['claims']=None; self.check(d,'source')
    def test_missing_id(self):
        d=sample(); d['claims']['claims']=[]; self.check(d,'missing')
    def test_duplicate(self):
        d=sample(); d['claims']['claims']*=2; self.check(d,'duplicate')
    def test_busy(self):
        d=sample(); d['claims']['claims'].append(dict(id='demo-02',seat='Demo-B',status='in_progress'))
        self.check(d,'busy')
    def test_bad_json(self):
        p=subprocess.run([sys.executable,'-B','handoff.py'],input=b'{"claims":{}, "claims":{}}',capture_output=True)
        self.assertEqual(p.returncode,2); self.assertEqual(json.loads(p.stdout.decode('utf-8'))['state'],'hold')
    def test_unknown_owner_status(self):
        d=sample(); d['limits']['seats']['Demo-A']={'status':None,'working':None,'updated_at':None}
        self.check(d,'owner')

def case(part,patch,reason):
    def run(self):
        d=sample()
        obj={'claim':d['claims']['claims'][0],'old':d['limits']['seats']['Demo-A'],
             'seat':d['limits']['seats']['Demo-B'],'obs':d['observation'],'ack':d['observation']['receipt']}[part]
        obj.update(patch)
        self.check(d,reason,'await_ack' if reason=='ack' else 'hold')
    return run
for name,part,patch,why in [
    ('copy','obs',dict(source='copied_record'),'source'),('partial','obs',dict(complete=False),'source'),
    ('past','obs',dict(read_at=OLD),'stale'),('no_zone','obs',dict(read_at=READ[:19]),'stale'),
    ('future','obs',dict(read_at='2025-01-01T00:04Z'),'stale'),
    ('lease','claim',dict(lease_until='2025-01-01T01:00Z'),'lease'),
    ('expired','claim',dict(status='in_progress',lease_until=OLD),'expired'),
    ('malformed','claim',dict(lease_until='unknown'),'invalid'),
    ('done','claim',dict(status='done'),'closed'),('open','claim',dict(status='open'),'release'),
    ('empty','claim',dict(checkpoint=' '),'checkpoint'),('next','claim',dict(next=''),'checkpoint'),
    ('old_stale','old',dict(updated_at=OLD),'owner'),('owner_working','old',dict(working=True),'owner'),
    ('unknown','seat',dict(working=None),'observed'),('limit','seat',dict(status='limit'),'observed'),
    ('stale','seat',dict(updated_at=OLD),'observed'),('full','seat',dict(quota_5h_pct=100),'limits'),
    ('null','seat',dict(quota_week_pct=None),'limits'),('bool','seat',dict(quota_5h_pct=False),'limits'),
    ('same','obs',dict(eligible_seat='Demo-A'),'invalid'),('missing_ack','obs',dict(receipt=None),'ack'),
    ('review_reply','obs',dict(receipt={'ok':True,'structured':{'audit_valid':True}}),'ack'),
    ('replay','ack',dict(claim_updated=OLD),'ack'),('wrong','ack',dict(task_id='demo-02'),'ack'),
    ('too_early','ack',dict(at='2024-12-31T23:59:59Z'),'ack'),('unsigned','ack',dict(verified=False),'ack'),
    ('seat','ack',dict(seat='Demo-C'),'ack')]:
    setattr(Tests,'test_'+name,case(part,patch,why))
if __name__=='__main__': unittest.main()

