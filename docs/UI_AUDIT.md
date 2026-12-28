# Wiezen usability audit

Baseline `00143d0`. The checks used synthetic hands and review estimates,
temporary JSON and SQLite files and a separate Streamlit server on 8511.
No personal history or training runs were used. The coaching fixtures test
presentation and navigation. They provide no evidence of playing strength.

## What changed

| Journey | Observation | Change |
| --- | --- | --- |
| Manual setup | A routine negative declaration round required four submissions. | One button records all remaining negative responses after validation. The individual controls remain for mixed rounds. |
| Manual play | The other three seats required typing, often below the fold. A player could trigger a nine-second analysis on every turn even when just logging cards. | The table offers cards consistent with the recorded facts. Codes still work. Automatic card help can be turned off independently from bidding. |
| Both tables | Following suit hid part of the hand. The remaining cards moved and reading the hand required another click. Bot clocks looked like an unexplained pair of numbers. | Keep every card in order and dim unavailable cards. Label bid and card times. Show the declarers’ trick target next to trump, including separate and combined targets. |
| Review | A shared result could look like many independently measured moves. A match compared the same card with itself. | One row per saved card group with one sample count. Outline the other top cards and mark the played card in gold. Keep old ungrouped estimates intact. |
| Review | “Win” conflated a positive score with making the contract. The gap, bid stage and sampling error were difficult to interpret. | Show the acting seat's expected points, chance of gaining points, standard error and samples. Show bid survival and conditional outcomes separately. Identify the initial comparison and independent check. |
| Navigation | Two selectors and a manual log tab separated replay from exports. | Use Play, Review and Assist. One saved-deal selector drives replay, downloads and manual deep analysis. |
| Navigation | Charts came before the explanation on phones. A background refresh read scroll offsets from detached elements and moved keyboard focus. | Put coaching first on narrow screens. Capture the offsets before repaint and restore focus without scrolling. |

## Repeatable checks

- Use `node --test tests/*.mjs` for component behaviour. Use the Python checks
  in [architecture](ARCHITECTURE.md#build-and-verification) for the Streamlit
  transitions, public constraints, archive and native bridge.
- In an isolated checkout with temporary histories, deal a hand of hearts,
  turn the two of hearts and record four negative declarations. Let Left
  bid closed Miserie, pass twice and match as dealer. Record Left refusing
  the two of clubs, then swapping the three of clubs. The three belongs
  to you. The two is possible only for Left. Enter the two, three and four
  of diamonds clockwise, discard the three of clubs and check the previous
  trick and new leader.
- Change the turned card before the first bid and return to the hand picker.
  Confirm the selection survives a trip to Review and the rank columns
  stay fixed at phone width. With two open declarers, switch the active
  seat and verify cards assigned to the first are unavailable to the second.
- For an early settlement, repeat with only Left declaring Miserie. Enter
  the twos of clubs, diamonds, spades and hearts. Check the four deltas,
  open Review and return to Assist. Undo the two of hearts, play the
  three instead and apply the score once. Verify only the corrected line
  appears in storage. Open Review last
  deal and verify one entry with both downloads and manual deep analysis.
- With bots, bid Solo slim and play legal cards until settlement. Open
  replay, return to Play and select Next deal. Verify dealer rotation and
  practice totals separately from the manual scoreboard.
- Open a saved deal in Review. Compare Player view with Actual deal,
  jump between turns, try Home and End and navigate on a phone. Keep a
  scrollable move list partway down and focus Next move while a new
  estimate arrives. The selection, focus and list position should survive.

## Remaining work and integration notes

- The picker can only test consistency. An opponent’s revoke can surface
  several plays later. Undo back to the mistake and enter the corrected
  sequence before applying the score.
- On small screens the manual text form, help and standings can still
  require scrolling. Long auctions and several open hands deserve more
  testing with real players. Streamlit
  can also remount a component during a full page change.
- The archive does not retain the conditional sample count or a paired
  standard error for a difference. If the architecture session adds them,
  preserve missing values for old rows. The UI uses individual standard
  errors only. No schema change or engine update is required for this work.
- Chrome checks used desktop and emulated viewport widths, including
  360, 390, 768, 1024 and 1440 pixels. Native touch, assistive technology
  and other browsers remain unverified. Network setup used a synthetic
  checkpoint in tests. No trained weights were loaded for the browser run.
