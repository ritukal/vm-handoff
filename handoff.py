"""Read-only advisory handoff. No dispatch, external calls, file writes or mutations."""
import json
import sys
from datetime import datetime, timedelta, timezone

REASONS = {
    'invalid': '入力形式を確認',
    'source': '正本の取得を確認できません',
    'stale': '正本の取得時刻を再確認',
    'missing': '正本に案件がありません',
    'duplicate': '担当の重複を確認',
    'closed': '完了済み',
    'lease': '担当中。自動で交代しません',
    'expired': '期限切れ。担当に確認',
    'release': '正式な引き継ぎ記録待ち',
    'checkpoint': '進捗と次の一手の記録待ち',
    'owner': '元担当の停止を確認できません',
    'observed': '候補席の稼働状況を再確認',
    'limits': '候補席の利用上限を確認',
    'busy': '候補席は別件を担当中',
    'ack': '引き継ぎ先の受領待ち',
    'review': '受領済み。正本を再確認',
}
UTC = timezone.utc

def stamp(value):
    if not isinstance(value, str):
        raise ValueError
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.utcoffset() is None:
        raise ValueError
    return d.astimezone(UTC)

def fresh(value, now, minutes):
    try:
        return timedelta(0) <= now - stamp(value) <= timedelta(minutes=minutes)
    except (TypeError, ValueError, OverflowError):
        return False

def name(v):
    return isinstance(v, str) and 0 < len(v) <= 128 and v.isprintable() and not any(c.isspace() for c in v)

def evaluate(claims, limits, observation, now=None):
    """Use only a verified, full direct snapshot and authenticated sidecar. No IO."""
    out = dict(schema='vm-handoff.v1', task_id=None, owner=None, candidate=None,
               state='hold', executable=False)
    def stop(reason, state='hold'):
        return dict(out, state=state, reason=reason, label=REASONS[reason])
    try:
        now = datetime.now(UTC) if now is None else stamp(now) if isinstance(now, str) else now
        if not isinstance(now, datetime) or now.utcoffset() is None:
            return stop('invalid')
        obs = observation
        if not isinstance(obs, dict) or obs.get('source') != 'direct:claims.json' or obs.get('complete') is not True:
            return stop('source')
        if not fresh(obs.get('read_at'), now, 5):
            return stop('stale')
        task = obs['task_id']
        if not name(task):
            return stop('invalid')
        out['task_id'] = task
        if not isinstance(claims, dict) or not isinstance(claims.get('claims'), list):
            return stop('source')
        records = {}
        for rec in claims['claims']:
            if not isinstance(rec,dict) or not name(rec.get('id')) or rec.get('status') not in ('open','in_progress','handover','done'):
                return stop('invalid')
            if rec['id'] in records:
                return stop('duplicate')
            if rec['status']=='in_progress' and not name(rec.get('seat')):
                return stop('invalid')
            records[rec['id']] = rec
        if task not in records:
            return stop('missing')
        rec = records[task]
        status = rec['status']
        if status=='done':
            return stop('closed')
        if status=='open':
            return stop('release')
        old = rec['seat']
        if not name(old):
            return stop('invalid')
        out['owner'] = old
        until = rec.get('lease_until')
        if until not in (None,'') and stamp(until) > now:
            return stop('lease')
        if status!='handover':
            return stop('expired' if until else 'release')
        version = stamp(rec['updated'])
        if version > stamp(obs['read_at']):
            return stop('stale')
        if not all(isinstance(rec.get(k),str) and rec[k].strip() for k in ('checkpoint','next')):
            return stop('checkpoint')
        seats = limits['seats']
        old_status = seats.get(old)
        if not isinstance(old_status, dict) or not fresh(old_status.get('updated_at'),now,60) or old_status.get('working') is not False or old_status.get('status') not in ('limit','standby') or stamp(old_status['updated_at']) < version:
            return stop('owner')
        target = obs['eligible_seat']
        if not name(target) or target.casefold()==old.casefold() or target not in seats:
            return stop('invalid')
        seat = seats[target]
        if not fresh(seat.get('updated_at'),now,60) or seat.get('status') not in ('ok','standby') or seat.get('working') is not False:
            return stop('observed')
        for k in ('quota_5h_pct','quota_week_pct'):
            q = seat.get(k)
            if type(q) not in (int,float) or not 0 <= q < 100:
                return stop('limits')
        if any(r['status']=='in_progress' and r['seat'].casefold()==target.casefold() for r in records.values()):
            return stop('busy')
        out['candidate'] = target
        ack = obs.get('receipt')
        if (not isinstance(ack,dict) or ack.get('type')!='seat_accept' or
                ack.get('verified') is not True or ack.get('task_id')!=task or
                ack.get('seat')!=target or ack.get('claim_updated')!=rec['updated'] or
                not fresh(ack.get('at'),now,5) or stamp(ack['at']) < version):
            return stop('ack','await_ack')
        return stop('review','proposed')
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return stop('invalid')

def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError('duplicate JSON field')
    return d

def main():
    try:
        raw = sys.stdin.buffer.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError
        data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
        result = evaluate(data['claims'],data['limits'],data['observation'])
    except (ValueError, TypeError, KeyError, RecursionError):
        result = evaluate(None,None,None)
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['state']=='proposed' else 2

if __name__=='__main__':
    sys.exit(main())

