"""Check native microscopy contrast through the SAM input and worker boundaries."""
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from src.desktop import sam_backend
from src.desktop.sam_backend import SamError, SamJob, SamModel, SamRequest, array_hash, digest, prepare_image
from src.desktop.sam_worker import Sam2Cache, _read_request, _run_request
from test.test_sam_worker_session import fake_sam


OPT_IN = {'model_input_normalization': 'microscopy_percentile'}


def weak_native_region():
    native = np.arange(1000, 1102, dtype=np.uint16).reshape(2, 51)
    native[-1, -1] = 65535
    native.flags.writeable = False
    valid = np.ones(native.shape, dtype=bool)
    valid[-1, -1] = False
    return native, valid


class SamMicroscopyInputTests(unittest.TestCase):
    def test_weak_native_contrast_uses_valid_percentiles_on_the_same_grid(self):
        native, valid = weak_native_region()
        original = native.copy()
        preview = sam_backend.microscopy_preview(native, valid)
        rgb, provenance = prepare_image(native, valid=valid, normalization='microscopy_percentile')

        np.testing.assert_array_equal(native, original)
        self.assertEqual(preview.shape, native.shape)
        self.assertEqual(preview.dtype, np.uint8)
        self.assertEqual(rgb.shape, (2, 51, 3))
        self.assertEqual(rgb.dtype, np.uint8)
        for channel in range(3):
            np.testing.assert_array_equal(rgb[:, :, channel], preview)
        self.assertEqual((preview[0, 0], preview[0, 50], preview[1, 49], preview[1, 50]),
                         (0, 126, 255, 0))
        contrast = provenance['microscopy_contrast']
        self.assertEqual(contrast['profile'], 'microscopy_percentile')
        self.assertEqual(contrast['percentiles'], [1.0, 99.8])
        np.testing.assert_allclose(contrast['observed_cutoffs'], [1001.0, 1099.8])
        np.testing.assert_allclose(contrast['applied_cutoffs'], [1001.0, 1099.8])

    def test_collapsed_percentiles_retain_sparse_signal_with_valid_minimum_and_maximum(self):
        native = np.full((25, 40), 512, dtype=np.uint16)
        native[20, 6] = 513
        native[20, 7] = 65535
        valid = np.ones(native.shape, dtype=bool)
        valid[20, 7] = False
        rgb, provenance = prepare_image(native, valid=valid, normalization='microscopy_percentile')

        self.assertEqual(rgb[20, 6, 0], 255)
        self.assertEqual(np.count_nonzero(rgb[:, :, 0]), 1)
        contrast = provenance['microscopy_contrast']
        self.assertEqual(contrast['observed_cutoffs'], [512.0, 512.0])
        self.assertEqual(contrast['applied_cutoffs'], [512.0, 513.0])
        self.assertEqual(contrast['operation'], 'valid_minmax')

    def test_uint8_input_uses_the_same_valid_range_when_selected(self):
        native = np.array([[5, 10], [20, 250]], dtype=np.uint8)
        valid = np.array([[True, True], [True, False]])
        preview = sam_backend.microscopy_preview(native, valid)
        np.testing.assert_array_equal(preview, [[0, 84], [255, 0]])

    def test_uniform_and_invalid_regions_have_deterministic_black_input(self):
        for value, valid, reason in ((683, True, 'constant_black'), (0, True, 'constant_black'),
                                     (683, False, 'no_valid_pixels_black')):
            with self.subTest(value=value, valid=valid):
                native = np.full((2, 3), value, dtype=np.uint16)
                validity = np.full(native.shape, valid, dtype=bool)
                rgb, provenance = prepare_image(native, valid=validity, normalization='microscopy_percentile')
                self.assertFalse(rgb.any())
                self.assertEqual(provenance['microscopy_contrast']['operation'], reason)
                self.assertIsNone(provenance['microscopy_contrast']['applied_cutoffs'])

    def test_legacy_uint16_conversion_and_request_digest_are_preserved(self):
        native, valid = weak_native_region()
        request = SamRequest(native, valid, points=[(1, 0, 1)])
        model_identity = {'backend': 'micro_sam'}
        rgb, preparation = prepare_image(native)
        expected_preparation = dict(native_dtype='uint16', uint16_to_uint8='right_shift_8',
                                    channels='selected_grayscale_repeated_RGB', input_shape=[2, 51],
                                    native_pixels_modified=False)
        expected_image_key = digest(dict(model=model_identity, context={}, pixels=array_hash(native),
                                         valid=array_hash(valid), preparation=expected_preparation))
        key, image_key = request.keys(model_identity)

        self.assertEqual(preparation, expected_preparation)
        np.testing.assert_array_equal(rgb[:, :, 0], (native >> 8).astype(np.uint8))
        self.assertEqual(image_key, expected_image_key)
        self.assertEqual(key, digest(dict(image_key=image_key, points=[(1, 0, 1)], box=None,
                                          mode='interactive', parameters={})))

    def test_unrecognized_contrast_preference_is_rejected_before_worker_launch(self):
        native, valid = weak_native_region()
        request = SamRequest(native, valid, {'model_input_normalization': 'misspelled'}, points=[(1, 0, 1)])
        with self.assertRaises(SamError):
            request.validate()

    def test_current_image_digest_binds_resolved_cutoffs_without_allocating_rgb(self):
        native, valid = weak_native_region()
        request = SamRequest(native, valid, OPT_IN, points=[(1, 0, 1)])
        model_identity = {'backend': 'micro_sam'}
        _, recorded = prepare_image(native, valid=valid, normalization='microscopy_percentile')
        expected = digest(dict(model=model_identity, context=OPT_IN, pixels=array_hash(native),
                               valid=array_hash(valid), preparation=recorded))
        with patch('src.desktop.sam_backend.np.stack', side_effect=AssertionError('RGB allocation')):
            _, image_key = request.keys(model_identity)
        self.assertEqual(image_key, expected)

    def test_worker_uses_contrast_profile_and_reuses_embedding_only_for_current_input(self):
        native, valid = weak_native_region()
        changed = native.copy()
        changed[valid] += 11  # An offset changes cutoffs while preserving the contrast image.
        fake_torch = SimpleNamespace(__version__='fixture', set_num_threads=lambda count: None,
                                      inference_mode=nullcontext)
        with (TemporaryDirectory() as temporary, fake_sam(), patch.dict(sys.modules, {'torch': fake_torch})):
            root = Path(temporary)
            checkpoint = root / 'fixture.pt'
            checkpoint.write_bytes(b'fixture')
            model = SamModel('sam2', 'sam2.1_hiera_small', str(checkpoint), python=sys.executable)
            cache = Sam2Cache()
            jobs = []
            for index, (image, context, points) in enumerate((
                    (native, {}, [(1, 0, 1)]),
                    (native, OPT_IN, [(1, 0, 1)]),
                    (native, OPT_IN, [(2, 0, 1)]),
                    (changed, OPT_IN, [(2, 0, 1)]))):
                job = SamJob.__new__(SamJob)
                job._prepare(model, SamRequest(image, valid, context, points), root / f'SAM_{index:03d}')
                self.assertEqual(_run_request(job.directory, cache=cache), 0)
                jobs.append(job)

            legacy, contrast, prompts, cutoffs = [job._read_response(0) for job in jobs]
            self.assertTrue(legacy.masks[0][0, 0])
            self.assertFalse(contrast.masks[0][0, 0])
            self.assertTrue(contrast.masks[0][0, 50])
            self.assertFalse(contrast.masks[0][1, 50])
            self.assertEqual(contrast.masks[0].shape, native.shape)
            self.assertNotEqual(legacy.provenance['image_key'], contrast.provenance['image_key'])
            self.assertEqual(contrast.provenance['image_key'], prompts.provenance['image_key'])
            self.assertNotEqual(prompts.provenance['image_key'], cutoffs.provenance['image_key'])
            np.testing.assert_allclose(contrast.provenance['preparation']['microscopy_contrast']['applied_cutoffs'],
                                       [1001.0, 1099.8])
            self.assertFalse(contrast.provenance['cache']['embedding_hit'])
            self.assertTrue(prompts.provenance['cache']['embedding_hit'])
            self.assertFalse(cutoffs.provenance['cache']['embedding_hit'])

    def test_altered_wire_preference_cannot_reuse_original_image_key(self):
        native, valid = weak_native_region()
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            checkpoint = root / 'fixture.pt'
            checkpoint.write_bytes(b'fixture')
            model = SamModel('micro_sam', 'vit_b', str(checkpoint), python=sys.executable)
            job = SamJob.__new__(SamJob)
            job._prepare(model, SamRequest(native, valid, points=[(1, 0, 1)]), root / 'SAM_001')
            path = job.directory / 'request.json'
            document = json.loads(path.read_text(encoding='utf-8'))
            document['context'] = OPT_IN
            path.write_text(json.dumps(document), encoding='utf-8')

            with self.assertRaises(SamError) as failure:
                _read_request(job.directory)
            self.assertEqual(failure.exception.code, 'stale')


if __name__ == '__main__':
    unittest.main()
