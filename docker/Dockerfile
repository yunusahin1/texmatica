FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-extra texlive-pictures texlive-fonts-recommended texlive-luatex lmodern fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*
COPY docker/compile.sh /usr/local/bin/tutorial-compile
RUN chmod 0555 /usr/local/bin/tutorial-compile
ENV HOME=/tmp TEXMFVAR=/tmp/texmf-var TEXMFCONFIG=/tmp/texmf-config openin_any=p openout_any=p
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["/usr/local/bin/tutorial-compile"]
