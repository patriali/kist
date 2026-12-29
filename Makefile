PYTHON ?= python3
DEV_PYTHON ?= .venv/bin/python
PREFIX ?= /usr/local
DESTDIR ?=
VERSION := $(shell sed -n 's/^VERSION: Final = "\(.*\)"/\1/p' src/kist/constants.py)
bindir = $(DESTDIR)$(PREFIX)/bin
datadir = $(DESTDIR)$(PREFIX)/share
SOURCES := $(shell find src/kist -name "*.py") packaging/zipapp_main.py LICENSE

.PHONY: all check install uninstall dist deb rpm clean

all: dist/kist.pyz

dist/kist.pyz: $(SOURCES)
	$(PYTHON) packaging/build_zipapp.py $@

install: dist/kist.pyz
	install -Dm755 dist/kist.pyz $(bindir)/kist
	install -Dm644 man/kist.1 $(datadir)/man/man1/kist.1
	install -Dm644 completions/kist.bash $(datadir)/bash-completion/completions/kist
	install -Dm644 completions/_kist $(datadir)/zsh/site-functions/_kist
	install -Dm644 completions/kist.fish $(datadir)/fish/vendor_completions.d/kist.fish
	install -Dm644 README.md $(datadir)/doc/kist/README.md
	install -Dm644 LICENSE $(datadir)/doc/kist/LICENSE
	install -d $(datadir)/doc/kist/docs
	install -m644 docs/*.md $(datadir)/doc/kist/docs

uninstall:
	rm -f $(bindir)/kist $(datadir)/man/man1/kist.1
	rm -f $(datadir)/bash-completion/completions/kist $(datadir)/zsh/site-functions/_kist
	rm -f $(datadir)/fish/vendor_completions.d/kist.fish
	rm -f $(datadir)/doc/kist/README.md
	rm -rf $(datadir)/doc/kist/docs
	rm -f $(datadir)/doc/kist/LICENSE

# Source archive of the committed files, for PKGBUILD and rpm.
dist:
	mkdir -p dist
	git archive --prefix=kist-$(VERSION)/ -o dist/kist-$(VERSION).tar.gz HEAD

deb: dist/kist.pyz
	sh packaging/build-deb.sh $(VERSION)

rpm: dist
	rpmbuild -bb --define "_topdir $(CURDIR)/dist/rpm" --define "_sourcedir $(CURDIR)/dist" packaging/kist.spec

# Needs a virtual environment with: pip install -e ".[dev]"
check:
	$(DEV_PYTHON) -m ruff check .
	$(DEV_PYTHON) -m ruff format --check .
	$(DEV_PYTHON) -m mypy
	$(DEV_PYTHON) -m mypy --python-version 3.10 src/kist tests
	$(DEV_PYTHON) -m pytest -q -n auto

clean:
	rm -rf dist/kist.pyz dist/deb dist/rpm
