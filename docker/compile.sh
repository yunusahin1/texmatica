#!/bin/sh
set -eu
cat > document.tex
lualatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex
lualatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex
