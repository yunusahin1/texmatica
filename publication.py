"""Deterministic publication layouts for self-contained mathematical LaTeX."""
import re
from retrieval import user_request
from project_context import project_style

STYLES=("classic","lecture","compact")

def choose_style(request,plan):
    # Explicit user preference wins, then local project default, then automatic layout.
    text=user_request(request)
    match=re.search(r"\b(?:publication\s+)?style\s*[:=]\s*(classic|lecture|compact)\b",text,re.I)
    if match:
        return match.group(1).lower()
    preferred=project_style(request)
    if preferred:
        return preferred
    if plan.get("kind") in ("homework","worksheet") or 0<plan.get("target_pages",0)<=2:
        return "compact"
    if plan.get("kind") in ("notes","book"):
        return "lecture"
    return "classic"

def style_preamble(preamble,plan):
    style=plan.get("publication_style") or choose_style("",plan)
    if style not in STYLES:
        raise ValueError("Unknown publication style.")
    short=0<plan.get("target_pages",0)<=4 and plan.get("kind")!="book"
    book=plan.get("kind")=="book"
    margins={"classic":"margin=1in","lecture":"margin=1in","compact":"top=22mm,bottom=22mm,left=22mm,right=22mm"}
    preamble=preamble.replace(r"\usepackage[margin=1in]{geometry}",r"\usepackage["+margins[style]+r"]{geometry}")
    preamble=preamble.replace(r"\usepackage[hidelinks]{hyperref}",r"""\usepackage{xcolor}
\usepackage{microtype}
\definecolor{TMAccent}{HTML}{"""+("244B63" if style=="lecture" else "303030")+r"""}
\usepackage[hidelinks]{hyperref}
\hypersetup{bookmarksnumbered=true}
\setlength{\emergencystretch}{1.5em}
\setlength{\parindent}{0pt}
\setlist{itemsep=0.2em,topsep=0.35em,parsep=0pt}
\allowdisplaybreaks[1]
""")
    if style=="lecture":
        preamble=preamble.replace(r"\newtheorem{theorem}",r"""\newtheoremstyle{tmplain}{7pt}{7pt}{\itshape}{}{\bfseries\color{TMAccent}}{.}{0.5em}{}
\newtheoremstyle{tmdefinition}{7pt}{7pt}{\normalfont}{}{\bfseries\color{TMAccent}}{.}{0.5em}{}
\theoremstyle{tmplain}
\newtheorem{theorem}""",1).replace(r"\theoremstyle{definition}",r"\theoremstyle{tmdefinition}")
    if short:
        # There is no numbered outer section in short documents. Avoid 0.1.
        preamble=preamble.replace(r"{Theorem}[section]",r"{Theorem}")
    if style=="compact" and not book:
        preamble+=r"""
\setlength{\parskip}{0.25em}
\makeatletter
\renewcommand{\maketitle}{%
  \begin{center}
    {\Large\bfseries\@title\par}
    \ifx\@author\@empty\else\vspace{0.35em}{\normalsize\@author\par}\fi
    \ifx\@date\@empty\else{\small\@date\par}\fi
  \end{center}\vspace{0.4em}}
\makeatother
"""
    if book:
        preamble+="\n"+r"\pagestyle{headings}"+"\n"
    return preamble

def diagram_preamble(bodies):
    """Load graphics packages only when the generated body needs them."""
    body="\n".join(bodies)
    if re.search(r"\\(?:begin\s*\{(?:axis|semilogxaxis|semilogyaxis|loglogaxis)\}|addplot3?\b)",body):
        return r"""
\usepackage{tikz}
\usetikzlibrary{arrows.meta,positioning,calc,patterns}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}
"""
    if re.search(r"\\(?:begin\s*\{tikzpicture\}|tikz\b)",body):
        return r"""
\usepackage{tikz}
\usetikzlibrary{arrows.meta,positioning,calc,patterns}
"""
    return ""

def bibliography_preamble(bodies):
    if re.search(r"\\(?:citep|citet)\*?\b","\n".join(bodies)):
        return r"\usepackage[numbers,sort&compress]{natbib}"+"\n"
    return ""

def external_diagram_command(body):
    """Block common external plot sources; sandbox remains the security boundary."""
    return bool(re.search(r"\\(?:tikzexternalize|tikzsetnextfilename|pgfplotstableread|pgfplotstabletypeset|pgfplotsinvokeforeach|pgfplotsexternalize)\b",body)
        or re.search(r"\\addplot3?\b[^;]*(?:\bfile\s*\{|\b(?:shell|gnuplot)\b|\btable\b)",body,re.S))

def layout_notices(log):
    overfull=[float(value) for value in re.findall(r"Overfull \\hbox \(([0-9]+(?:\.[0-9]+)?)pt too wide\)",log)]
    if overfull and max(overfull)>15:
        return [f"PDF created, but TeX reported a horizontal overflow of up to {max(overfull):.1f} pt. Inspect wide equations or tables."]
    return []
