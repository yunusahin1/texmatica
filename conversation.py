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
from math_display import render_math_markdown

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
        self.render_cache={}
        self.selection_start=None
        self.selection_end=None
        self.dragging=False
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
        self.render_cache.clear()
        self.clear_selection()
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
        renderable=Markdown(render_math_markdown(message.text),hyperlinks=False) if role=="answer" else Text(message.text,overflow="fold")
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
        old_selection=[]
        for point in (self.selection_start,self.selection_end):
            if point is not None and point[0]<len(self.anchors):
                old_selection.append((self.anchors[point[0]],point[1]))
        if width!=self.width:
            self.clear_selection()
            self.render_cache.clear()
        lines=[]; anchors=[]
        content_width=max(1,width-4)
        # Reuse existing Markdown layouts at the current width. Only new
        # messages require typesetting, and evicted messages release memory.
        current_ids={message.ident for message in self.messages}
        self.render_cache={key:value for key,value in self.render_cache.items() if key in current_ids}
        for message in self.messages:
            rendered=self.render_cache.get(message.ident)
            if rendered is None:
                rendered=self._render_message(message,content_width)
                self.render_cache[message.ident]=rendered
            for index,row in enumerate(rendered):
                lines.append(row)
                anchors.append((message.ident,index))
        self.lines=lines
        self.anchors=anchors
        self.width=width
        self.dirty=False
        if len(old_selection)==2 and self.selection_start is not None:
            lookup={anchor:i for i,anchor in enumerate(anchors)}
            if all(anchor in lookup for anchor,_ in old_selection):
                self.selection_start=(lookup[old_selection[0][0]],old_selection[0][1])
                self.selection_end=(lookup[old_selection[1][0]],old_selection[1][1])
            else:
                self.clear_selection()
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
            fragments=[("","  ")]+self.highlight_row(index,row)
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

    def clear_selection(self):
        self.selection_start=None
        self.selection_end=None
        self.dragging=False

    def row_text(self,index):
        return "".join(text for _,text in self.lines[index]) if 0<=index<len(self.lines) else ""

    def point(self,x,y):
        row=max(0,min(self.top+y,len(self.lines)-1))
        text=self.row_text(row)
        target=max(0,x-2)
        cells=0
        for index,ch in enumerate(text):
            if cells+get_cwidth(ch)>target:
                return row,index
            cells+=get_cwidth(ch)
        return row,len(text)

    def selected_range(self):
        if self.selection_start is None or self.selection_end is None or self.selection_start==self.selection_end:
            return None
        return tuple(sorted((self.selection_start,self.selection_end)))

    def highlight_row(self,index,row):
        selection=self.selected_range()
        if not selection:
            return row
        (first,start),(last,end)=selection
        if not first<=index<=last:
            return row
        low=start if index==first else 0
        high=end if index==last else len(self.row_text(index))
        result=[]
        offset=0
        for style,text in row:
            left=max(0,min(len(text),low-offset))
            right=max(left,min(len(text),high-offset))
            if text[:left]:
                result.append((style,text[:left]))
            if text[left:right]:
                result.append((style+" class:chat.selection",text[left:right]))
            if text[right:]:
                result.append((style,text[right:]))
            offset+=len(text)
        return result

    def selected_text(self):
        selection=self.selected_range()
        if not selection:
            return ""
        (first,start),(last,end)=selection
        return "\n".join(self.row_text(i)[start if i==first else 0:end if i==last else None]
                         for i in range(first,last+1))

    def all_text(self):
        labels={"user":"You","answer":"TeXMatica","summary":"Result","warning":"Notice","error":"Error"}
        return "\n\n".join((labels[m.role]+":\n" if m.role in labels else "")+m.text for m in self.messages)

    def select_all(self):
        if self.lines:
            self.selection_start=(0,0)
            self.selection_end=(len(self.lines)-1,len(self.row_text(len(self.lines)-1)))
            self.notify()

    def mouse_handler(self,event):
        if event.event_type==MouseEventType.SCROLL_UP:
            self.scroll(-3)
            return None
        if event.event_type==MouseEventType.SCROLL_DOWN:
            self.scroll(3)
            return None
        scrollbar=self.width>=5 and event.position.x>=self.width-1 and self.max_top
        if event.event_type==MouseEventType.MOUSE_DOWN and not scrollbar and self.lines:
            self.selection_start=self.point(event.position.x,event.position.y)
            self.selection_end=self.selection_start
            self.dragging=True
            get_app().layout.focus(self)
            self.notify()
            return None
        if event.event_type==MouseEventType.MOUSE_MOVE and self.dragging:
            self.selection_end=self.point(event.position.x,event.position.y)
            self.notify()
            return None
        if event.event_type==MouseEventType.MOUSE_UP:
            if self.dragging:
                self.selection_end=self.point(event.position.x,event.position.y)
                self.dragging=False
            elif scrollbar:
                self.top=round(max(0,min(event.position.y,self.height-1))/max(1,self.height-1)*self.max_top)
                self.follow=self.top>=self.max_top
                if self.follow: self.unread=0
            get_app().layout.focus(self)
            self.notify()
            return None
        return NotImplemented
