import unittest
from unittest.mock import patch, Mock
from prompt_toolkit.mouse_events import MouseEvent, MouseEventType, MouseButton
from prompt_toolkit.data_structures import Point
from math_display import render_math, render_math_markdown
from conversation import Conversation
from system_clipboard import copy_text

class MathDisplayTests(unittest.TestCase):
    def test_matrix_and_aligned_display_keep_rows(self):
        display=render_math_markdown(r"\[\begin{bmatrix}1&2\\3&4\end{bmatrix}\]")
        self.assertIn("[ 1  2 ]\n[ 3  4 ]",display)
        aligned=render_math_markdown(r"\[\begin{aligned}x &= 2\\y &= 3\end{aligned}\]")
        self.assertIn("x  = 2\ny  = 3",aligned)

    def test_math_symbols_and_scripts(self):
        self.assertEqual(render_math(r"a_i a_j+1=r_{ij}^2"),"aᵢ a_(j)+1=r_(ij)²")
        self.assertEqual(render_math(r"\frac{1}{2}+\sqrt{x^2}\leq\infty"),"½+√(x²)≤∞")
        self.assertEqual(render_math(r"\forall x\in\mathbb{R}"),"∀ x∈ℝ")
        self.assertEqual(render_math(r"\frac{x+1}{y-1}"),"(x+1)/(y-1)")
    def test_math_markdown_and_code(self):
        text=render_math_markdown(r"Let $x^2+\alpha$ and \(\beta\)."+"\n"+chr(96)+r"$\alpha$"+chr(96))
        self.assertIn("x²+α",text)
        self.assertIn("β",text)
        self.assertIn(chr(96)+r"$\alpha$"+chr(96),text)
        self.assertEqual(render_math(r"\unknown"),r"\unknown")
    def test_rendered_conversation_and_original(self):
        chat=Conversation()
        chat.append(r"**Proof.** $\alpha^2+\beta^2$","answer")
        content=chat.create_content(70,8)
        displayed="\n".join("".join(t[1] for t in content.get_line(i)) for i in range(content.line_count))
        self.assertIn("α²+β²",displayed)
        self.assertIn(r"$\alpha^2+\beta^2$",chat.all_text())

class SelectionTests(unittest.TestCase):
    def test_select_drag_and_copy(self):
        chat=Conversation()
        chat.append("hello world","system")
        chat.create_content(40,8)
        with patch("conversation.get_app") as app:
            chat.mouse_handler(MouseEvent(Point(2,0),MouseEventType.MOUSE_DOWN,MouseButton.LEFT,frozenset()))
            chat.mouse_handler(MouseEvent(Point(7,0),MouseEventType.MOUSE_MOVE,MouseButton.LEFT,frozenset()))
            chat.mouse_handler(MouseEvent(Point(7,0),MouseEventType.MOUSE_UP,MouseButton.LEFT,frozenset()))
        self.assertEqual(chat.selected_text(),"hello")
        self.assertTrue(any("chat.selection" in s for s,t in chat.highlight_row(0,chat.lines[0])))
        chat.select_all()
        self.assertIn("hello world",chat.selected_text())
        chat.clear_selection()
        self.assertEqual(chat.selected_text(),"")
    @patch("system_clipboard.sys.platform","linux")
    @patch.dict("os.environ",{"WSL_DISTRO_NAME":"Ubuntu"},clear=True)
    @patch("system_clipboard.shutil.which",return_value="/mnt/c/Windows/System32/clip.exe")
    @patch("system_clipboard.subprocess.run",return_value=Mock(returncode=0))
    def test_wsl_unicode_clipboard(self,run,which):
        self.assertTrue(copy_text("α² ≥ 0"))
        self.assertEqual(run.call_args.kwargs["input"].decode("utf-16"),"α² ≥ 0")
        self.assertNotIn("shell",run.call_args.kwargs)
    @patch("system_clipboard.shutil.which",return_value=None)
    def test_clipboard_unavailable(self,which):
        self.assertFalse(copy_text("math"))

if __name__=="__main__":
    unittest.main()
