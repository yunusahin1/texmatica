# Tutorial CLI

Ask for any mathematics document, get a LaTeX file. Uses local Gemma 4 through Ollama.

## Install

Install Python 3.9+ and Ollama, then run:

    git clone https://github.com/yunusahin1/tutorial-cli.git
    cd tutorial-cli
    python -m pip install .

Download the model:

    ollama pull gemma4

Start Ollama if it is not already running:

    ollama serve

## Use

    tutorial

Enter your request when prompted. Generation starts immediately after you submit it.

Or pass the request directly:

    tutorial "Write a rigorous textbook on real analysis with proofs and exercises."
    tutorial "Solve the integral of x sin(x) step by step."
    tutorial "Write an article about the spectral theorem."
    tutorial "Create graduate-level probability lecture notes in Turkish."

For multiline requests, use standard input:

    tutorial < homework.txt

You can also run python main.py instead of tutorial.

The program decides the document type, language, level and structure automatically.
It plans the document, writes the sections and saves one standalone .tex file
in documents/. No other output files are generated. Review the mathematics and
LaTeX before use; the model can make mistakes. Open the .tex file in your
preferred LaTeX editor or Overleaf to compile it.

The default model is gemma4:latest. To use another locally installed Gemma 4
variant, set the TUTORIAL_MODEL environment variable. OLLAMA_HOST can override
the default local Ollama address.

## Development

    python -m pip install -e .
    python -m unittest discover -s tests
