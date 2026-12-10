import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from main import app
from mathdocs import (
    GenerationError, Ollama, assemble, clean_body, escape_text,
    generate_document, validate_plan,
)

PLAN = {"title": "Linear algebra & proofs", "kind": "book",
        "sections": [{"title": "Vector spaces", "scope": "Definitions"},
                     {"title": "Bases", "scope": "Proofs"}]}

def fake_ai():
    ai = Mock(model="gemma4:latest", context=16384, tokens=8192)
    ai.generate.side_effect = [json.dumps(PLAN), r"Let $V$ be a vector space.",
                               r"\begin{proof} Trivial. \end{proof}"]
    return ai

def test_book_assembly():
    result = assemble(PLAN, [r"$x^2$", "Proof."])
    assert r"\documentclass[11pt,a4paper]{book}" in result
    assert r"\chapter{Vector spaces}" in result
    assert r"\title{Linear algebra \& proofs}" in result
    assert result.count(r"\end{document}") == 1
    assert escape_text("a_b%") == r"a\_b\%"

def test_clean_body():
    fence = chr(96) * 3
    assert clean_body(fence + "latex\n$x$\n" + fence) == "$x$"
    with pytest.raises(GenerationError):
        clean_body(r"\documentclass{article}")
    with pytest.raises(GenerationError):
        clean_body(r"\input{secret}")

def test_bad_plan():
    with pytest.raises(GenerationError):
        validate_plan({"title": "x", "kind": "book", "sections": ["bad"]}, "auto", 4)

def test_generation_and_resume(tmp_path):
    ai = fake_ai()
    output = tmp_path / "book"
    path = generate_document(ai, "request", output, "auto", 4, "graduate", "English")
    assert path.is_file()
    assert (output / "sections" / "002.tex").is_file()
    assert ai.generate.call_count == 3
    ai.generate.reset_mock()
    generate_document(ai, "request", output, "auto", 4, "graduate", "English", resume=True)
    ai.generate.assert_not_called()
    with pytest.raises(GenerationError):
        generate_document(ai, "changed", output, "auto", 4, "graduate", "English", resume=True)

def test_ollama_payload(monkeypatch):
    response = Mock()
    response.json.return_value = {"response": "answer", "thinking": "private",
                                  "done": True, "done_reason": "stop"}
    post = Mock(return_value=response)
    monkeypatch.setattr("mathdocs.requests.post", post)
    client = Ollama("gemma4:12b", "localhost:11434")
    assert client.generate("prompt", {"type": "object"}) == "answer"
    assert post.call_args.kwargs["json"]["model"] == "gemma4:12b"
    assert post.call_args.kwargs["json"]["format"] == {"type": "object"}
    response.json.return_value["done_reason"] = "length"
    with pytest.raises(GenerationError):
        client.generate("prompt")

def test_cli_help_and_empty_request():
    runner = CliRunner()
    result = runner.invoke(app, ["create", "--help"])
    assert result.exit_code == 0
    assert runner.invoke(app, ["create"]).exit_code == 1
