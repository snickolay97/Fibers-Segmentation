"""The localized model guide mirrors the tasks and opens their detailed instructions."""

import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.model_catalog import TASKS
from src.desktop.i18n import get_language, set_language, tr

try:
    from src.desktop.qt import QtWidgets
except ImportError:
    QtWidgets = None
else:
    from src.desktop.help import help_text
    from src.desktop.help_center import HelpCenter
    from src.desktop.model_workspace import InstanceComparison


@unittest.skipIf(QtWidgets is None, 'Qt binding is not installed')
class ModelsHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_guide_describes_each_task_and_links_to_its_instructions(self):
        self.addCleanup(set_language, get_language())
        guide = HelpCenter(language='en')
        self.addCleanup(self.app.processEvents)
        self.addCleanup(guide.deleteLater)
        self.addCleanup(guide.close)
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language):
                set_language(language)
                reports = InstanceComparison()
                self.addCleanup(reports.deleteLater)
                self.addCleanup(reports.close)
                key = reports.add_button.property('helpKey')
                self.assertEqual(key, 'models_workspace')
                self.assertEqual(reports.add_button.toolTip(), help_text(key, language))
                guide.retranslate(language)
                guide.search.setText('Mask2Former')
                self.assertIn(('topic', 'models_workspace'), guide._nav_items)
                guide.open_topic(key)
                html = guide.browser.toHtml()
                text = guide.browser.toPlainText()
                for task in TASKS:
                    self.assertIn(tr(task.title, language), text)
                    if task.help_key != 'models_workspace':
                        self.assertIn(f'href="topic:{task.help_key}"', html)
                for term in ('YOLO11s-seg', 'Mask R-CNN', 'Mask2Former', 'metrics.json', 'result.json'):
                    self.assertIn(term, text)
                self.assertIn(reports.add_button.text(), text)
                self.assertIn(reports.clear_button.text(), text)
                guide.search.clear()
