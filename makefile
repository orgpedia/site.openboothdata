# Open Booth Data: openboothdata.orgpedia.in, built from the state repositories beside this one and served by
# GitHub Pages from docs/ on main.
#
#   make              build the site into docs/
#   make preview      build into _preview/ with relative links only, and open it
#   make probe        look at new files (text or scanned, stations in a list) until none are left
#   make publish      build, check, commit docs/ and src/, and push: the site updates in a minute or two
#   make check        the files a published site needs
#   make acs          the constituency figures from each repository's read Form 20s (where new ones were read)
#   make checks       the three checks of the Form 20s from 2014 on (where new ones were read); STATES="ka mh" for some
#   make update       all of it: make acs and make checks, then make publish

SITE_URL ?= https://openboothdata.orgpedia.in
ROOT     ?= ..
# data_ec_form20, while it is still around: files not yet copied into the repositories are looked at there
OLD_DATA ?= $(wildcard ../../data_ec_form20)
PY       ?= python3
BUILD     = $(PY) src/build.py --root $(ROOT) $(if $(OLD_DATA),--old-data $(OLD_DATA))

# the ecform20 package with ecform20.acs (each state repository's own uv environment runs it)
TEMPLATE_SRC ?= $(abspath ../template.ec-form20/packages/ecform20/src)
FLOWS = $(wildcard $(ROOT)/*-form20/flow/form20/build_doc_/output)

# the constituency figures and the checks need govdoc alone: the runner's Python where it is there (text_run/), else the state repository's own
RUN_PY   ?= $(wildcard $(abspath $(ROOT))/text_run/.venv/bin/python)
CHECK_PY  = $(if $(RUN_PY),$(RUN_PY),uv run python)
EC_STATS ?= $(abspath $(ROOT)/../ec-stats/export/elections)
STATES   ?= $(patsubst %-form20,%,$(notdir $(patsubst %/flow/form20/build_doc_/output,%,$(FLOWS))))

.PHONY: all build preview probe publish check acs checks update help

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
	@test -f src/assets/share.jpg || echo "note: no src/assets/share.jpg yet; link previews have no picture"
	@echo "docs/: $$(ls docs/states | wc -l | tr -d ' ') state pages, for $$(cat docs/CNAME)"

acs:
	@for out in $(FLOWS); do \
	  task=$$(dirname "$$out"); repo=$$(cd "$$task/../../.." && pwd); tsv="$$task/review/f20_acs.tsv"; \
	  if [ ! -f "$$tsv" ] || [ -n "$$(find "$$out" -name '*.govdoc.json.zst' -newer "$$tsv" -print -quit)" ]; then \
	    echo "$$repo: reading the constituency figures from its Form 20s"; \
	    (cd "$$repo" && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$(TEMPLATE_SRC)" $(CHECK_PY) -m ecform20.acs flow/form20/build_doc_) || exit 1; \
	  else echo "$$repo: constituency figures up to date"; fi; \
	done

checks:
	@for s in $(STATES); do \
	  repo=$$(cd "$(ROOT)/$$s-form20" && pwd) || exit 1; task="$$repo/flow/form20/build_doc_"; tsv="$$task/review/f20_checks.tsv"; \
	  ls "$$task/output" 2>/dev/null | grep -qE -- '-(201[4-9]|20[2-9][0-9])\..*govdoc' || { echo "$$s: no Form 20 of 2014 or later read"; continue; }; \
	  if [ ! -f "$$tsv" ] || [ "$(TEMPLATE_SRC)/ecform20/checks.py" -nt "$$tsv" ] \
	     || [ -n "$$(find "$$task/output" -name '*.govdoc.json.zst' -newer "$$tsv" -print -quit)" ]; then \
	    echo "$$s: checking its Form 20s"; \
	    (cd "$$repo" && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$(TEMPLATE_SRC)" EC_STATS="$(EC_STATS)" \
	       $(CHECK_PY) -m ecform20.checks flow/form20/build_doc_) || exit 1; \
	  else echo "$$s: checks up to date"; fi; \
	done

update: acs checks publish

help:
	@sed -n '1,12p' makefile
