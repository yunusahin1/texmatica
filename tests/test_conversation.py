import unittest
from unittest.mock import patch
from prompt_toolkit.mouse_events import MouseEvent, MouseEventType, MouseButton, MouseModifier
from prompt_toolkit.data_structures import Point
from conversation import Conversation

def render(chat,width=60,height=10):
    content=chat.create_content(width,height)
    return "\n".join("".join(t[1] for t in content.get_line(i)) for i in range(content.line_count))

class ConversationTests(unittest.TestCase):
    def populated(self):
        chat=Conversation()
        for i in range(40):
            chat.append(f"Message {i:02d}: "+("mathematical details "*6),"answer")
        render(chat)
        return chat

    def test_scroll_does_not_snap_back_on_append(self):
        chat=self.populated()
        self.assertTrue(chat.follow)
        self.assertEqual(chat.top,chat.max_top)
        chat.page(-1)
        before=chat.top
        anchor=chat.anchors[before]
        chat.append("New output","summary")
        render(chat)
        self.assertEqual(chat.top,before)
        self.assertEqual(chat.anchors[chat.top],anchor)
        self.assertEqual(chat.unread,1)
        self.assertFalse(chat.follow)
        chat.latest()
        self.assertEqual(chat.top,chat.max_top)
        self.assertEqual(chat.unread,0)

    def test_mouse_wheel_and_resize(self):
        chat=self.populated()
        before=chat.top
        event=MouseEvent(Point(3,3),MouseEventType.SCROLL_UP,MouseButton.NONE,frozenset())
        chat.mouse_handler(event)
        self.assertEqual(chat.top,before-3)
        anchor=chat.anchors[chat.top]
        render(chat,42,12)
        self.assertEqual(chat.anchors[chat.top][0],anchor[0])
        self.assertFalse(chat.follow)
        chat.first()
        self.assertEqual(chat.top,0)

    def test_wrapping_roles_markdown_and_clear(self):
        chat=Conversation()
        chat.append("Please write a proof.","user")
        chat.append("## Definition\n\n**A group** is a set.\n\n- Associativity","answer")
        display=render(chat,70,18)
        for text in ("YOU","TEXMATICA","Definition","A group","Associativity"):
            self.assertIn(text,display)
        self.assertNotIn("**A group**",display)
        chat.clear()
        self.assertEqual(chat.messages,[])
        self.assertTrue(chat.follow)
        self.assertEqual(chat.top,0)

    def test_append_reuses_existing_markdown_layout(self):
        chat=self.populated()
        with patch.object(chat,"_render_message",wraps=chat._render_message) as render_message:
            chat.append("One new answer","answer")
            render(chat)
            self.assertEqual(render_message.call_count,1)
            render(chat,42,12)
            self.assertEqual(render_message.call_count,1+len(chat.messages))
        chat.clear()
        self.assertEqual(chat.render_cache,{})

    def test_long_wrapped_line_scrolls(self):
        chat=Conversation()
        chat.append("word "*400,"user")
        render(chat,28,8)
        self.assertGreater(chat.max_top,10)
        chat.page(-1)
        self.assertFalse(chat.follow)
        self.assertLess(chat.top,chat.max_top)

if __name__=="__main__":
    unittest.main()
