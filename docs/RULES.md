# Wiezen table rules

The baseline is the [IWWA Wiezen regulations, version 4, 25 August 2026](https://5e98ae37-8a25-4c17-82c2-ca757ae9a98e.usrfiles.com/ugd/4e31c3_8d5426e08a674e40900934dcf95d494b.pdf)
and the [federation scoring table](https://5e98ae37-8a25-4c17-82c2-ca757ae9a98e.usrfiles.com/ugd/4e31c3_7f39426b22b94faa85efe8f53ec3611d.pdf).
This project adds Piccolo and makes the auction and zero-trick conventions
below explicit. Physical tournament procedures are outside the assistant's scope.

## Deal and play

Players sit clockwise in seats 0–3, starting with the user. Deal 13 cards each.
Each card is a suit prefix (`H C D S`) and a rank in ascending order
(`2 3 4 5 6 7 8 9 10 J Q K A`). Reveal the dealer's last card on **every**
deal and keep it visible through bidding. It belongs to the dealer until a
permitted exchange.

Follow the led suit whenever possible. Otherwise discard any card or play
trump. The highest trump wins, or the highest card of the led suit if no
trump was played. The winner leads next. Stop after the first complete trick
that fixes all four payouts. Abondance and either Solo end on reaching
the target or when even winning all remaining tricks falls short. Piccolo
ends early only if **every** declarer has at least two tricks. Either
Miserie ends early only if every declarer has taken a trick. A failed
co-declarer keeps playing while someone else's outcome is unresolved.
Vraag (alone or joined), Troel and Troela always play 13 tricks because
each additional trick can affect the settlement. Record actual tricks only.

## Auction state diagram

The auction has two terminal outcomes, **redeal** and **contract fixed**.
A request to play alone still needs the asker's decision. Identifying a
Troel partner, exposing hands and exchanging cards come after bidding.

[Open the zoomable state diagram](auction.svg) · [Full-size PNG](auction.png)

![Auction states by contract, passes, declarers and eligible responses. Double circles fix a contract or redeal.](auction.png)

### Reading the states

Each horizontal row tracks one bid and group size. The number after the dot
counts passes **at this level**. For example, `P2·1` means two Piccolo
declarers and one pass. A match keeps the count. A new bid or an Abondance
suit upgrade starts at zero.

- Follow **Pass** to the right. Follow **Meegaan** or **Match** down one row.
- Purple arrows share a downward path. From any blue state in a band, a
  seat that has never passed may jump directly to any destination listed
  on the right. Intermediate rows require no action. The two declaration
  rows have no incoming bid arrows.
- Follow **Empty** immediately if no seat owes a turn. This takes precedence
  over all bids. Double circles end the auction. The orange `Q·3` is a
  decision for the asker, with only Accept and Decline available.

For example, with dealer 3, seat 0 passes and seat 1 asks. Seats 2 and 3
pass. The path is `O·0 → O·1 → Q·0 → Q·1 → Q·2`. Seat 0 may now join
(`J·2`, partnership fixed) or pass (`Q·3`, asker decides). Seat 0 cannot
raise because of the opening pass.

### Mapping the diagram to Rust

A circle groups positions with the same bid, group size and pass count.
The complete state also needs the seats, the current trump and the turned
card. [`AuctionState`](../rust/src/lib.rs) uses `pending` to decide when
to stop. A pass counter alone cannot distinguish a live circle from the
double circle with the same label.

| Transition | State update |
| --- | --- |
| Deal → `O·0`, `T·0` or `TA·0` | `new` starts with all four seats pending and no passes. A compulsory declaration sets the bid and caller but leaves every seat eligible. |
| Select the next seat | `next_bidder` scans clockwise from `cursor`. After each action `advance` moves the cursor one seat past the actor. |
| Pass | Mark the seat in `passed` and clear it in `pending`. Keep the current bid and group. |
| Join or match | `invitation` identifies the allowed action. Keep `primary`, add the actor to `standing` and remove them from `pending`. When the group fills, drop all remaining seats that already passed. |
| Bid or improve suit | Replace `primary`, `standing` and `bid`. Start with all other seats pending. Keep earlier passers only if a fresh invitation exists. Solo slim clears all pending seats. |
| No seat pending | `resolve` returns no contract for `O·4`. For `Q·3`, [the game](../rust/src/rl/game.rs) enters `Phase::Alone`. All other closures fix the standing contract. |

For instance, an immediate Abondance 9 leaves three responses due.
After three opening passes the same bid goes straight from `A9·0` to
double-circled `A9·0`. The three previous passers cannot raise or match.

### Declarations

Start with the seat left of the dealer. Three aces require Troel and four
require Troela. Everyone else says no Troel. This preliminary round does
not remove anyone from bidding. A declaration sets the minimum contract.
Keep the partner anonymous until the auction ends, including in advice.
A player may deduce the identity from known cards. An overcall leaves the
declaration as evidence of ownership and cancels the compulsory lead.

### Bidding

The first ordinary bidder sits left of the dealer, even after a declaration.
The priority from low to high is

**Vraag / Meegaan → Abondance 9 → Piccolo → Abondance 10 → Miserie →
Abondance 11 → Abondance 12 → Troel / Troela → Miserie op tafel → Solo →
Solo slim.**

Track the seats **still owed a turn** separately from the seats that have
**ever passed**. Visit the next outstanding seat clockwise. A pass removes
that seat from the current level and gives up further raises. A fresh
invitation at a higher level lets earlier passers match it or pass once.

| Current state | Who still gets a turn | Outcome if nobody raises or joins |
| --- | --- | --- |
| Opening | All four, once each | Four passes trigger a redeal |
| Troel or Troela | All four, including the caller | Four passes fix the compulsory contract |
| Vraag | All three other seats, even earlier passers | Three consecutive passes **after Vraag** send the asker to the alone decision |
| Alone decision | Only the asker | Accept fixes Vraag alleen, decline redeals |
| Joined Vraag | Remaining seats that can raise, at most two | Partnership fixed |
| Piccolo or either Miserie | Other seats that have not responded at this level | Fix the current one, two or three declarers |
| Abondance or Solo | Other seats that can still raise | Fix the current declarer |
| Solo slim | Nobody | Fixed immediately |

A fresh bid replaces the previous group and opens a new set of responses.
A displaced bidder who has never passed may raise again. Only the turned
suit can displace an equal Abondance in a different suit. Each level allows
that improvement once. The first Solo has priority over another Solo.

Meegaan requires an open Vraag and closes it immediately. No second partner
can join. Piccolo, closed Miserie and open Miserie each allow up to three
independent declarers. Matching adds a declarer without reopening earlier
refusals at that level. Once full, skip all who could only match. Anyone
still entitled to raise gets their turn. Open Miserie replaces closed
Miserie and starts a fresh invitation.

Rotate the dealer one seat left after scoring or redealing. Manually
abandoning entry retains the dealer.

Example with dealer 0. Seat 1 asks, seat 2 joins, seat 3 passes and seat 0
bids Piccolo. Seats 1 and 2 may match, raise or pass. If both pass,
seat 3 can still match Piccolo. If both match, the group is full and
seat 3 has no turn. A raise to Abondance 10 also skips seat 3.

## Contracts and opening leads

| Contract | Goal | Trump | Leader |
| --- | --- | --- | --- |
| Vraag alleen | At least 5 | Turned suit | Dealer's left |
| Vraag + meegaan | At least 8 combined | Turned suit | Dealer's left |
| Abondance 9–12 | At least the bid | Declarer's choice | Declarer |
| Piccolo | Exactly 1 each | None | Dealer's left |
| Miserie, closed or open | Zero each | None | Dealer's left |
| Troel | At least 8 combined | Fourth ace's suit | Partner with that ace |
| Troela | At least 9 combined | Hearts | Partner with the identifying heart |
| Solo | All 13 | Any suit or no trump | Solo bidder plays first |
| Solo slim | All 13 | Turned suit | Solo slim bidder plays first |

The Troel partner must lead the fourth ace. For Troela descend from the king
of hearts until reaching the highest heart outside the caller's hand. Its
holder must lead it. The ace of hearts remains high. For Abondance the
declarer names trump but may lead any card.

### Miserie preparations

For **open Miserie**, reveal every declarer's 13 cards before the first
card and leave all remaining cards visible. No exchange is allowed.

Only a dealer playing **closed Miserie** may offer the turned card for a
specific card in any suit. The dealer may keep the card instead. A holder
also playing Miserie can refuse. After refusal the dealer may ask for a
different card, keep the turned card or withdraw from Miserie. Other
declarers continue. Public refusals establish ownership. An accepted swap
moves both cards between hands. Evaluate compulsory declarations using the
original deal. An exchange that creates a three-ace holding cannot trigger
a new Troel.

## Scoring

Every result sums to zero. For partnerships the table shows **each partner's**
change. Each defender receives the opposite. For a single declarer the table
shows **the declarer's total**. Each opponent receives the opposite divided
by three. Here `t` denotes tricks taken by the declaring side.

| Contract | Below target | From target through 12 | All 13 |
| --- | --- | --- | --- |
| Vraag alleen | 6t − 36 | 3(t − 3) | +60 |
| Vraag + meegaan | 2t − 20 | t − 6 | +14 |
| Troel | 2t − 20 | 2(t − 6) | +28 |
| Troela | 2t − 22 | 2(t − 7) | +24 |

The published table starts at one trick. Extending its progression to zero
gives −36 for Vraag alleen, −20 each for joined Vraag and Troel, and −22 each
for Troela. Abondance 9, 10, 11 and 12 pay ±15, ±18, ±24 and ±27 to the
declarer. Solo pays ±75 and Solo slim ±90.

### Independent declarers

Each Piccolo, Miserie or open Miserie declarer wins or loses respectively
**5, 7 or 14 points against every other seat**, including other declarers.
Add all these settlements. For a single declarer that gives ±15, ±21 or ±42.
A successful Piccolo requires exactly one trick. Taking zero also fails.

The closed Miserie outcomes below list successful declarers first, then failed
declarers, then defenders. Double these amounts for open Miserie. Multiply by
5/7 for Piccolo using the Piccolo success condition.

| Declarers | Successful | Four changes |
| --- | --- | --- |
| 2 | 0 | −14, −14, +14, +14 |
| 2 | 1 | +28, −28, 0, 0 |
| 2 | 2 | +14, +14, −14, −14 |
| 3 | 0 | −7, −7, −7, +21 |
| 3 | 1 | +35, −21, −21, +7 |
| 3 | 2 | +21, +21, −35, −7 |
| 3 | 3 | +7, +7, +7, −21 |

The [roadmap](ROADMAP.md) tracks evaluation of the local Piccolo stake.
