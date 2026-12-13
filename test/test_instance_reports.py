"""Read-only checks for external instance segmentation summaries."""

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.desktop import instance_reports
from src.desktop.i18n import get_language, set_language
from src.desktop.instance_reports import read_report


def _pair():
    result = dict(command='evaluate', backend='yolo_seg', dataset_hash='a' * 64,
                  size=1024, samples=2, mask_ap=.43, source_checkpoint='ignored.pt')
    metrics = dict(
        split='val', fixture_only=False, sample_ids=['group/a', 'group/b'], operating_threshold=.25,
        protocol=dict(confidence_threshold=.25, boundary_tolerance_pixels=2, ap='101-point'),
        model=dict(split='val', samples=2, gt=3, tp=2, fp=0, fn=1, f1=.8,
                   mask_ap=.43, ap50=.55, ap75=.38,
                   matched=dict(count=2, iou=.71, dice=.82, boundary_f1=.66)),
        native=dict(mask_ap=.99, samples=1))
    return result, metrics


class InstanceReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.result = self.root / 'result.json'
        self.metrics = self.root / 'metrics.json'

    def write(self, result, metrics):
        self.result.write_text(json.dumps(result), encoding='utf-8')
        self.metrics.write_text(json.dumps(metrics), encoding='utf-8')
        return self.root

    def test_read_folder_or_either_file_and_ignore_native_scores_and_checkpoints(self):
        self.write(*_pair())
        (self.root / 'ignored.pt').write_bytes(b'not a model')
        before = {f.name: f.read_bytes() for f in self.root.iterdir()}
        report = read_report(self.root)
        self.assertEqual(report, read_report(self.result))
        self.assertEqual(report, read_report(self.metrics))
        self.assertEqual(report.path, self.root.resolve())
        self.assertEqual((report.mask_ap, report.ap50, report.ap75), (.43, .55, .38))
        self.assertEqual((report.f1, report.iou, report.dice, report.boundary_f1), (.8, .71, .82, .66))
        self.assertEqual(report.sample_ids, ('group/a', 'group/b'))
        self.assertEqual(report.gt, 3)
        self.assertEqual(before, {f.name: f.read_bytes() for f in self.root.iterdir()})
        with self.assertRaises(FrozenInstanceError):
            report.size = 512
        with self.assertRaises(ValueError):
            read_report(self.root / 'ignored.pt')

    def test_same_protocol_across_architectures_and_distinct_evaluation_contexts(self):
        result, metrics = _pair()
        keys = set()
        for backend in ('yolo_seg', 'mask_rcnn', 'mask2former'):
            result['backend'] = backend
            keys.add(read_report(self.write(result, metrics)).comparison_key)
        self.assertEqual(len(keys), 1)
        for change in ('dataset', 'size', 'fixture', 'smoke', 'split', 'ids', 'threshold', 'boundary', 'ap'):
            result, metrics = _pair()
            if change == 'dataset':
                result['dataset_hash'] = 'b' * 64
            elif change == 'size':
                result['size'] = 512
            elif change == 'fixture':
                metrics['fixture_only'] = True
            elif change == 'smoke':
                metrics['fixture_only'] = True
                result['command'] = 'smoke'
            elif change == 'split':
                metrics['split'] = metrics['model']['split'] = 'test'
            elif change == 'ids':
                metrics['sample_ids'][0] = 'group/c'
            elif change == 'threshold':
                metrics['operating_threshold'] = metrics['protocol']['confidence_threshold'] = .5
            elif change == 'boundary':
                metrics['protocol']['boundary_tolerance_pixels'] = 1
            else:
                metrics['protocol']['ap'] = 'other'
            key = read_report(self.write(result, metrics)).comparison_key
            self.assertNotIn(key, keys, change)
            keys.add(key)

    def test_empty_images_no_detections_and_false_positives_do_not_fabricate_scores(self):
        result, metrics = _pair()
        model = metrics['model']
        model['matched'].update(count=0, dice=None, iou=None, boundary_f1=None)
        model.update(tp=0, fn=3, f1=0, mask_ap=0, ap50=0, ap75=0)
        result['mask_ap'] = 0
        report = read_report(self.write(result, metrics))
        self.assertEqual((report.mask_ap, report.f1, report.iou), (0, 0, None))
        model.update(gt=0, fn=0, f1=None, mask_ap=None, ap50=None, ap75=None)
        result['mask_ap'] = None
        report = read_report(self.write(result, metrics))
        self.assertEqual((report.mask_ap, report.f1, report.dice), (None, None, None))
        model.update(fp=1, f1=0)
        self.assertEqual(read_report(self.write(result, metrics)).f1, 0)

    def test_incomplete_inconsistent_or_unsupported_reports_are_rejected(self):
        for field, bad in [
                ('result.backend', 'forest'), ('result.command', 'predict'), ('result.command', 'train'),
                ('result.command', 'smoke'), ('result.size', False), ('result.dataset_hash', 'short'),
                ('result.samples', 3), ('result.mask_ap', .99), ('metrics.fixture_only', 0),
                ('result.split', 'test'), ('metrics.dataset_hash', 'b' * 64), ('metrics.backend', 'mask_rcnn'),
                ('metrics.sample_ids', ['a', 'a']), ('metrics.sample_ids', ['a', '']),
                ('metrics.sample_ids', [['a'], 'b']), ('metrics.model', None),
                ('metrics.model.samples_detail', [{'id': 'group/b'}, {'id': 'group/a'}]),
                ('metrics.protocol.confidence_threshold', .1), ('metrics.protocol.boundary_tolerance_pixels', -1),
                ('metrics.model.split', 'train'), ('metrics.model.samples', 1), ('metrics.model.gt', 4),
                ('metrics.model.fn', -1), ('metrics.model.f1', .55), ('metrics.model.ap50', 1.1),
                ('metrics.model.ap75', None), ('metrics.model.matched.count', 1),
                ('metrics.model.matched.iou', '0.9'), ('metrics.model.matched.dice', True)]:
            result, metrics = _pair()
            keys = field.split('.')
            target = {'result': result, 'metrics': metrics}
            for k in keys[:-1]:
                target = target[k]
            target[keys[-1]] = bad
            with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                read_report(self.write(result, metrics))
        result, metrics = _pair()
        del metrics['model']['ap50']
        with self.assertRaises(ValueError):
            read_report(self.write(result, metrics))

    def test_invalid_json_and_bounded_reads(self):
        self.write(*_pair())
        for raw in (b'[]', b'{"a":1,"a":2}', b'{"x":NaN}', b'{"x":1e9999}', b'\xff'):
            self.metrics.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'metrics.json'):
                read_report(self.root)
        self.write(*_pair())
        with patch.object(instance_reports, 'MAX_REPORT_MIB', 0), self.assertRaisesRegex(ValueError, 'result.json'):
            read_report(self.root)

    def test_missing_sibling_is_explained_in_each_language(self):
        self.addCleanup(set_language, get_language())
        self.result.write_text('{}', encoding='utf-8')
        for language, phrase in [('ru', 'Выберите папку'), ('en', 'Choose a folder'), ('he', 'בחרו תיקייה')]:
            set_language(language)
            with self.assertRaisesRegex(ValueError, phrase):
                read_report(self.result)
