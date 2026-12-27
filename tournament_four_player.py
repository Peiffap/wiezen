"""Paired four-agent Wiezen tournament: Python/Rust x 100/250 ms.

Each game seats one agent of each configuration. Seat/dealer assignments rotate,
all configurations see the same deal, and both auction decisions and card-play
moves are timed. Rust configurations require the compiled PyO3 extension.
"""
from __future__ import annotations
import argparse, csv, json, random, time
from collections import defaultdict
from pathlib import Path
import strategy

CONFIGS = [
    {"name": "python_100ms", "engine": "python", "budget": 0.100},
    {"name": "python_250ms", "engine": "python", "budget": 0.250},
    {"name": "rust_100ms", "engine": "rust", "budget": 0.100},
    {"name": "rust_250ms", "engine": "rust", "budget": 0.250},
]
PRIORITY = {"Vraag":1,"Meegaan":1,"Piccolo":2,"Abondance 9":3,"Abondance 10":4,
            "Miserie":5,"Abondance 11":6,"Abondance 12":7,"Troel":8,"Troela":8,
            "Miserie op tafel":9,"Solo":10,"Abondance 13":10,"Solo slim":11}


def rot(seat: int, origin: int) -> int:
    return (seat - origin) % 4


def _engine(config, native):
    if config["engine"] == "rust":
        if native is None or not hasattr(native, "recommend_fast") or not hasattr(native, "auction_tree_advice_fast"):
            raise RuntimeError("Rust tournament requested, but the complete native engine is not built. Run `uv sync` first.")
        strategy._rust_core = native
    else:
        strategy._rust_core = None


def _auction_decision(config, native, hand, dealer, turned, bids, order,
                      seat, seed, phase="auction", troel=None):
    _engine(config, native)
    rbids = []
    for b in bids:
        item = {"seat": rot(b["seat"], seat), "action": b["action"]}
        if "joins" in b: item["joins"] = rot(b["joins"], seat)
        if "trump" in b: item["trump"] = b["trump"]
        rbids.append(item)
    rorder = [rot(p, seat) for p in order]
    rdealer = rot(dealer, seat)
    kwargs = {}
    if troel:
        kwargs = {"troel_overcall": True, "base_contract": troel["contract"],
                  "base_declarer": rot(troel["declarer"], seat),
                  "base_partner": rot(troel["partner"], seat)}
    started = time.perf_counter()
    rows = strategy.auction_tree_advice(
        hand, dealer=rdealer, turned_card=turned, bids=rbids, phase=phase,
        bid_order=rorder, time_budget=config["budget"],
        seed=seed, **kwargs)
    elapsed = time.perf_counter() - started
    chosen = rows[0] if rows else {"action":"Pass", "trump":None}
    result = {"seat":seat, "action":chosen["action"]}
    if chosen.get("trump"): result["trump"] = chosen["trump"]
    if result["action"] == "Meegaan":
        asker = next((b["seat"] for b in bids if b["action"]=="Vraag"), None)
        if asker is not None: result["joins"] = asker
    return result, elapsed, rows[0].get("samples",0) if rows else 0


def _troel_declaration(hands, dealer):
    order = [(dealer+i)%4 for i in (1,2,3,4)]
    aces = {p:[c for c in hands[p] if c[1:]=="A"] for p in range(4)}
    for p in order:
        if len(aces[p]) == 4:
            hearts = [(strategy.RV[c[1:]], owner, c) for owner in range(4) if owner!=p
                      for c in hands[owner] if c[0]=="H"]
            _, partner, forced = max(hearts)
            return {"contract":"Troela","declarer":p,"partner":partner,
                    "trump":"H","forced_card":forced}
        if len(aces[p]) >= 3:
            fourth = next((q for q in range(4) if q!=p and aces[q]), None)
            if fourth is not None:
                forced = aces[fourth][0]
                return {"contract":"Troel","declarer":p,"partner":fourth,
                        "trump":forced[0],"forced_card":forced}
    return None


