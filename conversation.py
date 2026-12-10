"""Independent, wrapped conversation viewport for the full-screen terminal."""
from dataclasses import dataclass
from io import StringIO

from prompt_toolkit.application import get_app
from prompt_toolkit.layout.controls import UIControl, UIContent
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.utils import get_cwidth
from rich.console import Console
from rich.markdown import Markdown
from rich.text import Text
from terminal_ui import safe

MAX_CHARS=160_000
MAX_MESSAGES=400

@dataclass
class Message:
    ident: int
    role: str
    text: str

class Conversation(UIControl):
    """Scroll physical display lines, not a text-editing cursor.

    Cache layout by width; preserve the first visible message/line when new
    output arrives or the terminal is resized. No model-generated ANSI escapes
    or mouse handlers are interpreted.
    """
    def __init__(self,on_change=None):
        self.messages=[]
        self.next_id=0
        self.follow=True
        self.unread=0
        self.top=0
        self.width=0
        self.height=1
        self.lines=[]
        self.anchors=[]
        self.dirty=True
        self.on_change=on_change or (lambda:None)

    def is_focusable(self):
        return True

    @property
    def max_top(self):
        return max(0,len(self.lines)-max(1,self.height))

    def notify(self):
        self.on_change()
        get_app().invalidate()

    def append(self,text,role="system"):
        value=safe(text).strip()
        if not value:
            return
        if len(value)>MAX_CHARS:
            value="[Earlier part truncated]\n"+value[-MAX_CHARS:]
        self.messages.append(Message(self.next_id,role,value))
        self.next_id+=1
        total=sum(len(m.text) for m in self.messages)
        while len(self.messages)>1 and (total>MAX_CHARS or len(self.messages)>MAX_MESSAGES):
            total-=len(self.messages.pop(0).text)
        if not self.follow:
            self.unread+=1
        self.dirty=True
        self.notify()

    def clear(self):
        self.messages.clear()
        self.lines=[]
        self.anchors=[]
        self.top=0
        self.follow=True
        self.unread=0
        self.dirty=True
        self.notify()

    def _render_message(self,message,width):
        role=message.role
        # Rich handles Unicode cell widths, paragraphs, headings, code blocks,
        # lists and tables. Only static role colors and typography are passed on.
        console=Console(file=StringIO(),width=width,force_terminal=False,
                        color_system=None,highlight=False)
        labels={"user":("YOU","class:chat.user"),"answer":("TEXMATICA","class:chat.answer"),
                "summary":("RESULT","class:chat.result"),"warning":("NOTICE","class:chat.warning"),
                "error":("ERROR","class:chat.error"),"system":("","class:chat.system")}
        label,header=labels.get(role,labels["system"])
        rows=[]
        if label:
            rows.append([(header,label)])
        renderable=Markdown(message.text,hyperlinks=False) if role=="answer" else Text(message.text,overflow="fold")
        options=console.options.update(width=width)
        for segments in console.render_lines(renderable,options,pad=False):
            row=[]
            for segment in segments:
                if segment.control:
                    continue
                style=segment.style
                modifiers=[]
                if style:
                    if style.bold: modifiers.append("bold")
                    if style.italic: modifiers.append("italic")
                    if style.underline: modifiers.append("underline")
                base="class:chat."+role if role in labels else "class:chat.system"
                row.append((" ".join([base]+modifiers),safe(segment.text).replace("\n","")))
            rows.append(row or [("","")])
        rows.append([("","")])
        return rows

    def _layout(self,width):
        # Keep the logical message anchor even if physical wraps change.
        old_anchor=self.anchors[min(self.top,len(self.anchors)-1)] if self.anchors else None
        lines=[]; anchors=[]
        content_width=max(1,width-4)
        for message in self.messages:
            rendered=self._render_message(message,content_width)
            for index,row in enumerate(rendered):
                lines.append(row)
                anchors.append((message.ident,index))
        self.lines=lines
        self.anchors=anchors
        self.width=width
        self.dirty=False
        if not self.follow and old_anchor is not None:
            same=[i for i,(ident,_) in enumerate(anchors) if ident==old_anchor[0]]
            self.top=same[min(old_anchor[1],len(same)-1)] if same else 0

    def create_content(self,width,height):
        self.height=max(1,height)
        if self.dirty or width!=self.width:
            self._layout(width)
        if self.follow:
            self.top=self.max_top
            self.unread=0
        else:
            self.top=min(max(0,self.top),self.max_top)
        total=len(self.lines)
        thumb_size=max(1,round(self.height*self.height/max(total,self.height)))
        thumb_start=round(self.top/max(1,self.max_top)*max(0,self.height-thumb_size))
        show_bar=total>self.height and width>=5
        def line(y):
            index=self.top+y
            row=self.lines[index] if index<total else []
            fragments=[("","  ")]+row
            if show_bar:
                cells=sum(get_cwidth(text) for _,text in fragments)
                fragments.append((""," "*max(0,width-1-cells)))
                active=thumb_start<=y<thumb_start+thumb_size
                fragments.append(("class:chat.thumb" if active else "class:chat.track","▐" if active else "│"))
            return fragments
        # The control itself owns the viewport. The Window never scrolls an
        # editable cursor into view, and long wrapped lines are ordinary rows.
        return UIContent(get_line=line,line_count=self.height,show_cursor=False)

    def scroll(self,delta):
        self.top=max(0,min(self.top+delta,self.max_top))
        self.follow=self.top>=self.max_top
        if self.follow:
            self.unread=0
        self.notify()

    def page(self,direction):
        self.scroll(direction*max(1,self.height-2))

    def first(self):
        self.top=0
        self.follow=self.max_top==0
        self.notify()

    def latest(self):
        self.top=self.max_top
        self.follow=True
        self.unread=0
        self.notify()

    def mouse_handler(self,event):
        if event.event_type==MouseEventType.SCROLL_UP:
            self.scroll(-3)
            return None
        if event.event_type==MouseEventType.SCROLL_DOWN:
            self.scroll(3)
            return None
        if event.event_type==MouseEventType.MOUSE_UP:
            if self.width>=5 and event.position.x>=self.width-2 and self.max_top:
                self.top=round(max(0,min(event.position.y,self.height-1))/max(1,self.height-1)*self.max_top)
                self.follow=self.top>=self.max_top
                if self.follow: self.unread=0
            get_app().layout.focus(self)
            self.notify()
            return None
        return NotImplemented
