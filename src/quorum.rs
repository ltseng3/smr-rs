//! Sender-indexed collectors. The erased call log records arguments, never
//! outcomes. The independent specification selects in call order.
use crate::rules::{self, Command, ExactEq, Resolution, StateResolution, Uniform, Value, Vote};
use crate::sender_row::{self, SenderRow};
use crate::{Error, PeerId};
use vstd::prelude::*;

verus! {

pub proof fn same_count<T>(s: Seq<Option<T>>)
    ensures sender_row::occupied(s) == rules::received_count(s)
    decreases s.len()
{
    if s.len() > 0 { same_count(s.drop_last()); }
}

pub type Call<T> = (PeerId, T);

pub open spec fn seen<T>(w: Seq<Call<T>>, id: int) -> bool {
    exists|k: int| 0 <= k < w.len() && (#[trigger] w[k]).0.0 == id
}

/// Index zero is the constructor argument. Arrival without insertion
/// (including initial deferral) is not a call. No result tags are inputs.
pub open spec fn first_q<T>(h: Seq<Call<T>>, n: nat, q: nat) -> Seq<Call<T>>
    decreases h.len()
{
    if h.len() == 0 { Seq::empty() } else {
        let w = first_q(h.drop_last(), n, q);
        let a = h.last();
        if w.len() < q && a.0.0 < n && !seen(w, a.0.0 as int) {
            w.push(a)
        } else { w }
    }
}

pub open spec fn represents<T>(s: Seq<Option<T>>, w: Seq<Call<T>>) -> bool {
    &&& sender_row::occupied(s) == w.len()
    &&& forall|k: int| 0 <= k < w.len() ==> {
        let a = #[trigger] w[k];
        a.0.0 < s.len() && s[a.0.0 as int] == Some(a.1)
    }
    &&& forall|i: int| 0 <= i < s.len() ==>
        (#[trigger] s[i]).is_some() == seen(w, i)
    &&& forall|j: int, k: int| 0 <= j < k < w.len() ==>
        (#[trigger] w[j]).0 != (#[trigger] w[k]).0
}

/// Match the row's precedence: even on a full row, classify an occupied
/// sender before rejecting a fresh one. Equality compares logical contents.
pub open spec fn classify<T: ExactEq>(
    s: Seq<Option<T>>, q: nat, sender: PeerId, value: T,
) -> Result<bool, Error> {
    let i = sender.0 as int;
    if i >= s.len() { Err(Error::InvalidQuorum) }
    else if let Some(prior) = s[i] {
        if prior.model() == value.model() { Ok(false) }
        else { Err(Error::ConflictingDuplicate { sender }) }
    } else if sender_row::occupied(s) == q { Err(Error::InvalidQuorum) }
    else { Ok(true) }
}

pub(crate) struct Collector<T> {
    row: SenderRow<T>,
    // Zero-sized after erasure. Preserve the original Debug output below.
    _calls: Ghost<Seq<Call<T>>>,
}

impl<T: ExactEq> Collector<T> {
    pub closed spec fn history(&self) -> Seq<Call<T>> { self._calls@ }
    pub closed spec fn view(&self) -> Seq<Option<T>> { self.row.row() }
    pub closed spec fn threshold(&self) -> nat { self.row.threshold() }
    pub open spec fn selected(&self) -> Seq<Call<T>> {
        first_q(self.history(), self.view().len(), self.threshold())
    }
    pub closed spec fn valid(&self) -> bool {
        self.row.well_formed() && represents(self.view(), self.selected())
    }

    pub(crate) fn new(n: usize, q: usize, own: PeerId, value: T) -> (r: Result<Self, Error>)
        ensures match r {
            Ok(c) => c.valid() && c.view().len() == n && c.threshold() == q
                && c.history() == seq![(own, value)] && c.selected() == c.history()
                && crate::quorum::represents(c.view(), c.selected()) && own.0 < n && 0 < q <= n,
            Err(e) => e == Error::InvalidQuorum && (own.0 >= n || q == 0 || q > n),
        }
    {
        match SenderRow::new(n, q, own.0 as usize, value) {
            Some(row) => {
                let ghost calls = seq![(own, value)];
                proof {
                    row.facts();
                    assert(calls.drop_last() =~= Seq::empty());
                    assert(first_q(calls, n as nat, q as nat) == calls) by {
                        reveal_with_fuel(first_q, 2);
                    }
                    assert forall|i: int| 0 <= i < n implies
                        (#[trigger] row.row()[i]).is_some() == seen(calls, i) by {
                        if i == own.0 { assert(calls[0].0.0 == i); }
                    }
                    assert(represents(row.row(), calls));
                }
                Ok(Self { row, _calls: Ghost(calls) })
            },
            None => Err(Error::InvalidQuorum),
        }
    }

    pub(crate) fn insert(&mut self, sender: PeerId, value: T) -> (r: Result<bool, Error>)
        requires old(self).valid()
        ensures
            final(self).valid(),
            represents(final(self).view(), final(self).selected()),
            final(self).threshold() == old(self).threshold(),
            final(self).view().len() == old(self).view().len(),
            final(self).history() == old(self).history().push((sender, value)),
            r == classify(old(self).view(), old(self).threshold(), sender, value),
            final(self).view() == if r == Ok(true) {
                old(self).view().update(sender.0 as int, Some(value))
            } else { old(self).view() },
            final(self).selected() == if r == Ok(true) {
                old(self).selected().push((sender, value))
            } else { old(self).selected() },
    {
        let ghost s = self.view();
        let ghost w = self.selected();
        proof {
            self.row.facts();
            self._calls@ = self._calls@.push((sender, value));
            assert(self._calls@.drop_last() =~= old(self)._calls@);
        }
        let i = sender.0 as usize;
        let outcome = match self.row.record(i, value) {
            sender_row::Record::Inserted => Ok(true),
            sender_row::Record::Occupied(incoming) => {
                match &self.row.entries()[i] {
                    Some(prior) => if prior.exact_eq(&incoming) {
                        Ok(false)
                    } else {
                        Err(Error::ConflictingDuplicate { sender })
                    },
                    None => Err(Error::InvalidQuorum),
                }
            },
            sender_row::Record::Full | sender_row::Record::OutOfBounds => Err(Error::InvalidQuorum),
        };
        proof {
            self.row.facts();
            if outcome == Ok(true) {
                assert(!seen(w, i as int));
                assert(self.selected() == w.push((sender, value)));
                extend(s, w, (sender, value), self.view());
            } else {
                assert(self.selected() == w);
            }
        }
        outcome
    }

    pub proof fn freeze(&self)
        requires self.valid(), sender_row::occupied(self.view()) == self.threshold()
        ensures self.frozen()
    {
        self.row.facts();
        same_count(self.view());
    }

    pub(crate) fn ready(&self) -> (r: bool)
        requires self.valid()
        ensures r == (sender_row::occupied(self.view()) == self.threshold()),
                r == (self.selected().len() == self.threshold()),
                r == (rules::received_count(self.view()) == self.threshold())
    {
        proof { same_count(self.view()); }
        self.row.ready()
    }

    pub open spec fn frozen(&self) -> bool {
        &&& represents(self.view(), self.selected())
        &&& self.selected().len() == self.threshold() > 0
        &&& rules::received_count(self.view()) == self.threshold()
    }

    fn input(&self) -> (r: (&[Option<T>], usize))
        requires self.valid(), sender_row::occupied(self.view()) == self.threshold()
        ensures r.0@ == self.view(), r.1 == self.threshold(), self.frozen()
    {
        proof { self.freeze(); }
        (self.row.entries(), self.row.quorum())
    }
}

proof fn extend<T>(s: Seq<Option<T>>, w: Seq<Call<T>>, a: Call<T>, t: Seq<Option<T>>)
    requires represents(s, w), a.0.0 < s.len(), !seen(w, a.0.0 as int),
        t == s.update(a.0.0 as int, Some(a.1)), sender_row::occupied(t) == w.len() + 1
    ensures represents(t, w.push(a))
{
    let u = w.push(a);
    assert forall|k: int| 0 <= k < u.len() implies {
        let b = #[trigger] u[k];
        b.0.0 < t.len() && t[b.0.0 as int] == Some(b.1)
    } by {
        if k < w.len() { assert(w[k].0 != a.0); }
    }
    assert forall|i: int| 0 <= i < t.len() implies
        (#[trigger] t[i]).is_some() == seen(u, i) by {
        if i == a.0.0 { assert(u[w.len() as int].0.0 == i); }
        else if seen(w, i) {
            let k = choose|k: int| 0 <= k < w.len() && (#[trigger] w[k]).0.0 == i;
            assert(u[k].0.0 == i);
        } else if seen(u, i) {
            let k = choose|k: int| 0 <= k < u.len() && (#[trigger] u[k]).0.0 == i;
            assert(w[k].0.0 == i);
        }
    }
    assert forall|j: int, k: int| 0 <= j < k < u.len() implies
        (#[trigger] u[j]).0 != (#[trigger] u[k]).0 by {
        assert(u[j] == w[j]);
        if k < w.len() { assert(u[k] == w[k]); }
    }
}

impl Collector<Command> {
    pub(crate) fn proposals(&self) -> (r: Uniform<Command>)
        requires self.valid(), sender_row::occupied(self.view()) == self.threshold()
        ensures self.frozen(), rules::uniform_ok(self.view(), self.threshold(), r),
            r != Uniform::<Command>::InvalidQuorum
    {
        let (entries, q) = self.input();
        rules::uniform(entries, q)
    }
}

impl Collector<Value> {
    pub(crate) fn states(&self) -> (r: StateResolution)
        requires self.valid(), sender_row::occupied(self.view()) == self.threshold()
        ensures self.frozen(), rules::state_resolution_ok(self.view(), self.threshold(), r),
            r != StateResolution::InvalidQuorum
    {
        let (entries, q) = self.input();
        rules::resolve_states(entries, q)
    }
}

impl Collector<Vote> {
    pub(crate) fn votes(&self) -> (r: Resolution)
        requires self.valid(), sender_row::occupied(self.view()) == self.threshold()
        ensures self.frozen(), rules::resolution_ok(self.view(), self.threshold(), r),
            r != Resolution::InvalidQuorum
    {
        let (entries, q) = self.input();
        rules::resolve_votes(entries, q)
    }
}
} // verus!

impl<T: std::fmt::Debug> std::fmt::Debug for Collector<T> {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Collector").field("row", &self.row).finish()
    }
}
