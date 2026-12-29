PYTHON ?= python3
DEV_PYTHON ?= .venv/bin/python
PREFIX ?= /usr/local
DESTDIR ?=
VERSION := $(shell sed -n 's/^VERSION: Final = "\(.*\)"/\1/p' src/pdbackup/constants.py)
bindir = $(DESTDIR)$(PREFIX)/bin
datadir = $(DESTDIR)$(PREFIX)/share
SOURCES := $(shell find src/pdbackup -name "*.py") packaging/zipapp_main.py LICENSE

.PHONY: all check install uninstall dist deb rpm clean

all: dist/pdbackup.pyz

dist/pdbackup.pyz: $(SOURCES)
	$(PYTHON) packaging/build_zipapp.py $@

install: dist/pdbackup.pyz
	install -Dm755 dist/pdbackup.pyz $(bindir)/pdbackup
	install -Dm644 man/pdbackup.1 $(datadir)/man/man1/pdbackup.1
	install -Dm644 completions/pdbackup.bash $(datadir)/bash-completion/completions/pdbackup
	install -Dm644 completions/_pdbackup $(datadir)/zsh/site-functions/_pdbackup
	install -Dm644 completions/pdbackup.fish $(datadir)/fish/vendor_completions.d/pdbackup.fish
	install -Dm644 README.md $(datadir)/doc/pdbackup/README.md
	install -Dm644 LICENSE $(datadir)/doc/pdbackup/LICENSE
	install -d $(datadir)/doc/pdbackup/docs
	install -m644 docs/*.md $(datadir)/doc/pdbackup/docs

uninstall:
	rm -f $(bindir)/pdbackup $(datadir)/man/man1/pdbackup.1
	rm -f $(datadir)/bash-completion/completions/pdbackup $(datadir)/zsh/site-functions/_pdbackup
	rm -f $(datadir)/fish/vendor_completions.d/pdbackup.fish
	rm -f $(datadir)/doc/pdbackup/README.md
	rm -rf $(datadir)/doc/pdbackup/docs
	rm -f $(datadir)/doc/pdbackup/LICENSE

# Source archive of the committed files, for PKGBUILD and rpm.
dist:
	mkdir -p dist
	git archive --prefix=pdbackup-$(VERSION)/ -o dist/pdbackup-$(VERSION).tar.gz HEAD

deb: dist/pdbackup.pyz
	sh packaging/build-deb.sh $(VERSION)

rpm: dist
	rpmbuild -bb --define "_topdir $(CURDIR)/dist/rpm" --define "_sourcedir $(CURDIR)/dist" packaging/pdbackup.spec

# Needs a virtual environment with: pip install -e ".[dev]"
check:
	$(DEV_PYTHON) -m ruff check .
	$(DEV_PYTHON) -m ruff format --check .
	$(DEV_PYTHON) -m mypy
	$(DEV_PYTHON) -m mypy --python-version 3.10 src/pdbackup tests
	$(DEV_PYTHON) -m pytest -q -n auto

clean:
	rm -rf dist/pdbackup.pyz dist/deb dist/rpm
