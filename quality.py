"""Grounded homework coverage, bibliographic checks and localized LaTeX labels."""
import json
import re

class QualityError(ValueError):
    pass

TASK_SCHEMA = {"type":"object","required":["tasks"],"properties":{"tasks":{
    "type":"array","maxItems":40,"items":{"type":"string"}}}}

def homework_coverage(ai, request, bodies):
    """Model-assisted completeness check; evidence must exist in the supplied text.

    A matching excerpt is not proof that a solution is correct or complete.
    """
    raw = json.loads(ai.generate(
        "Extract every distinct mathematical question or requested task, including subparts, "
        "as exact contiguous excerpts from the user's request. Do not solve or invent tasks. "
        "Return at most 40 tasks.\nREQUEST:\n" + request, TASK_SCHEMA, phase="Identifying homework tasks"))
    tasks = raw.get("tasks") if isinstance(raw,dict) else None
    if (not isinstance(tasks,list) or not 1 <= len(tasks) <= 40
            or any(not isinstance(t,str) or not t.strip() or len(t)>1000 or t not in request for t in tasks)):
        raise QualityError("Invalid or empty homework-task extraction.")
    tasks = list(dict.fromkeys(tasks))
    missing = set(range(len(tasks)))
    for index,body in enumerate(bodies):
        if not missing:
            break
        if len(body)>12000:
            raise QualityError("Coverage audit encountered an oversized mathematical unit.")
        ids=sorted(missing)
        schema={"type":"object","required":["covered"],"properties":{"covered":{
            "type":"array","maxItems":len(ids),"items":{"type":"object",
            "required":["id","evidence"],"properties":{"id":{"type":"integer","enum":ids},
                                                        "evidence":{"type":"string"}}}}}}
        raw=json.loads(ai.generate(
            "Identify tasks substantially answered by this unit. Restating a problem, "
            "mentioning it, or promising to solve it does NOT count. Return each covered task's "
            "ID with an exact contiguous excerpt of the actual answer. Do not invent evidence. "
            "Be conservative about multi-part or incomplete answers.\nTASKS:\n" +
            json.dumps([{"id":i,"task":tasks[i]} for i in ids],ensure_ascii=False) +
            "\nUNIT:\n"+body,schema))
        covered=raw.get("covered") if isinstance(raw,dict) else None
        if not isinstance(covered,list) or len(covered)>len(ids):
            raise QualityError("Invalid homework coverage response.")
        accepted=set()
        for item in covered:
            if not isinstance(item,dict):
                raise QualityError("Invalid coverage record.")
            i=item.get("id")
            e=item.get("evidence")
            if type(i) is not int or i not in ids or not isinstance(e,str) or not e.strip() or e not in body:
                raise QualityError("Ungrounded homework coverage evidence.")
            accepted.add(i)
        missing-=accepted
    return [{"units":[],"message":"Possibly unanswered or incomplete requested task: "+tasks[i]}
            for i in sorted(missing)]

def unresolved_obligations(entries):
    return [{"units":[e["unit"]],"message":"Explicit unresolved proof obligation: "+e["evidence"]}
            for e in entries if e["kind"]=="obligation"]

def bibliography_issues(source):
    # Lexical checks only: no external retrieval or claim that an entry is real.
    visible=re.sub(r"\\.|%[^\r\n]*",lambda m:"" if m.group().startswith("%") else m.group(),source)
    keys=re.findall(r"\\bibitem\s*(?:\[[^\]\r\n]*\]\s*)?\{([^{}]+)\}",visible)
    citations=re.findall(r"\\(?:cite|citep|citet|autocite|parencite|textcite)\*?\s*(?:\[[^\]\r\n]*\]\s*){0,2}\{([^{}]+)\}",visible)
    referenced={k.strip() for group in citations for k in group.split(",") if k.strip()}
    issues=[]
    environments=len(re.findall(r"\\begin\s*\{thebibliography\}",visible))
    if environments>1:
        issues.append({"units":[],"message":"Multiple bibliography environments: consolidate supplied references at the end."})
    if re.search(r"\\(?:autocite|parencite|textcite)\b",visible):
        issues.append({"units":[],"message":"Unsupported bibliography citation style; use cite, citep or citet for a standalone document."})
    duplicate=sorted({k for k in keys if keys.count(k)>1})
    if duplicate:
        issues.append({"units":[],"message":"Duplicate bibliography keys: "+", ".join(duplicate)})
    missing=sorted(referenced-set(keys))
    if missing:
        issues.append({"units":[],"message":"Unresolved citation keys: "+", ".join(missing)})
    if keys:
        issues.append({"units":[],"message":"Bibliographic entries have not been independently authenticated; check them against original sources."})
    return issues

# Environment names stay stable. Only display labels change.
LABELS={
    "tr":("Teorem","Lemma","Önerme","Sonuç","Tanım","Örnek","Alıştırma","Not","Çözüm","İspat","İçindekiler","Bölüm","Kaynakça"),
    "de":("Satz","Lemma","Proposition","Korollar","Definition","Beispiel","Aufgabe","Bemerkung","Lösung","Beweis","Inhaltsverzeichnis","Kapitel","Literatur"),
    "fr":("Théorème","Lemme","Proposition","Corollaire","Définition","Exemple","Exercice","Remarque","Solution","Démonstration","Table des matières","Chapitre","Bibliographie"),
    "es":("Teorema","Lema","Proposición","Corolario","Definición","Ejemplo","Ejercicio","Observación","Solución","Demostración","Índice","Capítulo","Bibliografía"),
    "pt":("Teorema","Lema","Proposição","Corolário","Definição","Exemplo","Exercício","Observação","Solução","Demonstração","Sumário","Capítulo","Bibliografia"),
    "ru":("Теорема","Лемма","Предложение","Следствие","Определение","Пример","Упражнение","Замечание","Решение","Доказательство","Содержание","Глава","Литература"),
    "el":("Θεώρημα","Λήμμα","Πρόταση","Πόρισμα","Ορισμός","Παράδειγμα","Άσκηση","Παρατήρηση","Λύση","Απόδειξη","Περιεχόμενα","Κεφάλαιο","Βιβλιογραφία"),
}
ENGLISH=("Theorem","Lemma","Proposition","Corollary","Definition","Example","Exercise","Remark","Solution")
def localized_preamble(preamble, language, book):
    lang=language.lower().split("-")[0]
    labels=LABELS.get(lang)
    if not labels:
        return preamble
    for original,translated in zip(ENGLISH,labels):
        preamble=preamble.replace("{"+original+"}","{"+translated+"}")
        if original=="Solution":
            preamble=preamble.replace("{Solution.}","{"+translated+".}")
    commands={"proofname":labels[9],"contentsname":labels[10]}
    commands.update({"chaptername":labels[11],"bibname":labels[12]} if book else {"refname":labels[12]})
    return preamble+"\n"+"\n".join(r"\renewcommand{\%s}{%s}"%(key,value) for key,value in commands.items())+"\n"
