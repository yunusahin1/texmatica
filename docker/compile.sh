#!/bin/sh
set -eu
cat > document.tex
pdflatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex
pdflatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error document.tex
