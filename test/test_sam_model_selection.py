"""Select installed model files explicitly without inference or network access."""
import os
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import tr
from src.desktop.project import Project
from src.desktop.qt import QtCore, QtWidgets
from src.desktop.sam_backend import OFFICIAL_WEIGHTS, SAM3_REQUIRED_FILES, installed_model_files
from src.desktop.service import add_sources
from src.desktop.training_editor import TrainingEditor


class InstalledModelTests(unittest.TestCase):
    def test_packaged_upgrade_checks_legacy_weights_last_and_only_for_its_own_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / 'packages' / 'new' / 'app'
            workspace = root / 'Study'
            legacy = root / 'app' / '.sam-models' / OFFICIAL_WEIGHTS['vit_b']['filename']
            legacy.parent.mkdir(parents=True)
            legacy.write_bytes(b'old weights')
            with patch.dict(os.environ, SOLODATA_PILOT_LAUNCHER=str(root / 'SoLoData.exe')):
                self.assertIsNone(installed_model_files('vit_b', workspace, application_root=root / 'Other'))
                selected = installed_model_files('vit_b', workspace, application_root=app)
                self.assertIsNotNone(selected)
                self.assertEqual(Path(selected['checkpoint']), legacy.resolve())
                current = app / '.sam-models' / legacy.name
                current.parent.mkdir(parents=True)
                current.write_bytes(b'new weights')
                selected = installed_model_files('vit_b', workspace, application_root=app)
                self.assertEqual(Path(selected['checkpoint']), current.resolve())
                self.assertEqual(legacy.read_bytes(), b'old weights')

    def test_project_weights_take_priority_and_decoder_stays_with_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace, application = root / 'Study', root / 'Application'
            project_models, application_models = workspace / 'models' / 'sam', application / '.sam-models'
            project_models.mkdir(parents=True)
            application_models.mkdir(parents=True)
            checkpoint_name = OFFICIAL_WEIGHTS['vit_b_lm']['filename']
            decoder_name = OFFICIAL_WEIGHTS['vit_b_lm_decoder']['filename']
            (project_models / checkpoint_name).write_bytes(b'project weights fixture')
            (application_models / checkpoint_name).write_bytes(b'application weights fixture')
            (application_models / decoder_name).write_bytes(b'application decoder fixture')
            selected = installed_model_files('vit_b_lm', workspace, application_root=application)
            self.assertEqual(Path(selected['checkpoint']), (project_models / checkpoint_name).resolve())
            self.assertIsNone(selected['decoder'])
            (project_models / decoder_name).write_bytes(b'project decoder fixture')
            selected = installed_model_files('vit_b_lm', workspace, application_root=application)
            self.assertEqual(Path(selected['decoder']), (project_models / decoder_name).resolve())

    def test_application_fallback_and_missing_model_have_no_write_or_download(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            weights = root / 'Application' / '.sam-models'
            weights.mkdir(parents=True)
            checkpoint = weights / OFFICIAL_WEIGHTS['vit_b']['filename']
            checkpoint.write_bytes(b'local fixture')
            with patch('src.desktop.sam_backend.download_official', side_effect=AssertionError('network')):
                selected = installed_model_files('vit_b', root / 'Study', application_root=weights.parent)
                self.assertEqual(Path(selected['checkpoint']), checkpoint.resolve())
                self.assertIsNone(installed_model_files('sam2.1_hiera_small', root / 'Study', application_root=weights.parent))
            self.assertFalse((root / 'Study').exists())
            self.assertEqual(checkpoint.read_bytes(), b'local fixture')


class InstalledModelUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='model_selection_')
        self.addCleanup(temporary.cleanup)
        self.project = Project.create(Path(temporary.name) / 'project.json')
        self.editor = TrainingEditor(self.project)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.editor.close()
        self.editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.editor, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def reopen(self, **options):
        self.dispose()
        self.editor = TrainingEditor(self.project, **options)

    def test_annotate_can_select_installed_weights_and_automatic_mode(self):
        profile = 'vit_b_lm'
        folder = Path(self.project.workspace) / 'models' / 'sam'
        folder.mkdir(parents=True)
        for key in (profile, 'vit_b_lm_decoder'):
            (folder / OFFICIAL_WEIGHTS[key]['filename']).write_bytes(b'local selection fixture')
        index = next(i for i in range(self.editor.sam_profile.count())
                     if self.editor.sam_profile.itemData(i)[1] == profile)
        self.editor.sam_profile.setCurrentIndex(index)
        self.assertEqual(self.editor.tabs.tabText(self.editor.tabs.currentIndex()), tr('Annotate'))
        self.assertTrue(self.editor.use_installed_weights.isVisibleTo(self.editor))
        self.assertTrue(self.editor.sam_mode.isVisibleTo(self.editor))
        self.editor.use_installed_weights.click()
        self.editor.sam_mode.setCurrentIndex(self.editor.sam_mode.findData('ais'))
        self.assertEqual(self.editor.sam_mode.currentData(), 'ais')
        self.assertTrue(self.editor.sam_run.isVisibleTo(self.editor))
        self.editor.sam_mode.setCurrentIndex(self.editor.sam_mode.findData('amg'))
        self.assertEqual(self.editor.tools.currentData(), 'select')
        self.assertTrue(self.editor.sam_run.isVisibleTo(self.editor))
        index = next(i for i in range(self.editor.sam_profile.count())
                     if self.editor.sam_profile.itemData(i)[1] == 'efficient_sam_vitt')
        self.editor.sam_profile.setCurrentIndex(index)
        self.assertEqual(self.editor.sam_mode.currentData(), 'interactive')
        self.assertFalse(self.editor.sam_run.isVisibleTo(self.editor))

    def test_editor_can_open_on_the_requested_source_and_dataset_tab(self):
        root = Path(self.project.workspace)
        for filename in ('first.tif', 'second.tif'):
            tifffile.imwrite(root / filename, np.zeros((8, 12), np.uint8))
        _, source = add_sources(self.project, [root / 'first.tif', root / 'second.tif'])
        editor = TrainingEditor(self.project, source_id=source['id'], initial_tab='dataset')
        try:
            self.assertEqual(editor.targets.currentData(), {'kind': 'source', 'id': source['id']})
            self.assertEqual(editor.targets.currentText(), '2. second.tif')
            self.assertEqual(editor.tabs.tabText(editor.tabs.currentIndex()), tr('Dataset'))
        finally:
            editor.close()
            editor.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(editor, QtCore.QEvent.Type.DeferredDelete)

    def test_each_profile_selects_matching_files_only_after_explicit_action(self):
        folder = Path(self.project.workspace) / 'models' / 'sam'
        folder.mkdir(parents=True)
        for profile, record in OFFICIAL_WEIGHTS.items():
            checkpoint = folder / record['filename']
            if profile == 'sam3':
                checkpoint.mkdir()
                for name in SAM3_REQUIRED_FILES:
                    (checkpoint / name).write_bytes(b'snapshot selection fixture')
            else:
                checkpoint.write_bytes(b'file selection fixture; not model weights')
        self.reopen()
        before = Path(self.project.path).read_bytes()
        with (patch('src.desktop.sam_backend.SamJob', side_effect=AssertionError('inference')),
              patch('src.desktop.sam_backend.download_official', side_effect=AssertionError('network'))):
            for index in range(self.editor.sam_profile.count()):
                self.editor.sam_checkpoint.setText('my-custom-checkpoint.pt')
                self.editor.sam_profile.setCurrentIndex(index)
                self.assertEqual(self.editor.sam_checkpoint.text(), 'my-custom-checkpoint.pt')
                token = self.editor._token
                self.editor.use_installed_weights.click()
                profile = self.editor.sam_profile.currentData()[1]
                self.assertEqual(Path(self.editor.sam_checkpoint.text()), (folder / OFFICIAL_WEIGHTS[profile]['filename']).resolve())
                self.assertGreater(self.editor._token, token)
                if profile == 'vit_b_lm':
                    self.assertEqual(Path(self.editor.sam_decoder.text()), (folder / OFFICIAL_WEIGHTS['vit_b_lm_decoder']['filename']).resolve())
                    self.assertGreaterEqual(self.editor.sam_mode.findData('ais'), 0)
                else:
                    self.assertEqual(self.editor.sam_decoder.text(), '')
                    self.assertEqual(self.editor.sam_mode.findData('ais'), -1)
        self.assertEqual(Path(self.project.path).read_bytes(), before)
        self.assertFalse((folder.parent / 'sam_settings.json').exists())

    def test_missing_installed_model_keeps_custom_selection(self):
        self.editor.sam_checkpoint.setText('existing-custom-weights.pt')
        self.editor.sam_decoder.setText('existing-decoder.pt')
        with patch('src.desktop.sam_backend.installed_model_files', return_value=None):
            self.editor.use_installed_weights.click()
        self.assertEqual(self.editor.sam_checkpoint.text(), 'existing-custom-weights.pt')
        self.assertEqual(self.editor.sam_decoder.text(), 'existing-decoder.pt')
        self.assertTrue(self.editor.status.text())

    def test_gpu_selection_is_explicit_and_does_not_start_inference(self):
        self.assertEqual(self.editor.device.currentText(), 'cpu')
        self.editor.sam_checkpoint.setText('custom-large.pt')
        index = next(i for i in range(self.editor.sam_profile.count())
                     if self.editor.sam_profile.itemData(i)[1] == 'sam2.1_hiera_large')
        self.editor.sam_profile.setCurrentIndex(index)
        before = Path(self.project.path).read_bytes()
        with (patch('src.desktop.sam_backend.installed_worker_python', return_value='gpu/python.exe') as runtime,
              patch('src.desktop.sam_backend.SamJob', side_effect=AssertionError('inference'))):
            token = self.editor._token
            self.editor.use_gpu_environment.click()
            runtime.assert_called_once_with('cuda', profile='sam2.1_hiera_large')
            self.assertEqual(self.editor.sam_python.text(), 'gpu/python.exe')
            self.assertEqual(self.editor.device.currentText(), 'cuda')
            self.assertEqual(self.editor.sam_checkpoint.text(), 'custom-large.pt')
            self.assertEqual(self.editor._sam_model().profile, 'sam2.1_hiera_large')
            self.assertGreater(self.editor._token, token)
        self.assertEqual(Path(self.project.path).read_bytes(), before)
        self.assertFalse((Path(self.project.workspace) / 'models' / 'sam_settings.json').exists())

    def test_missing_gpu_environment_keeps_user_selection(self):
        self.editor.sam_python.setText('custom/python.exe')
        token = self.editor._token
        with patch('src.desktop.sam_backend.installed_worker_python', return_value=None):
            self.editor.use_gpu_environment.click()
        self.assertEqual(self.editor.sam_python.text(), 'custom/python.exe')
        self.assertEqual(self.editor.device.currentText(), 'cpu')
        self.assertEqual(self.editor._token, token)
        self.assertTrue(self.editor.status.text())

    def test_packaged_upgrade_restores_current_worker_without_rewriting_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / 'packages' / 'new' / 'app'
            prefs = self.editor._sam_settings_path()
            prefs.parent.mkdir(exist_ok=True)
            with (patch.dict(os.environ, SOLODATA_PILOT_LAUNCHER=str(root / 'SoLoData.exe')),
                  patch('src.desktop.sam_backend.__file__', str(app / 'src/desktop/sam_backend.py'))):
                for device, env in (('cpu', '.sam-env'), ('cuda', '.sam-gpu-env')):
                    previous = root / 'app' / env / 'python.exe'
                    previous.parent.mkdir(parents=True)
                    previous.touch()
                    current = app / env / 'python.exe'
                    current.parent.mkdir(parents=True)
                    current.touch()
                    older = root / 'packages' / 'older' / 'app' / env / 'python.exe'
                    external = root / 'external' / 'app' / env / 'python.exe'
                    for saved, expected in ((previous, current), (older, current), (external, external)):
                        with self.subTest(device=device, saved=saved):
                            prefs.write_text(json.dumps(dict(python=str(saved), device=device)), encoding='utf-8')
                            original = prefs.read_bytes()
                            self.reopen()
                            self.assertEqual(self.editor.device.currentText(), device)
                            self.assertEqual(self.editor.sam_python.text(), str(expected))
                            self.assertEqual(prefs.read_bytes(), original)

    def test_packaged_upgrade_without_cuda_never_uses_old_gpu_or_falls_back_to_cpu(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / 'packages' / 'new' / 'app'
            cpu = app / '.sam-env' / 'python.exe'
            cpu.parent.mkdir(parents=True)
            cpu.touch()
            previous = root / 'app' / '.sam-gpu-env' / 'python.exe'
            previous.parent.mkdir(parents=True)
            previous.touch()
            with (patch.dict(os.environ, SOLODATA_PILOT_LAUNCHER=str(root / 'SoLoData.exe')),
                  patch('src.desktop.sam_backend.__file__', str(app / 'src/desktop/sam_backend.py'))):
                self.editor._restore_settings(dict(python=str(previous), device='cuda'))
                self.assertEqual(self.editor.device.currentText(), 'cuda')
                self.assertEqual(self.editor.sam_python.text(), '')

    def test_sam3_uses_dedicated_runtime_folder_picker_and_setup_help(self):
        bundle = Path(self.project.workspace) / 'models' / 'sam' / 'sam3'
        bundle.mkdir(parents=True)
        for name in SAM3_REQUIRED_FILES:
            (bundle / name).write_bytes(b'synthetic SAM3 bundle')
        self.reopen()
        index = next(i for i in range(self.editor.sam_profile.count())
                     if self.editor.sam_profile.itemData(i)[1] == 'sam3')
        self.editor.sam_python.setText('cpu/python.exe')

        def runtime(device, *, profile=None):
            return 'tracker/python.exe' if profile == 'sam3' else f'{device}/python.exe'

        with patch('src.desktop.sam_backend.installed_worker_python', side_effect=runtime):
            self.editor.sam_profile.setCurrentIndex(index)
            self.assertEqual(self.editor.sam_python.text(), 'tracker/python.exe')
            self.assertTrue(self.editor.download_weights.isHidden())
            self.assertEqual(self.editor.sam_help.property('helpKey'), 'local_sam')
            self.assertEqual(self.editor.sam_mode.count(), 1)
            self.editor.use_gpu_environment.click()
            self.assertEqual(self.editor.device.currentText(), 'cuda')
            self.assertEqual(self.editor.sam_python.text(), 'tracker/python.exe')
            with patch.object(QtWidgets.QFileDialog, 'getExistingDirectory', return_value='custom/tracker'):
                self.editor._browse_sam(self.editor.sam_checkpoint)
            self.assertEqual(self.editor._sam_model().checkpoint, 'custom/tracker')
            self.editor.sam_profile.setCurrentIndex(0)
            self.assertFalse(self.editor.download_weights.isHidden())
            self.assertEqual(self.editor.sam_help.text(), '?')
            self.assertEqual(self.editor.sam_python.text(), 'cuda/python.exe')

    def test_sam3_requires_a_complete_installed_or_saved_bundle(self):
        workspace = Path(self.project.workspace)
        models = workspace / 'models'
        models.mkdir(exist_ok=True)
        custom = workspace / 'custom-tracker'
        custom.mkdir()
        settings = dict(profile=['sam3', 'sam3'], checkpoint=str(custom),
                        python='tracker/python.exe', device='cuda')
        def discover(profile, workspace):
            return installed_model_files(profile, workspace, application_root=workspace)

        with patch('src.desktop.sam_backend.installed_model_files', side_effect=discover):
            for microscopy in (False, True):
                with self.subTest(microscopy=microscopy):
                    prefs = models / ('microscopy_sam_settings.json' if microscopy else 'sam_settings.json')
                    prefs.write_text(json.dumps(settings), encoding='utf-8')
                    raw = prefs.read_bytes()
                    for name in SAM3_REQUIRED_FILES[:-1]:
                        (custom / name).write_bytes(b'local test fixture')
                    self.reopen(microscopy=microscopy)
                    combo = self.editor.sam_profile
                    self.assertEqual(combo.findText('SAM 3 · Meta'), -1)
                    self.assertEqual(combo.currentData()[1], 'vit_b_lm' if microscopy else 'vit_b')
                    self.assertEqual(self.editor.sam_checkpoint.text(), '')
                    self.assertNotEqual(self.editor.sam_python.text(), settings['python'])
                    (custom / SAM3_REQUIRED_FILES[-1]).write_bytes(b'local test fixture')
                    self.reopen(microscopy=microscopy)
                    self.assertEqual(self.editor.sam_profile.currentData()[1], 'sam3')
                    self.assertEqual(self.editor.sam_checkpoint.text(), str(custom))
                    self.assertEqual(self.editor.sam_python.text(), settings['python'])
                    self.assertEqual(prefs.read_bytes(), raw)
                    (custom / SAM3_REQUIRED_FILES[-1]).unlink()

    def test_copied_project_model_preferences_relocate_owned_paths_only(self):
        original = Path(self.project.workspace)
        models = original / 'models'
        models.mkdir(exist_ok=True)
        checkpoint = models / 'custom-large.pt'
        checkpoint.write_bytes(b'copied model preference fixture')
        external = original.parent / 'external-models'
        settings = dict(python=str(external / 'python.exe'), checkpoint=str(checkpoint),
                        decoder=str(external / 'decoder.pt'),
                        profile=['sam2', 'sam2.1_hiera_large'], device='cuda')
        settings_path = models / 'sam_settings.json'
        settings_path.write_text(json.dumps(settings), encoding='utf-8')
        raw = settings_path.read_bytes()
        with tempfile.TemporaryDirectory(prefix='restored_model_selection_') as directory:
            restored_root = Path(directory)
            shutil.copy2(self.project.path, restored_root / 'project.json')
            shutil.copytree(models, restored_root / 'models')
            restored = Project.load(restored_root / 'project.json')
            # Exceptions in a Qt signal during construction may abort the process.
            with patch('sys.excepthook') as signal_error:
                editor = TrainingEditor(restored)
            try:
                signal_error.assert_not_called()
                self.assertFalse(editor.apply_split.isEnabled())
                self.assertFalse(editor.cancel_split.isEnabled())
                self.assertEqual(Path(editor.sam_checkpoint.text()), restored_root / 'models' / checkpoint.name)
                self.assertEqual(editor.sam_python.text(), settings['python'])
                self.assertEqual(editor.sam_decoder.text(), settings['decoder'])
                self.assertEqual(editor.sam_profile.currentData()[1], 'sam2.1_hiera_large')
                self.assertEqual(editor.device.currentText(), 'cuda')
                self.assertEqual((restored_root / 'models' / 'sam_settings.json').read_bytes(), raw)
                self.assertEqual(settings_path.read_bytes(), raw)
            finally:
                editor.close()
                editor.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(editor, QtCore.QEvent.Type.DeferredDelete)
                self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
