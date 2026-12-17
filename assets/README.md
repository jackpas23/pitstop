# Assets

Both files are generated, not drawn, so the claims on them can be corrected
rather than quietly going stale.

## `demo.gif`

The README banner. Five captioned beats: the problem in one line, queue the
work, the agent gets one task, it records the outcome and stops, the context
clears and the next task arrives.

Every line of terminal output in it was produced by actually running the
commands. The typing animation, the pacing and the captions are the additions,
because a still frame cannot show a queue advancing and a queue advancing is
the product. The opening line is prose on a panel, not a staged compaction
transcript, since faking one frame would make the real ones worth less.

Pacing is computed, not guessed. Each beat is held for its own word count at
three words a second plus a moment to take in the shape of the screen. Guessed
holds were three to six times too short to read, and the first version was
also carrying twice the words it needed.

```bash
python assets/make_demo.py
```

## `social-preview.png`

1280x640, which is what GitHub wants under Settings, then Social preview. The
status panel on it is the real output shape of `pitstop status`.

```bash
python assets/make_social_preview.py --tests 221
```
