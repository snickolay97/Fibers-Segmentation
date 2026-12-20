"""Portable copies of current measurements and reviewed training rows."""
import csv
import io
import json
import math
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from src.object_classes import OBJECT_CLASS_CATALOG
from . import service
from .export_safety import publish_new
from .i18n import tr
from .object_labels import RF_PREDICTORS, validate_export_destination
from .workbook_style import append_styled_table


def export_workbook(dataset, destination, *, project=None):
    """Write the full measured table with a fixed allowlist of numeric columns."""
    from openpyxl import Workbook

    fields, rows = service.read_results(dataset)
    if not fields:
        raise ValueError(tr('No current measurements to export.'))
    if len(rows) >= 1_048_576:
        raise ValueError(tr('Too many rows for one Excel sheet. Export CSV instead.'))
    target = validate_export_destination(dataset, destination, extension='xlsx', project=project)
    numeric = {*RF_PREDICTORS, 'Area_um2', 'Class_ID', 'Object_ID',
               'Source_Pixels_Per_Output_Pixel'}
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet('Measurements')

    def typed_rows():
        for row in rows:
            values = []
            for field in fields:
                value = row[field]
                if field in numeric and value:
                    number = float(value)
                    if math.isfinite(number):
                        value = number
                values.append(value)
            yield values

    append_styled_table(sheet, fields, typed_rows(), integer_fields={
        'Class_ID', 'Object_ID', 'Euler_Number', 'Endpoints', 'Branch_Points'})
    with tempfile.TemporaryDirectory(prefix='.excel_', dir=target.parent) as directory:
        staged = Path(directory) / 'measurements.xlsx'
        workbook.save(staged)
        publish_new(staged, target, project=project, source=dataset['last_csv'])
    return len(rows)


def export_training_workbook(dataset, destination, *, project=None):
    """Export the authoritative reviewed CSV snapshot as a styled Training sheet."""
    from openpyxl import Workbook

    target = validate_export_destination(dataset, destination, extension='xlsx', project=project)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.training_excel_', dir=target.parent) as directory:
        staging = Path(directory)
        report = service.export_training_csv(dataset, staging / 'training.csv', only_labeled=True, project=project)
        with (staging / 'training.csv').open(encoding='utf-8', newline='') as source:
            reader = csv.DictReader(source)
            fields = reader.fieldnames
            if report['rows'] >= 1_048_576:
                raise ValueError(tr('Too many rows for one Excel sheet. Export CSV instead.'))
            numeric = {*RF_PREDICTORS, 'Area_um2', 'Class_ID', 'Object_ID',
                       'Manual_Class_ID', 'Class_Catalog_Version', 'Source_Pixels_Per_Output_Pixel'}

            def typed_rows():
                for row in reader:
                    values = []
                    for field in fields:
                        value = row[field]
                        if field == 'Reviewed':
                            value = value.casefold() in ('true', '1')
                        elif field in numeric and value:
                            number = float(value)
                            if math.isfinite(number):
                                value = number
                        values.append(value)
                    yield values

            workbook = Workbook(write_only=True)
            append_styled_table(workbook.create_sheet('Training'), fields, typed_rows(),
                                integer_fields={'Class_ID', 'Object_ID', 'Manual_Class_ID',
                                                'Class_Catalog_Version', 'Euler_Number',
                                                'Endpoints', 'Branch_Points'})
        workbook.save(staging / 'training.xlsx')
        publish_new(staging / 'training.xlsx', target, project=project, source=dataset['last_csv'])
    return dict(report, path=str(target))


def export_ml_bundle(dataset, destination, *, project=None):
    """Package aligned reviewed rows for training, targets and traceability."""
    target = validate_export_destination(dataset, destination, extension='zip', project=project)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ml_', dir=target.parent) as directory:
        staging = Path(directory)
        training = staging / 'training.csv'
        report = service.export_training_csv(dataset, training, project=project)
        if not report['rows']:
            raise ValueError(tr('Assign at least one manual type before exporting an ML bundle.'))
        with training.open(encoding='utf-8', newline='') as source:
            reader = csv.DictReader(source)
            predictors = report['predictors']
            target_column = report['target']
            metadata = [name for name in reader.fieldnames
                        if name not in (*predictors, target_column)]
            with ZipFile(staging / 'dataset.zip', 'w', ZIP_DEFLATED) as archive:
                archive.write(training, 'training.csv')
                buffers = [io.StringIO(newline='') for _ in range(3)]
                writers = [csv.DictWriter(buffer, fieldnames=columns, extrasaction='ignore')
                           for buffer, columns in zip(buffers, (predictors, [target_column], metadata))]
                for writer in writers:
                    writer.writeheader()
                # Write each source row to all three tables in the same order.
                # Readers align the feature, target and metadata rows by position.
                for row in reader:
                    for writer in writers:
                        writer.writerow(row)
                for name, buffer in zip(('X.csv', 'y.csv', 'objects.csv'), buffers):
                    archive.writestr(name, buffer.getvalue())
                manifest = {key: report[key] for key in ('rows', 'predictors', 'target',
                            'class_catalog_version', 'measurement_reference', 'source_sha256',
                            'experiment_group')}
                source = dataset.get('source_path')
                manifest.update(version=1, row_alignment='Same order in all CSV files',
                                classes={item['id']: item['key'] for item in OBJECT_CLASS_CATALOG},
                                source_id=dataset.get('source_id'),
                                source_filename=Path(source).name if source else None,
                                split_guidance='Group by original source image or experiment across bundles.')
                archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        publish_new(staging / 'dataset.zip', target, project=project, source=dataset['last_csv'])
    return report['rows']
