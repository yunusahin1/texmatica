"""Document effort policy. No extra model call is needed to select a mode."""
import re
from contextlib import contextmanager
from contextvars import ContextVar
from retrieval import user_request

MODES=("auto","fast","standard","deep","long")
POLICY_VERSION=1
PREFERENCE=ContextVar("texmatica_effort_preference",default="auto")
ACTIVE=ContextVar("texmatica_active_effort",default="standard")

DESCRIPTIONS={
    "auto":"Choose effort from the current request and document plan.",
    "fast":"One writing pass; structural, exact arithmetic and compiler checks remain.",
    "standard":"Writing plus an independent model review pass.",
    "deep":"Writing plus two model review passes, including a proof-focused pass.",
    "long":"Focused units, compact recent context, grounded ledger and consistency audits.",
}

def resolve_mode(request,plan=None,*,revision=False):
    preference=PREFERENCE.get()
    if preference!="auto":
        return preference
    text=user_request(request).casefold()
    plan=plan or {}
    pages=plan.get("target_pages",0)
    # Explicitly difficult or long requests outrank low-complexity signals.
    if not revision and (plan.get("kind")=="book" or pages>=8 or
            re.search(r"\b(textbook|book|monograph|thesis|dissertation|long.form)\b",text)):
        return "long"
    if (re.search(r"\b(rigorous|nontrivial|difficult|advanced|research.level|counterexample|proof gap|prove|disprove)\b",text)
            or re.search(r"\b(verify|check|repair|correct|complete)\b.{0,40}\bproof\b",text)):
        return "deep"
    # Never infer fast from page count alone: a one-page proof can be hard.
    simple=re.search(r"\b(brief|simple|quick|short)\s+(?:definition|overview|summary|explanation|note)\b|\b(formula sheet|cheat sheet|glossary)\b",text)
    risky=re.search(r"\b(proof|prove|theorem|derive|derivation|solve|homework|exercise|integral|equation|conjecture)\b",text)
    multi=sum(max(1,len(s.get("subsections",[]))) for s in plan.get("sections",[]))>1
    if simple and not risky and not revision and not multi and plan.get("kind") not in ("homework","book"):
        return "fast"
    return "standard"

@contextmanager
def preference_scope(mode):
    if mode not in MODES:
        raise ValueError("Unknown generation mode.")
    token=PREFERENCE.set(mode)
    try:
        yield
    finally:
        PREFERENCE.reset(token)

@contextmanager
def active_scope(mode):
    if mode not in MODES[1:]:
        raise ValueError("Unknown active generation mode.")
    token=ACTIVE.set(mode)
    try:
        yield
    finally:
        ACTIVE.reset(token)

def guidance(mode):
    return {
        "fast":"Write a concise, complete answer in one pass. Check your own calculations, domains and assumptions before returning.",
        "standard":"Prioritize complete mathematical reasoning with no unnecessary repetition.",
        "deep":"Give explicit hypotheses, justify every nontrivial inference, consider counterexamples and distinguish proved claims from conjectures.",
        "long":"Keep this unit focused and self-contained within its scope. Use the shared notation and relevant ledger; avoid repeating earlier material.",
    }[mode]
