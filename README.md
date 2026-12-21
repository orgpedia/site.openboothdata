# Open Booth Data

The site at **openboothdata.orgpedia.in**: for every state and election in India, how far the booth-wise results
(Form 20) and the polling-station lists have got, from collected to read into checked tables.

It is built from the state repositories in `~/orgpedia/ec-form20/<code>-form20` (their `import/infos/`, their files,
and their flow's status records) and served by GitHub Pages from `docs/` on `main`.

    make            # build docs/
    make preview    # build _preview/ and open it
    make publish    # build, check, commit and push

| Path | What |
|---|---|
| `src/build.py` | the builder: reads the repositories, writes the pages |
| `src/assets/` | logo, icons, and `share.png` (1200 × 630) for link previews |
| `src/cache.json` | what was learnt from the files themselves: text or scanned, stations in each list (by record key) |
| `docs/` | the built site (do not edit by hand) |

Hosting: GitHub Pages (Settings → Pages: branch `main`, folder `/docs`); the address comes from `docs/CNAME`;
HTTPS through Cloudflare (`openboothdata` CNAME → `orgpedia.github.io`, proxied, SSL Full (strict)).

Analytics: Cloudflare Web Analytics and Microsoft Clarity (strict masking); their page-side ids are in
`src/build.py`. Licence: CC BY 4.0.
