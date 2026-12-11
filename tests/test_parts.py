import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from midicontroller.ui.parts import PartPedals


class PartPedalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_the_lit_block_follows_the_part(self) -> None:
        pads = PartPedals()
        self.assertEqual(pads.part, 1)
        pads.set_part(3)
        self.assertEqual(pads.part, 3)
        pads.set_part(9)
        self.assertEqual(pads.part, 1)

    def test_a_click_on_the_middle_block_chooses_part_two(self) -> None:
        pads = PartPedals()
        chosen: list[int] = []
        pads.chosen.connect(chosen.append)
        local = QPointF(56, 12)
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            local,
            pads.mapToGlobal(local.toPoint()),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        pads.mousePressEvent(event)
        self.assertEqual(chosen, [2])


if __name__ == "__main__":
    unittest.main()
