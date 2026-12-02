"""All prepared-dataset readers must resolve the same single coordinate file."""
import json
from pathlib import Path
import tempfile
import unittest

from src.black_tiles import black_scan_needed
from src.desktop import service
from src.desktop.i18n import get_language, set_language
from src.partition_geometry import find_dataset_manifest


class DatasetManifestLookupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve() / 'sample'
        self.overview = self.base / 'overview'
        self.dataset = dict(name='sample', path=str(self.base))
        self.addCleanup(set_language, get_language())
        set_language('en')

    def test_missing_folder_and_missing_manifest_have_different_recovery_messages(self):
        for read in (lambda: service.dataset_manifest(self.dataset),
                     lambda: black_scan_needed(self.base)):
            with self.assertRaisesRegex(ValueError, 'Dataset folder is missing') as error:
                read()
            self.assertIn(str(self.base), str(error.exception))
        self.overview.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'Tile coordinates are missing') as error:
            service.dataset_manifest(self.dataset)
        self.assertIn(str(self.overview / '*_tiles_coords.json'), str(error.exception))
        for language, message in [('ru', 'координат'), ('he', 'קואורדינטות')]:
            set_language(language)
            with self.assertRaisesRegex(ValueError, message):
                find_dataset_manifest(self.base)

    def test_unique_alternate_name_works_but_exact_name_cannot_hide_ambiguity(self):
        self.overview.mkdir(parents=True)
        manifest = dict(schema_version=3, tiles=[])
        other = self.overview / 'other_tiles_coords.json'
        other.write_text(json.dumps(manifest), encoding='utf8')
        self.assertEqual(service.dataset_manifest(self.dataset), manifest)
        self.assertFalse(black_scan_needed(self.base))
        canonical = self.overview / 'sample_tiles_coords.json'
        canonical.write_text(json.dumps(manifest), encoding='utf8')
        for read in (lambda: service.dataset_manifest(self.dataset),
                     lambda: black_scan_needed(self.base)):
            with self.assertRaisesRegex(ValueError, '2 tile coordinate files') as error:
                read()
            for path in (other, canonical):
                self.assertIn(path.name, str(error.exception))

    def test_a_missing_model_tile_is_not_treated_as_a_saved_exclusion(self):
        self.overview.mkdir(parents=True)
        filename = 'sample_tile_0001.png'
        manifest = dict(schema_version=3, tiles=[dict(id=1, filename=filename)])
        (self.overview / 'sample_tiles_coords.json').write_text(json.dumps(manifest), encoding='utf8')
        with self.assertRaisesRegex(ValueError, filename):
            service.tile_records(self.dataset)
        excluded = self.base / 'excluded_tiles'
        excluded.mkdir()
        (excluded / filename).touch()
        self.assertTrue(service.tile_records(self.dataset)[0]['excluded'])
