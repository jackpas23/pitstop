# Assets

Both files are generated, not drawn, so the claims on them can be corrected
rather than quietly going stale.

## `demo.gif`

The README banner. Six captioned beats: the problem in one line, queue any
list with a template, the agent gets one task, it records the outcome and
stops, the context clears and the next arrives, and finally the shapes of work
this fits. That last beat exists because the first five show the mechanism on
one example, and a reader needs to see their own job in it.

Every line of terminal output was produced by actually running the commands.
The typing animation, the pacing and the captions are the additions, because a
still frame cannot show a queue advancing and a queue advancing is the product.
The opening line is prose on a panel, not a staged compaction transcript, since
faking one frame would make the real ones worth less.

Pacing is computed rather than guessed. Each beat is held for its own word
count plus a moment to take in the screen, and a line with a column gap in it
counts for less because a table is scanned rather than read. Guessed holds
were three to six times too short, and counting the use-case table as prose
held it for thirteen seconds, which is longer than anyone looks at a table.

```bash
python assets/make_demo.py
```

## `social-preview.png`

1280x640, which is what GitHub wants under Settings, then Social preview. The
status panel on it is the real output shape of `pitstop status`.

```bash
python assets/make_social_preview.py --tests 221
```
