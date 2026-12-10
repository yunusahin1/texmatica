"""Bounded, display-only Unicode math rendering for a character-cell terminal.

Unknown constructs stay readable as source; no TeX execution or evaluation.
The original conversation and generated documents are not changed.
"""
import re
from prompt_toolkit.utils import get_cwidth

SYMBOLS={
    "alpha":"α","beta":"β","gamma":"γ","delta":"δ","epsilon":"ε","varepsilon":"ε",
    "zeta":"ζ","eta":"η","theta":"θ","vartheta":"ϑ","iota":"ι","kappa":"κ","lambda":"λ",
    "mu":"μ","nu":"ν","xi":"ξ","pi":"π","varpi":"ϖ","rho":"ρ","varrho":"ϱ",
    "sigma":"σ","varsigma":"ς","tau":"τ","upsilon":"υ","phi":"φ","varphi":"ϕ",
    "chi":"χ","psi":"ψ","omega":"ω","Gamma":"Γ","Delta":"Δ","Theta":"Θ","Lambda":"Λ",
    "Xi":"Ξ","Pi":"Π","Sigma":"Σ","Upsilon":"Υ","Phi":"Φ","Psi":"Ψ","Omega":"Ω",
    "cdot":"·","times":"×","div":"÷","pm":"±","mp":"∓","le":"≤","leq":"≤",
    "ge":"≥","geq":"≥","ne":"≠","neq":"≠","approx":"≈","sim":"∼","simeq":"≃",
    "equiv":"≡","cong":"≅","propto":"∝","infty":"∞","partial":"∂","nabla":"∇",
    "forall":"∀","exists":"∃","nexists":"∄","in":"∈","notin":"∉","ni":"∋",
    "subset":"⊂","subseteq":"⊆","supset":"⊃","supseteq":"⊇","cup":"∪","cap":"∩",
    "emptyset":"∅","varnothing":"∅","setminus":"∖","land":"∧","lor":"∨","neg":"¬",
    "to":"→","rightarrow":"→","leftarrow":"←","leftrightarrow":"↔","mapsto":"↦",
    "Rightarrow":"⇒","Leftarrow":"⇐","Leftrightarrow":"⇔","implies":"⇒","iff":"⇔",
    "longrightarrow":"→","longleftrightarrow":"↔","sum":"∑","prod":"∏","int":"∫",
    "iint":"∬","iiint":"∭","oint":"∮","lim":"lim","log":"log","ln":"ln","exp":"exp",
    "sin":"sin","cos":"cos","tan":"tan","gcd":"gcd","lcm":"lcm","min":"min","max":"max",
    "sup":"sup","inf":"inf","det":"det","ker":"ker","dim":"dim","rank":"rank",
    "ldots":"…","cdots":"⋯","vdots":"⋮","ddots":"⋱","dots":"…","mid":"∣","nmid":"∤",
    "parallel":"∥","perp":"⊥","angle":"∠","circ":"∘","bullet":"•","star":"⋆",
    "langle":"⟨","rangle":"⟩","lfloor":"⌊","rfloor":"⌋","lceil":"⌈","rceil":"⌉",
    "lvert":"|","rvert":"|","lVert":"‖","rVert":"‖","vert":"|","Vert":"‖",
    "colon":":","prime":"′","dagger":"†","qed":"∎","Box":"□","square":"□",
    "quad":"  ","qquad":"    ","left":"","right":"","big":"","Big":"","bigl":"","bigr":"",
    "Bigl":"","Bigr":"","limits":"","nolimits":"","displaystyle":"","textstyle":"",
}
SUP=dict(zip("0123456789+-=()in", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿ"))
SUB=dict(zip("0123456789+-=()aeoxhklmnpstiruv", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜᵢᵣᵤᵥ"))
BLACKBOARD={"R":"ℝ","N":"ℕ","Z":"ℤ","Q":"ℚ","C":"ℂ","H":"ℍ","P":"ℙ","F":"𝔽"}
VULGAR={("1","2"):"½",("1","3"):"⅓",("2","3"):"⅔",("1","4"):"¼",("3","4"):"¾",
        ("1","5"):"⅕",("2","5"):"⅖",("3","5"):"⅗",("4","5"):"⅘",("1","6"):"⅙",("5","6"):"⅚",
        ("1","8"):"⅛",("3","8"):"⅜",("5","8"):"⅝",("7","8"):"⅞"}
COMMAND=re.compile(r"\\([A-Za-z]+|.)",re.S)
BLOCK_DELIMITERS={"matrix":("", ""),"pmatrix":("(",")"),"bmatrix":("[","]"),
                  "Bmatrix":("{","}"),"vmatrix":("│","│"),"Vmatrix":("‖","‖"),
                  "aligned":("", ""),"gathered":("", ""),"cases":("│","")}


def render_rows(source, name):
    rows=[re.split(r"(?<!\\)&", row) for row in re.split(r"\\\\",source.strip())]
    if not 1<=len(rows)<=12 or not 1<=len(rows[0])<=8 or any(len(row)!=len(rows[0]) for row in rows):
        return None
    cells=[[render_math(cell.strip()) for cell in row] for row in rows]
    widths=[max(map(get_cwidth,column)) for column in zip(*cells)]
    left,right=BLOCK_DELIMITERS[name]
    return "\n".join((left+" " if left else "")+
                     "  ".join(cell+" "*(width-get_cwidth(cell)) for cell,width in zip(row,widths))+
                     (" "+right if right else "") for row in cells)

def script(text,kind):
    table=SUP if kind=="^" else SUB
    if text and all(c in table for c in text):
        return "".join(table[c] for c in text)
    return kind+"("+text+")"

class Parser:
    def __init__(self,source):
        self.source=source
        self.pos=0

    def group(self,depth):
        s=self.source
        while self.pos<len(s) and s[self.pos].isspace():
            self.pos+=1
        if self.pos>=len(s):
            return ""
        if s[self.pos]=="{":
            self.pos+=1
            return self.parse(depth+1,stop=True)
        if s[self.pos]=="\\":
            return self.command(depth+1)
        ch=s[self.pos]
        self.pos+=1
        return ch

    def command(self,depth):
        s=self.source
        match=COMMAND.match(s,self.pos)
        if not match:
            self.pos+=1
            return "\\"
        self.pos=match.end()
        name=match.group(1)
        if name in SYMBOLS:
            return SYMBOLS[name]
        if name=="begin":
            match=re.match(r"\{([A-Za-z]+)\}",s[self.pos:])
            if match and match.group(1) in BLOCK_DELIMITERS:
                environment=match.group(1)
                begin=self.pos+match.end()
                closing=r"\end{"+environment+"}"
                end=s.find(closing,begin)
                if end>=0 and not re.search(r"\\(?:begin|end)\b",s[begin:end]):
                    rendered=render_rows(s[begin:end],environment)
                    if rendered is not None:
                        self.pos=end+len(closing)
                        return rendered
        if name in ("frac","dfrac","tfrac"):
            a,b=self.group(depth),self.group(depth)
            if not a or not b:
                return "\\"+name+"{"+a+"}{"+b+"}"
            return VULGAR.get((a,b)) or (a if len(a)==1 else "("+a+")")+"/"+(b if len(b)==1 else "("+b+")")
        if name=="sqrt":
            index=""
            if self.pos<len(s) and s[self.pos]=="[":
                end=s.find("]",self.pos+1)
                if end!=-1:
                    index=s[self.pos+1:end]
                    self.pos=end+1
            arg=self.group(depth)
            return ({"":"√","2":"√","3":"∛","4":"∜"}.get(index) or script(index,"^")+"√")+"("+arg+")"
        if name=="mathbb":
            arg=self.group(depth)
            return "".join(BLACKBOARD.get(c,c) for c in arg)
        if name in ("text","mathrm","mathbf","mathit","mathsf","mathtt","mathcal","operatorname","boldsymbol","mbox"):
            return self.group(depth)
        if name in ("overline","bar","hat","widehat","tilde","widetilde","vec"):
            arg=self.group(depth)
            mark={"overline":"̅","bar":"̅","hat":"̂","widehat":"̂","tilde":"̃","widetilde":"̃","vec":"⃗"}[name]
            return "".join(c+mark for c in arg) if len(arg)==1 else name+"("+arg+")"
        if name in (",",";",":"," "):
            return " "
        if name=="!":
            return ""
        if name in ("{","}","$","%","_","#","&","|"):
            return "‖" if name=="|" else name
        if name=="\\":
            return "\n"
        # Never guess an unsupported mathematical command.
        return "\\"+name

    def parse(self,depth=0,stop=False):
        if depth>24:
            raise ValueError("math nesting limit")
        s=self.source
        parts=[]
        while self.pos<len(s):
            ch=s[self.pos]
            if ch=="}" and stop:
                self.pos+=1
                return "".join(parts)
            if ch=="\\":
                parts.append(self.command(depth))
            elif ch=="{":
                self.pos+=1
                parts.append(self.parse(depth+1,stop=True))
            elif ch in "^_":
                self.pos+=1
                parts.append(script(self.group(depth),ch))
            else:
                self.pos+=1
                parts.append(ch)
        if stop:
            raise ValueError("unclosed group")
        return "".join(parts)

def render_math(source):
    if len(source)>4000:
        return source
    try:
        return Parser(source).parse()
    except (ValueError,RecursionError):
        return source

# Code blocks and inline code are intentionally protected. Bare LaTeX commands
# are handled only in math delimiters, not in prose/paths/source examples.
SPAN=re.compile(r"(?P<fence>" + chr(96)*3 + r"[\s\S]*?(?:" + chr(96)*3 + r"|\Z))|"
    r"(?P<code>" + chr(96) + r"[^\n" + chr(96) + r"]*" + chr(96) + r")|"
    r"(?P<display>(?<!\\)\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\])|"
    r"(?P<inline>(?<![\\$])\$(?!\$)[^\n$]+?(?<!\\)\$|\\\([^\n]+?\\\))")

def render_math_markdown(text):
    def replace(match):
        if match.lastgroup in ("fence","code"):
            return match.group()
        raw=match.group()
        if raw.startswith("$") and not raw.startswith("$$"):
            inner=raw[1:-1]
            # Avoid treating ordinary currency-like fragments as equations.
            if re.fullmatch(r"\d+(?:[.,]\d+)?\s*",inner):
                return raw
        else:
            inner=raw[2:-2]
        rendered=render_math(inner).strip()
        if not rendered or chr(96) in rendered:
            return raw
        # Inline code shields mathematical underscores/asterisks from Markdown.
        if match.lastgroup=="display":
            if "\n" in rendered:
                fence=chr(96)*3
                return "\n\n"+fence+"text\n"+rendered+"\n"+fence+"\n\n"
            return "\n\n"+chr(96)+rendered+chr(96)+"\n\n"
        return chr(96)+rendered.replace("\n"," ")+chr(96)
    return SPAN.sub(replace,text)
