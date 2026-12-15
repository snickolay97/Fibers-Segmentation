"""Destination protection uses inert bytes. No model is loaded or fitted."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.desktop.model_evaluation_ui import ModelEvaluationPage
from src.desktop.project import Project
from src.desktop.qt import QtWidgets


class ModelFileCopyTests(unittest.TestCase):
    def test_copy_preserves_existing_file_and_refuses_another_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            owner = Project.create(root / 'owner' / 'project.json')
            other = Project.create(root / 'other' / 'project.json')
            source = root / 'inert.bin'
            source.write_bytes(b'example')
            page = SimpleNamespace(window=SimpleNamespace(project=owner), _model_artifact=lambda: source,
                                   current_result_path=None, models=Mock(), status=Mock())
            target = root / 'copy.joblib'
            target.write_bytes(b'preserve')
            foreign = Path(other.workspace) / 'copy.joblib'
            fresh = Path(owner.workspace) / 'copy.joblib'
            with patch('src.desktop.model_evaluation_ui.model_alias', return_value='sample'), \
                    patch.object(QtWidgets.QMessageBox, 'warning') as warning:
                for path in [target, foreign, fresh]:
                    with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
                        ModelEvaluationPage.export_selected_model(page)
                self.assertEqual(target.read_bytes(), b'preserve')
                self.assertFalse(foreign.exists())
                self.assertEqual(fresh.read_bytes(), source.read_bytes())
                self.assertEqual(warning.call_count, 2)
