"""Protect a single draft while navigating the embedded annotation workspace."""
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from tools.test_workspace import TemporaryWorkspace
from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtWidgets
from src.desktop.training_editor import TrainingEditor
from src.desktop.widgets import image_pool

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class EmbeddedEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        temp = TemporaryWorkspace()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.project = Project.create(root / 'project.json')
        settings = PipelineSettings(target_size=64, overview_size=100)
        data = np.zeros((48, 126), np.uint8)
        data[12:30, 6:24] = data[14:33, 76:90] = 150
        SmartSlicer(settings=settings).slice(data, data, np.zeros_like(data), 'sample', root / 'tiles')
        self.dataset = dict(id='selected', name='sample', path=str(root / 'tiles'), source_id='source',
                            settings=settings.to_dict(), labels_dir=None, results_current=False)
        self.project.datasets.extend([self.dataset, dict(self.dataset, id='other')])
        self.project.save()
        self.records = service.tile_records(self.dataset)
        self.assertGreaterEqual(len(self.records), 2)

    def open_editor(self, language='ru'):
        set_language(language)
        host = QtWidgets.QWidget()
        host.resize(880, 510)
        host.setStyleSheet('QWidget{font-size:14px;} QToolButton{padding:5px 8px;border:1px solid #aaa;}')
        layout = QtWidgets.QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        entries = self.records + [dict(self.records[0], excluded=True, filename='skip.png')]
        editor = TrainingEditor(self.project, self.dataset, self.records[0], host, embedded=True, records=entries)
        layout.addWidget(editor)
        self.addCleanup(self.dispose, host, editor)
        host.show()
        self.wait_for_region(editor)
        return editor

    def wait_for_region(self, editor):
        until = time.monotonic() + 5
        while editor.session is None and time.monotonic() < until:
            QTest.qWait(10)
        self.assertIsNotNone(editor.session, editor.status.text())
        self.app.processEvents()

    def dispose(self, host, editor):
        editor.discard_pending_changes()
        editor.close()
        image_pool().waitForDone(5000)
        host.close()
        host.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def test_scoped_navigation_autosaves_and_restores_native_mask(self):
        e = self.open_editor()
        self.assertEqual(e.targets.count(), len(self.records))
        self.assertFalse(e.select_tile('skip.png'))
        ident = e.create_contour([(4, 3), (11, 3), (11, 16), (4, 16)])
        mask = e.session.objects[ident]['mask'].copy()
        first, second = [item['filename'] for item in self.records[:2]]
        changes = []
        e.tileChanged.connect(changes.append)
        with patch.object(e, 'save_annotations', return_value=None):
            self.assertFalse(e.select_tile(second))
        self.assertEqual(e.current_tile_name, first)
        self.assertTrue(e.select_tile(second))
        self.wait_for_region(e)
        self.assertNotIn(ident, e.session.objects)
        self.assertTrue(e.select_tile(first))
        self.wait_for_region(e)
        self.assertEqual(changes, [second, first])
        np.testing.assert_array_equal(e.session.objects[ident]['mask'], mask)

    def test_manual_and_deep_share_one_session_without_hidden_proposal_edits(self):
        e = self.open_editor()
        session = e.session
        self.assertIn('Ctrl+S', e.status.text())
        self.assertNotIn('SAM', e.status.text())
        self.assertTrue(e.set_annotation_mode('deep'))
        self.assertIn('SAM', e.status.text())
        e.status.setText('saved')
        self.assertTrue(e.set_annotation_mode('manual'))
        self.assertEqual(e.status.text(), 'saved')
        ident = e.create_contour([(4, 3), (11, 3), (11, 16), (4, 16)])
        self.assertTrue(e.set_annotation_mode('deep'))
        proposal = np.zeros(session.image.shape, bool)
        proposal[2:8, 2:8] = True
        session.set_proposals([proposal], dict(origin='model', profile='fixture', reviewed=False))
        e._restore_proposals()
        self.assertIsNotNone(e._proposal)
        self.assertTrue(e.set_annotation_mode('manual'))
        self.assertIsNone(e._proposal)
        e.gestures._apply_stroke('paint', [(16, 18)], 3, 20)
        self.assertTrue(session.objects[ident]['mask'][18, 16])
        self.assertTrue(e.set_annotation_mode('deep'))
        self.assertIs(e.session, session)
        np.testing.assert_array_equal(e._proposal, proposal)
        self.assertEqual(len(session.objects), 1)
        self.assertIsNone(e._job)

    def test_controls_fit_and_sam_automation_stays_inside_deep_learning(self):
        for language in ('ru', 'en', 'he'):
            with self.subTest(language=language):
                e = self.open_editor(language)
                self.assertFalse(e.isWindow())
                self.assertTrue(e.draw_button.isVisible())
                self.assertFalse(e.model_options.isVisible())
                self.assertFalse(e.sam_panel.isVisible())
                self.assertFalse(e.guide.tools['positive'].isVisible())
                self.assertFalse(e.tabs.isTabVisible(1))
                self.assertGreater(e.viewer.view.width(), e.tabs.width())
                self.assertGreater(e.viewer.view.height(), 230)
                e.tabs.setCurrentIndex(2)
                self.assertTrue(e.import_button.isVisible())
                self.assertTrue(e.set_annotation_mode('deep'))
                self.app.processEvents()
                self.assertTrue(e.model_options.isVisible())
                self.assertTrue(e.guide.tools['positive'].isVisible())
                self.assertTrue(e.tabs.isTabVisible(1))
                self.assertEqual(e.width(), 880)
                e.sam_mode.setCurrentIndex(e.sam_mode.findData('amg'))
                self.assertEqual(e.guide.task.currentData(), 'auto')
                self.assertFalse(e.guide.tools['positive'].isVisible())
                self.assertFalse(e.auto_preview.isVisible())
                self.assertFalse(e.clear_prompts_button.isVisible())
                self.assertTrue(e.sam_run.isVisible())
                e.sam_mode.setCurrentIndex(e.sam_mode.findData('interactive'))
                self.assertTrue(e.auto_preview.isVisible())
                self.assertTrue(e.clear_prompts_button.isVisible())
                self.assertTrue(e.set_annotation_mode('manual'))
                self.assertFalse(e.sam_panel.isVisible())
                for key in (QtCore.Qt.Key.Key_Escape, QtCore.Qt.Key.Key_Return):
                    QTest.keyClick(e, key)
                self.assertTrue(e.isVisible())

    def test_labels_follow_available_space_when_resizing_or_changing_scale(self):
        e = self.open_editor()
        host = e.parentWidget()
        host.resize(1560, 700)
        self.app.processEvents()
        style = QtCore.Qt.ToolButtonStyle
        for name in ('paint', 'erase'):
            self.assertEqual(e.guide.tools[name].toolButtonStyle(), style.ToolButtonTextBesideIcon)
        self.assertTrue(e.set_annotation_mode('deep'))
        host.resize(1050, 600)
        host.setStyleSheet('QWidget{font-size:20px;} QToolButton{padding:6px 10px;}')
        self.app.processEvents()
        self.assertEqual(e.guide.tools['box'].toolButtonStyle(), style.ToolButtonIconOnly)
        self.assertEqual(e.width(), 1050)
        self.assertGreaterEqual(e._draft_tools.width(), e._draft_tools.sizeHint().width())

    def test_unfinished_contour_and_write_tasks_prevent_transitions(self):
        e = self.open_editor()
        e.draw_button.click()
        self.assertFalse(e.set_annotation_mode('deep'))
        self.assertFalse(e.select_tile(self.records[1]['filename']))
        self.assertTrue(e.viewer.polygon.active)
        e.viewer.polygon.set_active(False)
        with patch.dict(e._tasks, {171: object()}):
            self.assertFalse(e.can_leave())
            e._region_reads.add(171)
            self.assertTrue(e.can_leave())
        requests = []
        e.published.connect(lambda: requests.append(e.request))
        e._publication_checked(0, ({'tile_name': 'fixture'}, []), '')
        self.assertEqual(requests, [('publish_training_annotations', {'tile_name': 'fixture'})])
        self.assertTrue(e.isVisible())
