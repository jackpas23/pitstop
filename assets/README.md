# Assets

Both files are generated, not drawn, so the claims on them can be corrected
rather than quietly going stale.

## `demo.gif`

The README banner. Eight seconds of a five-task queue: load, start, settle a
task, the context clear, the next brief, the progress bar part way through.

Every line of output in it was produced by actually running the commands. The
only things added are the typing animation and the pacing, because a still
frame cannot show a queue advancing and a queue advancing is the product.

```bash
python assets/make_demo.py
```

## `social-preview.png`

1280x640, which is what GitHub wants under Settings, then Social preview. The
status panel on it is the real output shape of `pitstop status`.

```bash
python assets/make_social_preview.py --tests 221
```