def _resolve_special(bids, turned, dealer):
    specials = [b for b in bids if b["action"] not in ("Pass","Vraag","Meegaan")]
    if not specials: return None
    winner = max(specials, key=lambda b:(PRIORITY.get(b["action"],0),-bids.index(b)))
    action = winner["action"]
    trump = winner.get("trump")
    target = int(action.split()[-1]) if action.startswith("Abondance") else (1 if action=="Piccolo" else 13 if action in ("Solo","Solo slim") else 0)
    declarer, partner = winner["seat"], None
    if action == "Abondance 13":
        action = "Solo slim" if turned and trump == turned[0] else "Solo"
        target = 13
    if action == "Solo slim":
        trump = turned[0] if turned else trump
        leader = (dealer+1)%4
    elif action in ("Miserie","Miserie op tafel","Piccolo"):
        trump = None; leader = (dealer+1)%4
    else:
        leader = declarer
    return {"contract":action,"target":target,"declarer":declarer,"partner":partner,
            "trump":trump,"leader":leader,"forced_card":None}


def _auction(hands, dealer, turned, configs, native, game_seed):
    order=[(dealer+i)%4 for i in (1,2,3,4)]
    troel=_troel_declaration(hands,dealer)
    bid_log=[]; auction_time=[0.0]*4; auction_samples=[0]*4
    if troel:
        for idx,seat in enumerate(order):
            agent=(seat-game_seed)%4
            action,elapsed,samples=_auction_decision(
                configs[agent],native,hands[seat],dealer,turned,bid_log,order,seat,
                game_seed*10007+idx,phase="auction",troel=troel)
            bid_log.append(action); auction_time[agent]+=elapsed; auction_samples[agent]+=samples
        special=_resolve_special(bid_log,turned,dealer)
        if special: return special,bid_log,auction_time,auction_samples
        return {"contract":troel["contract"],"target":8 if troel["contract"]=="Troel" else 9,
                "declarer":troel["declarer"],"partner":troel["partner"],
                "trump":troel["trump"],"leader":troel["partner"],
                "forced_card":troel["forced_card"]},bid_log,auction_time,auction_samples

    for idx,seat in enumerate(order):
        agent=(seat-game_seed)%4
        action,elapsed,samples=_auction_decision(
            configs[agent],native,hands[seat],dealer,turned,bid_log,order,seat,
            game_seed*10007+idx,phase="auction")
        bid_log.append(action); auction_time[agent]+=elapsed; auction_samples[agent]+=samples

    askers=[b for b in bid_log if b["action"]=="Vraag"]
    joiners=[b for b in bid_log if b["action"]=="Meegaan"]
    if askers and not joiners:
        asker=askers[0]["seat"]
        passed={b["seat"] for b in bid_log if b["action"]=="Pass"}
        start=order.index(asker)
        second=[p for p in order[start+1:]+order[:start] if p in passed]
        for idx,seat in enumerate(second):
            agent=(seat-game_seed)%4
            action,elapsed,samples=_auction_decision(
                configs[agent],native,hands[seat],dealer,turned,bid_log,order,seat,
                game_seed*20011+idx,phase="join_round")
            auction_time[agent]+=elapsed; auction_samples[agent]+=samples
            if action["action"]=="Meegaan":
                action["joins"]=asker; bid_log.append(action); break
    special=_resolve_special(bid_log,turned,dealer)
    if special: return special,bid_log,auction_time,auction_samples
    if askers:
        asker=askers[0]["seat"]
        joiner=next((b["seat"] for b in bid_log if b["action"]=="Meegaan" and b.get("joins")==asker),None)
        return {"contract":"Vraag + meegaan" if joiner is not None else "Vraag alleen",
                "target":8 if joiner is not None else 5,"declarer":asker,"partner":joiner,
                "trump":turned[0] if turned else None,"leader":(dealer+1)%4,"forced_card":None},bid_log,auction_time,auction_samples
    return None,bid_log,auction_time,auction_samples


