"""Desktop contracts exercised by import cleanup and exception chaining."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src import classic_settings
from src.desktop import classic_io, mask_edit_recovery
from src.desktop.mask_measurement_ui import _MeasurementTable
from src.desktop.object_review import _GalleryModel
from src.desktop.project import Project
from src.desktop.qt import QtCore
from src.desktop.roi_results import _Rows


class DesktopContractTests(unittest.TestCase):
    def test_classic_dialog_uses_the_shared_crop_limit(self):
        self.assertEqual(classic_io.MAX_CROP_SIDE, classic_settings.MAX_CROP_SIDE)

    def test_flat_models_count_roots_and_reject_children(self):
        masks = _MeasurementTable(None)
        masks.replace([{}], ['Area'])
        rois = _Rows(None)
        rois.replace([dict(name='one', area_px2=4)])
        gallery = QtCore.QObject()
        gallery.visible_rows = [{}]
        for model, columns in ((masks, 5), (rois, 2), (_GalleryModel(gallery), None)):
            with self.subTest(model=type(model).__name__):
                root = QtCore.QModelIndex()
                self.assertEqual(model.rowCount(), 1)
                self.assertEqual(model.rowCount(root), 1)
                child = model.index(0, 0)
                self.assertTrue(child.isValid())
                self.assertEqual(model.rowCount(child), 0)
                if columns is not None:
                    self.assertEqual(model.columnCount(), columns)
                    self.assertEqual(model.columnCount(root), columns)
                    self.assertEqual(model.columnCount(child), 0)

    def test_failed_mask_rollback_preserves_original_cause_and_journal(self):
        recovery = mask_edit_recovery
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = Project.create(root / 'project.json')
            base = root / 'tiles'
            base.mkdir()
            (base / recovery.ACTIVE_EDITS_FILE).write_bytes(b'{}')
            project.datasets.append(dict(id='dataset', name='synthetic', path=str(base)))
            project.save()
            plan = dict(version='version', signature={}, parent_signature='measurement',
                        affected=[1], removed_valid=1, removed_mask=1)
            publication = OSError('failed publication')
            rollback = OSError('failed restoration')
            with (patch.object(recovery, '_plan', return_value=plan),
                  patch.object(recovery, 'tile_edit_signature', return_value=plan['signature']),
                  patch.object(recovery, '_atomic_bytes', side_effect=[publication, rollback, None]),
                  self.assertRaises(RuntimeError) as caught):
                recovery.recover_tile_eraser(project, 'dataset', 1)
            self.assertIs(caught.exception.__cause__, publication)
            journal, = (root / 'backups').glob('*/recovery.json')
            record = json.loads(journal.read_bytes())
            self.assertEqual(record['stage'], 'rollback_failed')
            self.assertEqual(record['rollback_errors'], [str(rollback)])
