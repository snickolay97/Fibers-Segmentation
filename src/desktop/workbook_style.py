"""Stream typed tabular data into consistently styled Excel worksheets."""

from datetime import date, datetime
from decimal import Decimal
from itertools import chain, islice
import math
from numbers import Integral, Real
import textwrap
import warnings


HEADER_COLOR = '1E3A50'
TEXT_COLOR = '1E293B'
STRIPE_COLOR = 'F1F5F9'
SAMPLE_ROWS = 200
MIN_COLUMN_WIDTH = 12
MAX_COLUMN_WIDTH = 48


def _is_number(value):
    return isinstance(value, (Real, Decimal)) and not isinstance(value, bool)


def _display_text(value):
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.isoformat(sep=' ', timespec='seconds')
    if isinstance(value, date):
        return value.isoformat()
    if _is_number(value):
        number_format = _number_format(value)
        if number_format == '0.000000':
            return format(value, '.6f')
        if number_format == '0.000000E+00':
            return format(value, '.6E')
    return str(value)


def _number_format(value, integer=False):
    """Keep small nonzero measurements visible without rounding stored values."""
    magnitude = abs(value)
    if magnitude and (magnitude < 1e-6 or magnitude >= 1e12):
        return '0.000000E+00'
    if isinstance(value, Integral) or (integer and math.isfinite(value) and value == int(value)):
        return '0'
    return '0.000000'


def _line_count(value, width):
    # Excel column widths are approximate character units. Wrap long tokens as
    # well as prose so unfamiliar dataset headings remain readable.
    return sum(max(1, len(textwrap.wrap(line, max(1, int(width) - 2))))
               for line in _display_text(value).split('\n'))


def append_styled_table(sheet, fields, rows, *, integer_fields=()):
    """Append one table without retaining its cells in Python memory.

    Values must already have their intended types. Numeric-looking strings and
    formula-looking text remain literal strings, including column headings.
    A bounded sample controls widths while all rows retain their original order.
    """
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.filters import AutoFilter
    from openpyxl.worksheet.table import Table, TableColumn, TableStyleInfo

    fields = list(fields)
    if not fields:
        raise ValueError('A worksheet table requires at least one column.')
    iterator = iter(rows)
    sample = list(islice(iterator, SAMPLE_ROWS))
    if any(len(row) != len(fields) for row in sample):
        raise ValueError('Worksheet row widths must match the column headings.')
    widths = [min(MAX_COLUMN_WIDTH, max(MIN_COLUMN_WIDTH,
              min(len(str(field)) + 2, 30),
              *(len(_display_text(row[index])) + 2 for row in sample)))
              for index, field in enumerate(fields)]
    native_table = (bool(sample) and all(isinstance(field, str) and field.strip() for field in fields)
                    and len({field.casefold() for field in fields}) == len(fields))
    integer_fields = set(integer_fields)
    body_font = Font(name='Arial', size=10, color=TEXT_COLOR)
    header_font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
    header_fill = PatternFill('solid', fgColor=HEADER_COLOR)
    stripe_fill = PatternFill('solid', fgColor=STRIPE_COLOR)
    header_border = Border(bottom=Side(style='thin', color=HEADER_COLOR),
                           right=Side(style='thin', color='FFFFFF'))
    # Provenance paths can be much longer than the visible feature values.
    # Keep records compact and preserve the full text for Excel's formula bar.
    text_alignment = Alignment(horizontal='left', vertical='center', wrap_text=False)
    numeric_alignment = Alignment(horizontal='right', vertical='center')
    header_alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    sheet.freeze_panes = 'A2'
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.sheet_format.defaultRowHeight = 22
    sheet.print_title_rows = '1:1'
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[1].height = max(30, 14 * max(
        (_line_count(field, width) for field, width in zip(fields, widths)), default=1) + 12)
    cells = []
    for field in fields:
        cell = WriteOnlyCell(sheet, value=field)
        cell.data_type = 's'
        cell.font, cell.fill = header_font, header_fill
        cell.alignment, cell.border = header_alignment, header_border
        cells.append(cell)
    sheet.append(cells)

    count = 0
    for count, values in enumerate(chain(sample, iterator), 1):
        if len(values) != len(fields):
            raise ValueError('Worksheet row widths must match the column headings.')
        cells = []
        for field, value in zip(fields, values):
            cell = WriteOnlyCell(sheet, value=value)
            cell.font = body_font
            cell.alignment = text_alignment
            if isinstance(value, str):
                cell.data_type = 's'
            elif _is_number(value):
                cell.alignment = numeric_alignment
                cell.number_format = _number_format(value, field in integer_fields)
            elif isinstance(value, datetime):
                cell.number_format = 'yyyy-mm-dd hh:mm:ss'
            elif isinstance(value, date):
                cell.number_format = 'yyyy-mm-dd'
            # Native table stripes follow inserted and sorted records. The
            # fallback also styles schemas Excel cannot name without alteration.
            if not native_table and count % 2 == 0:
                cell.fill = stripe_fill
            cells.append(cell)
        sheet.append(cells)

    reference = f'A1:{get_column_letter(len(fields))}{count + 1}'
    sheet.auto_filter.ref = reference
    if native_table:
        occupied = {name.casefold() for worksheet in sheet.parent for name in worksheet.tables}
        occupied.update(name.casefold() for name in sheet.parent.defined_names)
        name, index = 'ExportedData', 1
        while name.casefold() in occupied:
            index += 1
            name = f'ExportedData{index}'
        table = Table(displayName=name, ref=reference, autoFilter=AutoFilter(ref=reference),
                      tableColumns=[TableColumn(id=index, name=field)
                                    for index, field in enumerate(fields, 1)])
        table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showFirstColumn=False,
                                             showLastColumn=False, showRowStripes=True,
                                             showColumnStripes=False)
        # openpyxl warns for every write-only table even when its required
        # explicit column definitions match the literal worksheet headings.
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', message='In write-only mode you must add table columns manually')
            sheet.add_table(table)
    return count