def play_game(game_index, seed, configs, native):
    rng=random.Random(seed+game_index)
    dealer=game_index%4
    redeals=0
    while True:
        deck=strategy.DECK[:];rng.shuffle(deck)
        hands={p:set(deck[p*13:(p+1)*13]) for p in range(4)}
        turned=rng.choice(sorted(hands[dealer]))
        resolved,bids,auction_time,auction_samples=_auction(hands,dealer,turned,configs,native,game_index)
        if resolved is not None: break
        redeals+=1
        if redeals>=50: raise RuntimeError("50 consecutive all-pass redeals; bidding policies may be too passive")

    contract=resolved["contract"]; target=resolved["target"]
    declarer=resolved["declarer"]; partner=resolved["partner"]
    trump=resolved["trump"]; leader=resolved["leader"]
    forced=resolved["forced_card"]
    played=set(); records=[]; voids={p:set() for p in range(4)}; tricks=[0]*4
    card_time=[0.0]*4; card_samples=[0]*4; card_decisions=[0]*4
    first_play=True
    while any(hands.values()):
        trick=[]
        for off in range(4):
            seat=(leader+off)%4
            if not hands[seat]: continue
            agent=(seat-game_index)%4; config=configs[agent]
            if first_play and forced is not None and seat==leader:
                chosen=forced; elapsed=0.0; samples=0
            else:
                _engine(config,native)
                started=time.perf_counter()
                rows=strategy.recommend(
                    hands[seat],played,records,trick,tricks,seat,leader,trump,voids,
                    contract=contract,target=target,declarer=declarer,partner=partner,
                    samples=1,seed=seed+game_index*100003+len(records),bids=bids,
                    time_budget_seconds=config["budget"],dealer=dealer,turned_card=turned)
                elapsed=time.perf_counter()-started
                legal=strategy.legal_cards(hands[seat],trick,trump)
                chosen=rows[0]["card"] if rows else min(legal,key=lambda c:strategy.CARD_RANK[c])
                samples=rows[0].get("samples",0) if rows else 0
            legal=strategy.legal_cards(hands[seat],trick,trump)
            if chosen not in legal: raise AssertionError(f"illegal move {chosen} by {seat}; legal={legal}")
            if trick and chosen[0]!=trick[0][1][0]: voids[seat].add(trick[0][1][0])
            hands[seat].remove(chosen);played.add(chosen);records.append((seat,chosen));trick.append((seat,chosen))
            card_time[agent]+=elapsed;card_samples[agent]+=samples;card_decisions[agent]+=1
            first_play=False
        winner=strategy.trick_winner(trick,trump)
        tricks[winner]+=1;leader=winner
    settlement=strategy.score_game(contract,target,tricks,declarer,partner)
    return {"game":game_index+1,"dealer":dealer,"contract":contract,"target":target,
            "declarer":declarer,"partner":partner,"trump":trump,"bids":bids,
            "tricks":tricks,"score_changes":settlement["score_changes"],"redeals":redeals,
            "auction_time":auction_time,"auction_samples":auction_samples,
            "card_time":card_time,"card_samples":card_samples,"card_decisions":card_decisions}


def run(args):
    native=strategy._rust_core
    configs=[dict(c) for c in CONFIGS]
    if args.python_only:
        for c in configs:
            if c["engine"]=="rust": c["engine"]="python"; c["name"] += "_python_smoke"
    if any(c["engine"]=="rust" for c in configs) and native is None:
        raise SystemExit("Native Rust extension is unavailable. Build it with `uv sync` before running this tournament.")
    totals=defaultdict(int); games=[]; times=defaultdict(lambda:[0.0,0.0,0,0])
    for i in range(args.games):
        result=play_game(i,args.seed,configs,native);games.append(result)
        for seat in range(4):
            agent=(seat-i)%4;name=configs[agent]["name"]
            totals[name]+=result["score_changes"][seat]
            times[name][0]+=result["auction_time"][agent]
            times[name][1]+=result["card_time"][agent]
            times[name][2]+=result["auction_samples"][agent]
            times[name][3]+=result["card_samples"][agent]
        if (i+1)%max(1,args.progress_every)==0:
            print(f"completed {i+1}/{args.games}: {result['contract']} · tricks={result['tricks']}",flush=True)
    summary=[]
    for c in configs:
        name=c["name"];a=times[name]
        summary.append({"agent":name,"total_points":totals[name],"points_per_game":totals[name]/args.games,
                        "auction_seconds":round(a[0],3),"card_seconds":round(a[1],3),
                        "auction_samples":a[2],"card_samples":a[3]})
    out=Path(args.output);out.write_text(json.dumps({"seed":args.seed,"games":games,"summary":summary},indent=2),encoding="utf-8")
    print(json.dumps(summary,indent=2));print(f"saved {out}")


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--games",type=int,default=100)
    ap.add_argument("--seed",type=int,default=20261227)
    ap.add_argument("--output",default="tournament_four_player_results.json")
    ap.add_argument("--progress-every",type=int,default=1)
    ap.add_argument("--python-only",action="store_true",help="Run a mechanics smoke test without the native extension")
    run(ap.parse_args())
