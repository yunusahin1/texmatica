"""Developer-only live benchmark; proofs are not scored automatically."""
import argparse
import json
import os
import time
import tracemalloc
from datetime import datetime
from pathlib import Path

import requests
from main import Ollama, generate_document, atomic_write, GenerationError
from symbolic import verify_claim
from texcheck import available, compile_source, CompileError

CASES = Path(__file__).with_name("cases.json")

def read_cases():
    return json.loads(CASES.read_text(encoding="utf-8"))

def model_snapshot(ai):
    """Ollama's loaded model size/VRAM, not a peak-memory measurement."""
    try:
        response = requests.get(ai.url.rsplit("/", 1)[0]+"/ps", timeout=(3,5))
        response.raise_for_status()
        data = response.json()
        return [{k:m[k] for k in ("name","model","digest","size","size_vram","context_length") if k in m}
                for m in data.get("models",[]) if isinstance(m,dict)
                and (m.get("name")==ai.model or m.get("model")==ai.model)]
    except (requests.RequestException,ValueError,AttributeError,TypeError):
        return []

def evaluate_case(ai, case, directory):
    ai.metrics.clear()
    tracemalloc.start()
    started=time.perf_counter()
    result={"id":case["id"],"domain":case["domain"],"reference":case["reference"],
            "rubric":case["rubric"],"manual_scores":{criterion:None for criterion in case["rubric"]},
            "reference_checks_passed":all(verify_claim(c) for c in case["checks"]),
            "reference_check_count":len(case["checks"]),"correctness":"requires independent manual review",
            "scope_coverage":"requires independent manual review",
            "notation_consistency":"requires independent manual review"}
    try:
        path=generate_document(ai,case["request"],directory)
        result["generation_seconds"]=round(time.perf_counter()-started,3)
        source=path.read_text(encoding="utf-8")
        result.update(status="generated",document=str(path),source_characters=len(source),
                      unit_count=source.count("% tutorial-end-unit"),
                      source_warning_count=sum(line.startswith(("% Units ","% LaTeX validation:"))
                                               for line in source.splitlines()))
        if available():
            try:
                outcome=compile_source(source)
                result["compile_status"]="passed" if outcome["ok"] else "failed"
                result["compile_log_tail"]=outcome["log"][-3000:]
            except CompileError as exc:
                result["compile_status"]="unavailable"
                result["compile_error"]=str(exc)
        else:
            result["compile_status"]="not run: local Docker image unavailable"
    except (GenerationError,OSError,ValueError) as exc:
        result.update(status="failed",error=str(exc))
    finally:
        _,peak=tracemalloc.get_traced_memory()
        tracemalloc.stop()
        result["elapsed_seconds"]=round(time.perf_counter()-started,3)
        result["python_traced_peak_bytes"]=peak
        result["ollama_loaded_model_snapshot"]=model_snapshot(ai)
        result["model_calls"]=len(ai.metrics)
        for key in ("prompt_eval_count","eval_count","total_duration","load_duration"):
            values=[m[key] for m in ai.metrics if key in m]
            result[key]=sum(values) if values else None
        result["max_reported_prompt_tokens"]=max((m["prompt_eval_count"] for m in ai.metrics if "prompt_eval_count" in m),default=None)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case",action="append",help="Repeat to select cases; default all.")
    parser.add_argument("--model",default=os.getenv("TEXMATICA_MODEL",os.getenv("TUTORIAL_MODEL","gemma4:latest")))
    parser.add_argument("--host",default=os.getenv("OLLAMA_HOST","http://localhost:11434"))
    parser.add_argument("--out",type=Path,default=Path("benchmark-results"))
    args=parser.parse_args()
    cases=read_cases()
    if args.case:
        unknown=set(args.case)-{c["id"] for c in cases}
        if unknown:
            parser.error("Unknown case: "+", ".join(sorted(unknown)))
        cases=[c for c in cases if c["id"] in args.case]
    run=args.out/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run.mkdir(parents=True)
    ai=Ollama(args.model,args.host)
    report={"model":args.model,"context_limit":ai.context,"output_token_limit":ai.tokens,
            "started":datetime.now().astimezone().isoformat(),"results":[]}
    for case in cases:
        print("Benchmark: "+case["id"],flush=True)
        report["results"].append(evaluate_case(ai,case,run/case["id"]))
        atomic_write(run/"report.json",json.dumps(report,ensure_ascii=False,indent=2))
    report["summary"]={"generated":sum(r["status"]=="generated" for r in report["results"]),
                       "compile_passed":sum(r.get("compile_status")=="passed" for r in report["results"]),
                       "cases":len(cases)}
    atomic_write(run/"report.json",json.dumps(report,ensure_ascii=False,indent=2))
    print("Report: "+str(run/"report.json"))
    return 0 if all(r["status"]=="generated" and r.get("compile_status")!="failed" for r in report["results"]) else 1

if __name__=="__main__":
    raise SystemExit(main())
