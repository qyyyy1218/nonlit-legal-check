import unittest
from unittest.mock import patch
from lztcore import display

class DisplayTests(unittest.TestCase):
    def test_native_layout_at_standard_and_high_dpi(self):
        for factor in (1,1.25,1.5,2):
            self.assertEqual(display.layout_scale(96*factor,3840,2160),factor)
        self.assertLess(display.layout_scale(144,1366,768),1.5)

    def test_dp_font_and_geometry(self):
        class Window:
            def winfo_screenwidth(self):return 2560
            def winfo_screenheight(self):return 1440
            def minsize(self,w,h):self.minimum=(w,h)
        w=Window()
        with patch.object(display,"_scale",1.5):
            self.assertEqual(display.dp((12,8)),(18,12))
            self.assertEqual(display.font("Microsoft YaHei UI",14),("Microsoft YaHei UI",-21))
            self.assertEqual(display.geometry(w,1280,800),"1920x1200")
            display.minsize(w,950,680)
            self.assertEqual(w.minimum,(1425,1020))
