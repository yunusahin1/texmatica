"""Ollama metadata, bounded context configuration and measured telemetry."""
import re

MIN_CONTEXT=2048
MAX_CONTEXT=131072

def positive_int(value):
    return value if type(value) is int and value>0 else None

def model_metadata(data):
    if not isinstance(data,dict):
        raise ValueError("Unexpected Ollama model metadata.")
    caps=data.get("capabilities")
    caps=sorted({c for c in caps if isinstance(c,str) and len(c)<=64}) if isinstance(caps,list) else []
    info=data.get("model_info")
    info=info if isinstance(info,dict) else {}
    arch=info.get("general.architecture")
    exact=positive_int(info.get(str(arch)+".context_length")) if isinstance(arch,str) else None
    # Prefer the architecture-specific text context length. Avoid selecting a
    # vision encoder's unrelated context limit from multimodal metadata.
    details=data.get("details")
    details=details if isinstance(details,dict) else {}
    return {"capabilities":caps,"context_length":exact,
            "family":details.get("family"),"parameters":details.get("parameter_size"),
            "quantization":details.get("quantization_level"),
            "remote":bool(data.get("remote_host") or data.get("remote_model"))}

def effective_context(configured,metadata):
    limit=positive_int(metadata.get("context_length")) if isinstance(metadata,dict) else None
    return min(configured,limit) if limit else configured

def validate_context(value):
    if isinstance(value,str) and re.fullmatch(r"[0-9]{1,6}",value):
        value=int(value)
    if type(value) is not int or not MIN_CONTEXT<=value<=MAX_CONTEXT:
        raise ValueError(f"Context must be between {MIN_CONTEXT:,} and {MAX_CONTEXT:,} tokens.")
    return value

def estimate_prompt_tokens(byte_count,samples):
    """Use measured tokenizer costs once several comparable prompts have run."""
    if len(samples)<3:
        return (byte_count+1)//2
    high_ratio=max(tokens/size for size,tokens in samples)
    return max((byte_count+2)//3, int(byte_count*high_ratio*1.25)+128)

def reviewer_name(ai):
    value=getattr(ai,"reviewer",None)
    return value if isinstance(value,str) and value else None

def review_generate(ai,prompt,*,phase):
    reviewer=reviewer_name(ai)
    if reviewer and reviewer!=ai.model:
        return ai.generate(prompt,phase=phase,model=reviewer)
    return ai.generate(prompt,phase=phase)

def generation_metrics(data,model,context):
    record={"model":model,"context_limit":context}
    for key in ("prompt_eval_count","eval_count","total_duration","load_duration",
                "eval_duration","prompt_eval_duration"):
        value=data.get(key)
        if type(value) is int and value>=0:
            record[key]=value
    return record

def telemetry(record):
    """Only measured API data. Context usage is relative to requested num_ctx."""
    count=record.get("eval_count")
    elapsed=positive_int(record.get("eval_duration"))
    prompt=record.get("prompt_eval_count")
    limit=positive_int(record.get("context_limit"))
    rate=count*1e9/elapsed if type(count) is int and count>=0 and elapsed else None
    return {"model":record.get("model"),"tokens_per_second":rate,
            "prompt_tokens":prompt if type(prompt) is int and prompt>=0 else None,
            "context_limit":limit}

def metric_line(data):
    parts=[]
    if data.get("tokens_per_second") is not None:
        parts.append(f"{data['tokens_per_second']:.1f} tok/s")
    if data.get("prompt_tokens") is not None and data.get("context_limit"):
        parts.append(f"prompt {data['prompt_tokens']:,}/{data['context_limit']:,} ctx")
    return " · ".join(parts)

def loaded_models(data):
    if not isinstance(data,dict) or not isinstance(data.get("models"),list):
        raise ValueError("Unexpected Ollama running-model response.")
    rows=[]
    for item in data["models"]:
        if not isinstance(item,dict):
            continue
        name=item.get("name") or item.get("model")
        if not isinstance(name,str):
            continue
        row={"name":name}
        for key in ("size","size_vram","context_length"):
            value=item.get(key)
            if type(value) is int and value>=0:
                row[key]=value
        rows.append(row)
    return rows

def model_report(ai,name):
    info=ai.inspect_model(name)
    parts=["Model: "+name,"Capabilities: "+(", ".join(info["capabilities"]) or "not reported")]
    if info.get("parameters"):
        parts.append("Parameters: "+str(info["parameters"]))
    if info.get("quantization"):
        parts.append("Quantization: "+str(info["quantization"]))
    if info.get("context_length"):
        parts.append(f"Reported model context: {info['context_length']:,} tokens")
    else:
        parts.append("Reported model context: unknown")
    parts.append(f"Configured context: {ai.context:,} tokens")
    parts.append(f"Effective requested context: {effective_context(ai.context,info):,} tokens")
    if info.get("remote"):
        parts.append("Remote-backed model; local-only generation is not supported.")
    return "\n".join(parts)

def stats_report(ai):
    lines=["Model runtime statistics","Author: "+ai.model,
           "Reviewer: "+(reviewer_name(ai) or "same as author")]
    if ai.metrics:
        last=ai.metrics[-1]
        line=metric_line(telemetry(last))
        lines.append("Last generation ("+last.get("model",ai.model)+"): "+(line or "metrics not reported"))
    else:
        lines.append("No completed generation metrics yet.")
    rows=ai.running_models()
    lines.append("Currently loaded models (Ollama snapshot):")
    if not rows:
        lines.append("  None")
    for row in rows:
        items=[]
        if "size" in row:
            items.append(f"loaded {row['size']/1e9:.2f} GB")
        if "size_vram" in row:
            items.append(f"VRAM {row['size_vram']/1e9:.2f} GB")
        if row.get("context_length"):
            items.append(f"context {row['context_length']:,}")
        lines.append("  "+row["name"]+(" · "+ " · ".join(items) if items else ""))
    lines.append("Loaded size is not free RAM/VRAM or peak memory.")
    return "\n".join(lines)
