//! Same modules, types and executable collectors as the library.
#[path = "../src/replica.rs"]
mod replica;
#[path = "../src/rules.rs"]
pub mod rules;
#[path = "../src/sender_row.rs"]
pub mod sender_row;
pub use replica::{Error, PeerId};
#[path = "../src/quorum.rs"]
mod quorum;
fn main() {}

use quorum::{Call, Collector, first_q, represents, seen};
use replica::Config;
use rules::{Command, ExactEq, Value, Vote};
use vstd::prelude::*;

verus! {

// This root is specific to Rabia. Slot denotes the global instance (the
// caller must establish the lane/round mapping), not the worker's round.
enum Kind { Proposal, State, Vote }

trait RowType: ExactEq {
    spec fn kind() -> Kind;
}
impl RowType for Command { spec fn kind() -> Kind { Kind::Proposal } }
impl RowType for Value { spec fn kind() -> Kind { Kind::State } }
impl RowType for Vote { spec fn kind() -> Kind { Kind::Vote } }

struct Key {
    run: u64,
    slot: u64,
    phase: u64,
    kind: Kind,
}

// An event index is an order in a finite trace, not a wall clock.
// Receipts may precede row construction. Delivery is never inferred from
// a sender's local transition or from a queued broadcast.
enum Event<T> {
    Issue(Key, Call<T>),
    Intent(Key, Call<T>),
    Dispatch(Key, Call<T>, PeerId),
    Emit(Key, Call<T>, PeerId),
    Receive(Key, Call<T>, PeerId),
    Collect(Key, Call<T>, PeerId),
}

struct Link {
    issue: int,
    intent: int,
    dispatch: int,
    emit: int,
    receive: int,
    collect: int,
}

struct Evidence<T: ExactEq> {
    key: Key,
    owner: PeerId,
    events: Seq<Event<T::Model>>,
    links: Seq<Link>,
    // The surrounding protocol must establish legality at these particular
    // issue indices. Membership or receipt alone does not establish it.
    legal: Set<int>,
}

spec fn eligible<T: ExactEq>(e: Evidence<T>, i: int, a: Call<T>) -> bool {
    // Across processes compare logical contents, not allocator identity.
    let msg = (a.0, a.1.model());
    let t = e.events;
    let k = e.key;
    let p = e.links[i];
    &&& 0 <= p.issue < p.collect < t.len()
    &&& t[p.collect] == Event::Collect(k, msg, e.owner)
    &&& t[p.issue] == Event::Issue(k, msg)
    &&& e.legal.contains(p.issue)
    &&& if i == 0 {
        a.0 == e.owner
    } else {
        &&& a.0 != e.owner
        &&& p.issue < p.intent < p.dispatch < p.emit < p.receive < p.collect
        &&& t[p.intent] == Event::Intent(k, msg)
        &&& t[p.dispatch] == Event::Dispatch(k, msg, e.owner)
        &&& t[p.emit] == Event::Emit(k, msg, e.owner)
        &&& t[p.receive] == Event::Receive(k, msg, e.owner)
    }
}

// Caller premises only. No reference to successes, occupancy, readiness,
// selected senders, or a rule result.
spec fn linked<T: RowType>(h: Seq<Call<T>>, n: nat, e: Evidence<T>) -> bool {
    &&& e.key.kind == T::kind()
    &&& e.key.kind == Kind::Proposal ==> e.key.phase == 0
    &&& 0 < h.len() == e.links.len()
    &&& forall|i: int| 0 <= i < h.len() ==>
        (#[trigger] h[i]).0.0 < n && eligible(e, i, h[i])
    &&& forall|i: int, j: int| 0 <= i < j < h.len() ==>
        (#[trigger] e.links[i]).collect < (#[trigger] e.links[j]).collect
}

proof fn absent_before_full<T>(h: Seq<Call<T>>, n: nat, q: nat, id: int)
    requires 0 <= id < n, first_q(h,n,q).len() < q, !seen(first_q(h,n,q), id)
    ensures forall|j: int| 0 <= j < h.len() ==> (#[trigger] h[j]).0.0 != id
    decreases h.len()
{
    if h.len() > 0 {
        let prev = h.drop_last();
        let w = first_q(prev,n,q);
        let u = first_q(h,n,q);
        if seen(w,id) {
            let i = choose|i: int| 0 <= i < w.len() && (#[trigger] w[i]).0.0 == id;
            assert(u[i].0.0 == id);
        }
        if h.last().0.0 == id { assert(u[w.len() as int].0.0 == id); }
        absent_before_full(prev,n,q,id);
        assert forall|j: int| 0 <= j < h.len() implies (#[trigger] h[j]).0.0 != id by {
            if j < prev.len() { assert(prev[j] == h[j]); }
        }
    }
}

spec fn earliest<T>(h: Seq<Call<T>>, a: Call<T>, i: int) -> bool {
    0 <= i < h.len() && h[i] == a
        && forall|j: int| 0 <= j < i ==> (#[trigger] h[j]).0 != a.0
}

proof fn origin<T>(h: Seq<Call<T>>, n: nat, q: nat, k: int) -> (i: int)
    requires 0 <= k < first_q(h,n,q).len()
    ensures earliest(h, first_q(h,n,q)[k], i),
        first_q(h.take(i),n,q).len() == k
    decreases h.len()
{
    let prev = h.drop_last();
    let w = first_q(prev,n,q);
    if k < w.len() {
        let i = origin(prev,n,q,k);
        assert(h.take(i) =~= prev.take(i));
        assert forall|j: int| 0 <= j < i implies (#[trigger] h[j]).0 != w[k].0 by {
            assert(h[j] == prev[j]);
        }
        i
    } else {
        absent_before_full(prev,n,q,h.last().0.0 as int);
        assert forall|j: int| 0 <= j < prev.len() implies
            (#[trigger] h[j]).0 != h.last().0 by { assert(prev[j] == h[j]); }
        assert(h.take(prev.len() as int) =~= prev);
        prev.len() as int
    }
}

spec fn supported<T: RowType>(c: &Collector<T>, e: Evidence<T>, k: int) -> bool {
    exists|i: int|
        #[trigger] earliest(c.history(), c.selected()[k], i)
        && eligible(e, i, c.selected()[k])
        && first_q(c.history().take(i), c.view().len(), c.threshold()).len() == k
}

// Conditional refinement of the actual rule input. A rule wrapper proves
// frozen() and its own rule predicate, using the very same borrow and q.
proof fn eligible_quorum<T: RowType>(c: &Collector<T>, e: Evidence<T>)
    requires
        c.valid(), sender_row::occupied(c.view()) == c.threshold(),
        linked(c.history(), c.view().len(), e),
        c.view().len() <= u16::MAX, c.view().len() % 2 == 1,
        c.threshold() == (c.view().len() + 1) / 2
    ensures
        c.frozen(), represents(c.view(), c.selected()),
        c.selected().len() == rules::received_count(c.view()) == c.threshold(),
        forall|k: int| 0 <= k < c.selected().len() ==> #[trigger] supported(c, e, k)
{
    c.freeze();
    assert forall|k: int| 0 <= k < c.selected().len() implies #[trigger] supported(c, e, k) by {
        let i = origin(c.history(), c.view().len(), c.threshold(), k);
        assert(eligible(e, i, c.history()[i]));
    }
}

} // verus!

mod quorum_witnesses;
