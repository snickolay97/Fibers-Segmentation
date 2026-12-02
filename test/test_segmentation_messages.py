import unittest

from src.desktop.segmentation_messages import operator_error


class SegmentationMessageTests(unittest.TestCase):
    def test_native_worker_diagnostic_survives_localization(self):
        error='This test group has already been opened. Reserve new independent groups.'
        self.assertEqual(operator_error({'error':error},'en'),error)
        self.assertIn('итогового теста',operator_error(error,'ru'))
        self.assertIn('הסופי',operator_error(error,'he'))
        self.assertTrue(operator_error(error,'he').endswith(error))

    def test_preserve_path_and_trace_while_recovering_suitable_operator_hint(self):
        trace='Traceback (most recent call last):\nRuntimeError: CUDA out of memory. Tried to allocate 128 MiB.'
        translated=operator_error({'error':trace,'run':'Run_003'},'ru')
        self.assertIn('закончилась память',translated)
        self.assertIn('128 MiB',translated)
        self.assertIn('Run_003',translated)
        self.assertIn('Файл или папка не найдены',operator_error(FileNotFoundError('sample.tif'),'ru'))

    def test_unknown_error_stays_visible(self):
        message='A future worker diagnostic (E501)'
        for language in ('en','ru','he'):
            self.assertIn(message,operator_error(message,language))
