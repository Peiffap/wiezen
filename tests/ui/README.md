# Offline theme and layout checks

From the repository root, render the production components with synthetic input
in isolated shadow roots. The HTML has no server, history or network access.
Node generates the fixtures. The optional macOS capture uses the system WebKit
and requires the Xcode command line tools.

```sh
out=$(mktemp -d)
node tests/ui/fixtures.mjs "$out"
clang -fobjc-arc -framework AppKit -framework WebKit tests/ui/snapshot.m -o "$out/snapshot"
"$out/snapshot" "$out/navigation.html" "$out/navigation" 390 216
"$out/snapshot" "$out/tables.html" "$out/tables" 1100 1090
"$out/snapshot" "$out/bids.html" "$out/bids" 1000 700
"$out/snapshot" "$out/bids.html" "$out/bids-phone" 390 1200
"$out/snapshot" "$out/play.html" "$out/play-phone" 390 1040
"$out/snapshot" "$out/archive.html" "$out/games" 1100 900
"$out/snapshot" "$out/poll.html" "$out/poll" 1100 900
"$out/snapshot" "$out/poll.html" "$out/poll-phone" 390 900
"$out/snapshot" "$out/review.html" "$out/replay" 1100 1190
"$out/snapshot" "$out/review.html" "$out/review" 390 2005
"$out/snapshot" "$out/help.html" "$out/help" 1100 1140
"$out/snapshot" "$out/help.html" "$out/help-phone" 390 1960
"$out/snapshot" "$out/help.html" "$out/help-small" 320 2050
"$out/snapshot" "$out/retry.html" "$out/retry" 1100 565
"$out/snapshot" "$out/retry.html" "$out/retry-phone" 390 950
"$out/snapshot" "$out/paired.html" "$out/paired" 1100 600
"$out/snapshot" "$out/paired.html" "$out/paired-phone" 390 980
"$out/snapshot" "$out/answer.html" "$out/answer" 1100 1210
"$out/snapshot" "$out/answer.html" "$out/answer-phone" 390 2030
"$out/snapshot" "$out/exchange.html" "$out/exchange" 1100 565
"$out/snapshot" "$out/exchange.html" "$out/exchange-phone" 390 720
"$out/snapshot" "$out/marks.html" "$out/marks" 1100 1140
"$out/snapshot" "$out/marks.html" "$out/marks-phone" 390 1960
"$out/snapshot" "$out/archive.html" "$out/archive" 390 850
for width in 320 360 390 430 1100; do
  "$out/snapshot" "$out/assist.html" "$out/assist-$width" "$width" 650
  "$out/snapshot" "$out/manual.html" "$out/manual-$width" "$width" 1340
done
```

The same mounted elements receive light, dark and light again through the
inherited color scheme and Streamlit color variables. Each run writes three
numbered PNGs in the temporary directory and reports measured contrast.
The probe checks rendered text, focus and chart marks against the nearest
opaque fill, approximating the felt with its brightest color. It simulates
hover and focus selectors. Inspect the snapshots for spacing and native
controls, then check Settings → Theme in Streamlit for the picker itself.
The navigation example simulates Streamlit's segmented control state attributes
and selected hover style. Verify those selectors after upgrading Streamlit.
The Play and bidding fixtures focus a playable card or an expanded bid's suit.
They repeat the same position, update the session badge and advance the turn.
Only the turn change should clear the selection and focus.
The Assist examples check hand entry and in-game choices. They verify suit
order, rank positions, touch target size and focus after a server response
or a change of turn.

The help fixture updates a different decision while a player reads the
replay. It checks focus, Escape dismissal, tap pinning and single-tap
closure across polls. Removing the control or switching games clears the pin.
With Recorded at play open, it also counts replay replacements for an
off-screen update, checks that a visible update keeps the disclosure open
and focused, and navigates to the other decision to verify fresh progress.

The paired fixture follows the same player from the opening lead to their
next play in two synthetic replays. The opponents exchange the king and
four of clubs between fixtures, changing a later play and the outcome.
Before each answer the probe compares rendered text and all prompt markup,
including labels, titles and control order. It updates a later position from
queued to running to complete, checks focus and verifies no request was sent.
The capture shows the second prompt. This checks WebKit and the markup
available to assistive technology. It does not run a screen reader.

The poll fixture uses a MutationObserver on a grid of 240 synthetic games.
It counts added buttons, removed buttons and added nodes inside the grid
for an identical poll, one progress update, a search and an equivalent
search. It also checks focus, tooltip text and dismissal, scroll position
and selection using the latest token. The probe measures DOM changes only.
To reproduce the earlier behavior, run the same poll fixture in an isolated
archive of this revision with just `archive.js` from `c84a9b4`. The check
fails with the original counts in the exception.
