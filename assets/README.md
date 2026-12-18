# Project page and preview images

The README animation, share card and [interactive walkthrough](../site/claude-code-long-tasks.html)
share the same seven scenes. The shipment and refresh timing come from
the [hosted trial](../docs/benchmark.md#one-task-across-context-windows).
The six jobs come from [the sample queue](../examples/everyday/).
The animation illustrates the steps. The browser never runs a shell.
[The integration suite](../tests/test_end_to_end.py) verifies the queue handoffs
with real tmux and a stand-in agent.

## Regenerating the previews

Install ImageMagick 7 (the `magick` command) for GIF encoding. Playwright
and ImageMagick are for maintainers only.

```bash
python -m pip install playwright
playwright install chromium
python assets/make_demo.py
python assets/make_social_preview.py
```

To include an MP4 for a release, install FFmpeg with libx264 and run
`python assets/make_demo.py --video /tmp/pitstop-claude-code.mp4`.
The program captures the same frames for both formats in headless Chromium.
It uses `recording.css` to hide the controls. The web version is
reader-paced and respects reduced motion. Check the receipt, the six
queue items and the commands at desktop and mobile widths.

## `social-preview.png`

The 1280×640 share card uses the opening scene. Regenerate it with the GIF.

The Pages workflow includes this file as `social-preview.png`. GitHub's own
repository card requires a separate upload under Settings → General → Social
preview. See [GitHub's preview requirements](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/customizing-your-repositorys-social-media-preview).

## Project page

Open `site/index.html` directly or run `python -m http.server --bind 127.0.0.1
--directory site` from the repository root. No build or backend is required.
The six-task example and the long-task walkthrough work offline.

To deploy the public repository, set Settings → Pages → Source to GitHub Actions
and run the **Project site** workflow on `main`. It skips private repositories
and forks. After the first deploy, changes to the page and preview on `main`
redeploy automatically. Verify the canonical URL, sitemap and card image before
linking to the site. The [transfer checklist](../docs/releasing.md#moving-the-repository)
covers domain changes, canonical links and external listings.

After deployment the workflow fetches the public page and every staged file
and compares their contents. On the first attempt of a push, it also submits
all three canonical HTML URLs to [IndexNow](https://www.indexnow.org/documentation).
The public verification value in `site/indexnow.txt` applies only to the
`/pitstop/` prefix. A manual redeploy skips the notification.

Check the Actions summary for the response. A 200 or 202 acknowledges the
submission. Inclusion and ranking are up to the participating search engines.
A failed notification produces a warning and leaves the deployment intact.

Keep the install commands and key findings visible in HTML with JavaScript
disabled. The [plain-text index](../site/llms.txt) links readers and
assistants to source documents and the experiment. Check that those links
still work whenever the documentation moves.

## Publish the video

The [video page](../site/claude-code-demo.html) uses the MP4 from the
0.3.0 release. Its poster is the deployed preview image. When replacing
the video, regenerate it from the walkthrough and check playback with
JavaScript disabled. Keep the visible transcript, file, duration,
publication date, VideoObject and video sitemap entry in sync. Preserve
the GitHub Atom feed link on every public page.
