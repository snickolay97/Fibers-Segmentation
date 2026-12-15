"""Round-trip Excel styling without changing data identity or safe publication."""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import Workbook, load_workbook
from openpyxl.workbook.defined_name import DefinedName

from src.desktop.result_exports import export_workbook
from src.desktop.workbook_style import append_styled_table, MAX_COLUMN_WIDTH


class WorkbookStyleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def save(self, fields, rows, **options):
        book = Workbook(write_only=True)
        sheet = book.create_sheet('Generic data')
        count = append_styled_table(sheet, fields, rows, **options)
        target = self.root / 'table.xlsx'
        book.save(target)
        result = load_workbook(target)
        self.addCleanup(result.close)
        return result.active, count

    def test_generic_data_retains_literal_identifiers_and_typed_values(self):
        sheet, count = self.save(
            ['Sample code', 'Temperature', 'Approved', '=User header', 'Run date'],
            [['0000123', Decimal('23.456789123'), True, '=1+1', date(2026, 11, 11)],
             ['0000124', 0, False, '+external', datetime(2026, 11, 11, 14, 30)]])
        self.assertEqual(count, 2)
        self.assertEqual(sheet['A2'].value, '0000123')
        self.assertEqual(sheet['A2'].data_type, 's')
        self.assertAlmostEqual(sheet['B2'].value, 23.456789123)
        self.assertEqual(sheet['B3'].value, 0)
        self.assertEqual(sheet['B3'].data_type, 'n')
        self.assertIs(sheet['C2'].value, True)
        self.assertEqual(sheet['D1'].value, '=User header')
        self.assertEqual(sheet['D1'].data_type, 's')
        self.assertEqual(sheet['D2'].value, '=1+1')
        self.assertEqual(sheet['D2'].data_type, 's')
        self.assertEqual(sheet['E2'].number_format, 'yyyy-mm-dd')
        self.assertEqual(sheet['E3'].number_format, 'yyyy-mm-dd hh:mm:ss')

    def test_formats_keep_extreme_nonzero_values_visible(self):
        sheet, _ = self.save(['Small', 'Large', 'Ratio', 'Count'],
                             [[1e-9, 1.23456789e15, 1.234567890123, 42]])
        self.assertEqual(sheet['A2'].number_format, '0.000000E+00')
        self.assertEqual(sheet['B2'].number_format, '0.000000E+00')
        self.assertEqual(sheet['C2'].number_format, '0.000000')
        self.assertEqual(sheet['D2'].number_format, '0')
        self.assertEqual(sheet['A2'].value, 1e-9)
        self.assertEqual(sheet['C2'].value, 1.234567890123)
        self.assertEqual(sheet['C2'].alignment.horizontal, 'right')

    def test_native_table_has_styled_headers_banding_filters_and_frozen_header(self):
        sheet, _ = self.save(['Specimen', 'Signal'], [['alpha', 1.2], ['beta', 3.4]])
        self.assertEqual(sheet.freeze_panes, 'A2')
        self.assertFalse(sheet.sheet_view.showGridLines)
        self.assertEqual(sheet.auto_filter.ref, 'A1:B3')
        table = sheet.tables['ExportedData']
        self.assertEqual(table.ref, 'A1:B3')
        self.assertEqual(table.autoFilter.ref, table.ref)
        self.assertEqual([column.name for column in table.tableColumns], ['Specimen', 'Signal'])
        self.assertTrue(table.tableStyleInfo.showRowStripes)
        self.assertEqual(sheet['A1'].fill.fgColor.rgb[-6:], '1E3A50')
        self.assertEqual(sheet['A1'].font.color.rgb[-6:], 'FFFFFF')
        self.assertTrue(sheet['A1'].font.bold)
        self.assertEqual(sheet['A2'].font.name, 'Arial')
        self.assertEqual(sheet['A1'].alignment.horizontal, 'center')
        self.assertEqual(sheet['A2'].alignment.horizontal, 'left')
        self.assertEqual(sheet.print_title_rows, '$1:$1')

    def test_header_only_export_does_not_invent_a_data_record(self):
        sheet, count = self.save(['Code', 'Value'], [])
        self.assertEqual(count, 0)
        self.assertEqual(sheet.max_row, 1)
        self.assertEqual(list(sheet.values), [('Code', 'Value')])
        self.assertFalse(sheet.tables)
        self.assertEqual(sheet.auto_filter.ref, 'A1:B1')

    def test_ambiguous_headers_remain_unchanged_with_non_table_filter(self):
        sheet, _ = self.save(['Code', 'code', ''],
                             [['001', '002', 'first'], ['003', '004', 'second']])
        self.assertFalse(sheet.tables)
        self.assertEqual([cell.value for cell in sheet[1]], ['Code', 'code', None])
        self.assertEqual(sheet.auto_filter.ref, 'A1:C3')
        self.assertEqual(sheet['A3'].fill.fgColor.rgb[-6:], 'F1F5F9')

    def test_rows_beyond_width_sample_are_not_dropped(self):
        sheet, count = self.save(['Unfamiliar header ' * 8, 'Description'],
                                 ([index, 'long words ' * 20] for index in range(230)))
        self.assertEqual(count, 230)
        self.assertEqual(sheet['A231'].value, 229)
        self.assertEqual(sheet.tables['ExportedData'].ref, 'A1:B231')
        self.assertLessEqual(sheet.column_dimensions['B'].width, MAX_COLUMN_WIDTH)
        self.assertFalse(sheet['B2'].alignment.wrap_text)
        self.assertEqual(sheet.sheet_format.defaultRowHeight, 22)
        self.assertEqual(sheet['B2'].value, 'long words ' * 20)
        self.assertGreater(sheet.row_dimensions[1].height, 30)

    def test_multiple_sheets_receive_unique_native_table_names(self):
        book = Workbook(write_only=True)
        book.defined_names.add(DefinedName('ExportedData', attr_text='42'))
        for name in ('First', 'Second'):
            append_styled_table(book.create_sheet(name), ['Label', 'Result'], [['a', 1]])
        target = self.root / 'multiple.xlsx'
        book.save(target)
        result = load_workbook(target)
        self.addCleanup(result.close)
        self.assertEqual(list(result['First'].tables), ['ExportedData2'])
        self.assertEqual(list(result['Second'].tables), ['ExportedData3'])


class ResultWorkbookExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        output = self.root / 'measurements' / 'Measurement_001'
        output.mkdir(parents=True)
        self.source = output / 'source_features.csv'
        self.source.write_text('original measurement bytes', encoding='utf-8')
        self.dataset = dict(results_dir=str(output), last_csv=str(self.source))
        self.target = self.root / 'export.xlsx'
        self.fields = ['Object_ID', 'Area', 'Solidity', 'Specimen_Code', 'Comment']
        self.rows = [dict(Object_ID='7', Area='123.123456789', Solidity='0.9',
                          Specimen_Code='0007', Comment='=1+1')]

    def export(self):
        with patch('src.desktop.result_exports.service.read_results',
                   return_value=(self.fields, self.rows)):
            return export_workbook(self.dataset, self.target)

    def test_measurement_export_retains_numeric_allowlist_and_source_bytes(self):
        before = self.source.read_bytes()
        self.assertEqual(self.export(), 1)
        book = load_workbook(self.target)
        self.addCleanup(book.close)
        sheet = book['Measurements']
        self.assertEqual(sheet['A2'].value, 7)
        self.assertEqual(sheet['A2'].number_format, '0')
        self.assertEqual(sheet['B2'].value, 123.123456789)
        self.assertEqual(sheet['D2'].value, '0007')
        self.assertEqual(sheet['D2'].data_type, 's')
        self.assertEqual(sheet['E2'].data_type, 's')
        self.assertEqual(sheet.tables['ExportedData'].ref, 'A1:E2')
        self.assertEqual(self.source.read_bytes(), before)

    def test_failed_publish_preserves_previous_export_and_cleans_staging(self):
        self.target.write_bytes(b'previous export')
        with self.assertRaises(ValueError):
            self.export()
        previous = self.target
        self.target = self.root / 'new.xlsx'
        with patch('src.desktop.result_exports.publish_new', side_effect=OSError('test publish failure')) as publish:
            with self.assertRaises(OSError):
                self.export()
            publish.assert_called_once()
        self.assertFalse(self.target.exists())
        self.assertEqual(previous.read_bytes(), b'previous export')
        self.assertFalse(list(self.root.glob('.excel_*')))


class TrainingExportDialogTests(unittest.TestCase):
    def test_excel_choice_adds_suffix_and_dispatches_to_reviewed_export(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.desktop.main_window import MainWindow
        from src.desktop.qt import QtWidgets
        dataset = {'name': 'sample'}
        owner = SimpleNamespace(project=object(), _require_dataset=lambda: dataset, _log=Mock(), _error=Mock())
        with patch.object(QtWidgets.QFileDialog, 'getSaveFileName', return_value=('training', 'Excel (*.xlsx)')):
            with patch('src.desktop.result_exports.export_training_workbook',
                       return_value={'rows': 1, 'path': 'training.xlsx'}) as exporter:
                MainWindow.export_training_results(owner)
        exporter.assert_called_once_with(dataset, 'training.xlsx', project=owner.project)
        owner._error.assert_not_called()


if __name__ == '__main__':
    unittest.main()
