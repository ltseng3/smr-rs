//! No premises. Execute the production methods under Verus and construct
//! finite evidence explicitly. No production invocation or new trust.
use super::*;
use Event::*;
use rules::{Resolution, ValueModel};

verus! {

spec fn local(issue: int) -> Link {
    Link { issue, intent: -1, dispatch: -1, emit: -1, receive: -1, collect: issue + 1 }
}

fn singleton() {
    let cfg = Config::new(1).unwrap();
    let vote = Vote::Known(Value::Command(Command::sample(7)));
    let c = cfg.collector(PeerId(0), vote).unwrap();
    let full = c.ready();
    assert(full);
    let r = c.votes();
    assert(r != Resolution::InvalidQuorum);
    proof {
        let k = Key { run: 7, slot: 2, phase: 1, kind: Kind::Vote };
        let a = (PeerId(0), vote.model());
        let e = Evidence::<Vote> {
            owner: PeerId(0), key: k, events: seq![Issue(k,a), Collect(k,a,PeerId(0))],
            links: seq![local(0)], legal: set![0int],
        };
        assert(eligible(e, 0, c.history()[0]));
        assert(linked(c.history(), 1, e));
        eligible_quorum(&c, e);
        // Same storage, no legal issue. Even a full row is insufficient.
        let missing = Evidence::<Vote> { legal: Set::empty(), ..e };
        assert(!eligible(missing, 0, c.history()[0]));
        assert(!linked(c.history(), 1, missing));
    }
}

fn three() {
    let cfg = Config::new(3).unwrap();
    let a = Command::sample(7);
    let b = a.share();
    let mut c = cfg.collector(PeerId(0), a).unwrap();
    let before = c.ready();
    assert(!before);
    let inserted = c.insert(PeerId(2), b);
    assert(inserted == Ok(true));
    let full = c.ready();
    assert(full);
    let _r = c.proposals();
    assert(c.selected() == seq![(PeerId(0), a), (PeerId(2), b)]);
    proof {
        let k = Key { run: 5, slot: 8, phase: 0, kind: Kind::Proposal };
        let me = PeerId(0);
        let x = (me, a.model());
        let y = (PeerId(2), b.model());
        let e = Evidence::<Command> {
            owner: me, key: k,
            events: seq![Issue(k,x), Collect(k,x,me), Issue(k,y), Intent(k,y),
                Dispatch(k,y,me), Emit(k,y,me), Receive(k,y,me), Collect(k,y,me)],
            links: seq![local(0),
                Link { issue: 2, intent: 3, dispatch: 4, emit: 5, receive: 6, collect: 7 }],
            legal: set![0int, 2int],
        };
        assert(eligible(e, 0, c.history()[0]));
        assert(eligible(e, 1, c.history()[1]));
        assert(linked(c.history(), 3, e));
        eligible_quorum(&c, e);
    }
    // Probe the collector below Replica. At Replica the late proposal is stale.
    let ghost frozen = c.view();
    let late = c.insert(PeerId(1), Command::sample(99));
    assert(late == Err(Error::InvalidQuorum));
    assert(c.view() == frozen);
}

fn conflict() {
    let cfg = Config::new(5).unwrap();
    let mut c = cfg.collector(PeerId(0), Value::Empty).unwrap();
    let inserted = c.insert(PeerId(1), Value::Empty);
    assert(inserted == Ok(true));
    let ghost prior = c.view();
    let bad = c.insert(PeerId(1), Value::Command(Command::sample(9)));
    assert(bad == Err(Error::ConflictingDuplicate { sender: PeerId(1) }));
    assert(c.view() == prior);
    let full = c.ready();
    assert(!full);
}

// State from 2 arrives first, while proposals are open. Peer 1 is processed
// first when states open. Its retransmission gets a separate receipt.
spec fn deferred() -> Evidence<Value> {
    let k = Key { run: 5, slot: 13, phase: 0, kind: Kind::State };
    let me = PeerId(0);
    let a = (me, ValueModel::Empty);
    let b = (PeerId(1), ValueModel::Empty);
    let d = (PeerId(2), ValueModel::Empty);
    Evidence::<Value> {
        owner: me, key: k,
        events: seq![
            Issue(k,d), Intent(k,d), Dispatch(k,d,me), Emit(k,d,me), Receive(k,d,me),
            Issue(k,a), Collect(k,a,me),
            Issue(k,b), Intent(k,b), Dispatch(k,b,me), Emit(k,b,me), Receive(k,b,me),
            Collect(k,b,me), Dispatch(k,b,me), Emit(k,b,me), Receive(k,b,me),
            Collect(k,b,me), Collect(k,d,me)
        ],
        links: seq![
            local(5),
            Link { issue: 7, intent: 8, dispatch: 9, emit: 10, receive: 11, collect: 12 },
            Link { issue: 7, intent: 8, dispatch: 13, emit: 14, receive: 15, collect: 16 },
            Link { issue: 0, intent: 1, dispatch: 2, emit: 3, receive: 4, collect: 17 }
        ],
        legal: set![0int, 5int, 7int],
    }
}

spec fn with_receipt(e: Evidence<Value>, k: Key) -> Evidence<Value> {
    Evidence::<Value> {
        events: e.events.update(4, Receive(k, (PeerId(2), ValueModel::Empty), e.owner)), ..e
    }
}

fn five() {
    let cfg = Config::new(5).unwrap();
    let mut c = cfg.collector(PeerId(0), Value::Empty).unwrap();
    let first = c.insert(PeerId(1), Value::Empty);
    assert(first == Ok(true));
    let duplicate = c.insert(PeerId(1), Value::Empty);
    let open = !c.ready();
    assert(duplicate == Ok(false) && open);
    let replay = c.insert(PeerId(2), Value::Empty);
    let full = c.ready();
    assert(replay == Ok(true) && full);
    let _r = c.states();
    proof {
        let h = c.history();
        let e = deferred();
        assert(e.links[3].receive < e.links[1].receive);
        assert(e.links[1].collect < e.links[3].collect);
        assert(eligible(e,0,h[0]));
        assert(eligible(e,1,h[1]));
        assert(eligible(e,2,h[2]));
        assert(eligible(e,3,h[3]));
        assert(linked(h,5,e));
        eligible_quorum(&c, e);
        assert(c.selected() == seq![h[0],h[1],h[3]]);
        assert(supported(&c,e,2));
        // Same call sequence, but the receipt from 2 belongs to a different
        // instance or stage, or only dispatch (no emission) occurred.
        let k = e.key;
        let d = (PeerId(2), ValueModel::Empty);
        let wrong_slot = Key { slot: 14, ..k };
        let wrong_run = Key { run: 6, ..k };
        let wrong_phase = Key { phase: 1, ..k };
        let wrong_kind = Key { kind: Kind::Vote, ..k };
        assert(!eligible(with_receipt(e, wrong_slot), 3, h[3]));
        assert(!eligible(with_receipt(e, wrong_run), 3, h[3]));
        assert(!eligible(with_receipt(e, wrong_phase), 3, h[3]));
        assert(!eligible(with_receipt(e, wrong_kind), 3, h[3]));
        let skipped = Evidence::<Value> {
            events: e.events.update(3, Dispatch(k, d, e.owner)), ..e
        };
        assert(!eligible(skipped, 3, h[3]));
    }
}
} // verus!
