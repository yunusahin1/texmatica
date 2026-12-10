#!/bin/sh
set -eu
cat > document.tex
lualatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex >&2
lualatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex >&2
test -s document.pdf
cat document.pdf
