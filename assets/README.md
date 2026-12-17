# Assets

Both files are generated, not drawn, so the claims on them can be corrected
rather than quietly going stale.

## `demo.gif`

The README banner. Thirty seconds: an opening card stating the problem, then
five captioned beats of a real five-task queue. Queue the work, the agent gets
one brief, it records the outcome and is told to stop, the context is cleared,
the next task arrives fresh.

The opening card is prose on a panel, not a staged terminal capture. Every
other frame is real captured output, and faking one would make all of it worth
less.

Every line of output in it was produced by actually running the commands. The
typing animation, the pacing and the captions are the additions, because a
still frame cannot show a queue advancing and a queue advancing is the product.

The first version was one accumulating wall of text at eight seconds, which is
unreadable: by the time you work out what you are looking at it has moved on.
Each beat now clears before the next and holds long enough to read. It is three
times longer and slightly smaller, because clearing between beats compresses
far better than a screen that only ever gains text.

```bash
python assets/make_demo.py
```

## `social-preview.png`

1280x640, which is what GitHub wants under Settings, then Social preview. The
status panel on it is the real output shape of `pitstop status`.

```bash
python assets/make_social_preview.py --tests 221
```
