# Open Booth Data: openboothdata.orgpedia.in, built from the state repositories beside this one and served by
# GitHub Pages from docs/ on main.
#
#   make              build the site into docs/
#   make preview      build into _preview/ with relative links only, and open it
#   make probe        look at new files (text or scanned, stations in a list) until none are left
#   make publish      build, check, commit docs/ and src/, and push: the site updates in a minute or two
#   make check        the files a published site needs

SITE_URL ?= https://openboothdata.orgpedia.in
ROOT     ?= ..
# data_ec_form20, while it is still around: files not yet copied into the repositories are looked at there
OLD_DATA ?= $(wildcard ../../data_ec_form20)
PY       ?= python3
BUILD     = $(PY) src/build.py --root $(ROOT) $(if $(OLD_DATA),--old-data $(OLD_DATA))

.PHONY: all build preview probe publish check help

all: build

build:
	SITE_URL=$(SITE_URL) $(BUILD) --out docs

preview:
	SITE_URL= $(BUILD) --out _preview
	@open _preview/index.html 2>/dev/null || echo "open _preview/index.html"

probe:
	@for i in 1 2 3 4 5 6 7 8 9 10; do \
	  SITE_URL=$(SITE_URL) PROBE_SECONDS=600 $(BUILD) --out docs 2>&1 | tee /dev/stderr | grep -q "left, run make probe" || break; \
	done

publish: build check
	git add docs src makefile README.md .gitignore
	git diff --cached --quiet || git commit -m "Update the site, $$(date +%Y-%m-%d)"
	git push -u origin main

check:
	@test -f docs/index.html && test -f docs/CNAME && test -f docs/.nojekyll && test -f docs/sitemap.xml \
	  || { echo "docs/ is missing files: run make"; exit 1; }
	@grep -q '$(SITE_URL)' docs/sitemap.xml || { echo "sitemap.xml is not for $(SITE_URL)"; exit 1; }
	@test -f src/assets/share.png || echo "note: no src/assets/share.png yet; link previews have no picture"
	@echo "docs/: $$(ls docs/states | wc -l | tr -d ' ') state pages, for $$(cat docs/CNAME)"

help:
	@sed -n '1,9p' makefile
