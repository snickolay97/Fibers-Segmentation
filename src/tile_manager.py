"""Move model tile files between active and excluded dataset locations."""
from contextlib import ExitStack, nullcontext
import os
import re
from pathlib import Path
from typing import List, Union, Set, Optional

from src import config
from src.desktop.i18n import register_translations, tr
from src.partition_geometry import dataset_path, find_dataset_manifest, read_manifest
from src.tile_selection import INVALID_IDS as _INVALID_IDS, tile_ranges, valid_dataset_name

_UNPAIRED = 'Cannot confirm that these RAW tiles belong to this preparation. Check both manifests.'
_MISSING_IDS = 'Some tile IDs are missing from this dataset. Check the full list and try again.'
register_translations({
    _UNPAIRED: 'Не удалось подтвердить, что тайлы RAW относятся к этой подготовке. Проверьте оба манифеста.',
    _INVALID_IDS: 'Введите положительные номера тайлов через запятую. Для диапазона используйте дефис, например 4, 12-18.',
    _MISSING_IDS: 'В этом наборе нет некоторых указанных тайлов. Проверьте весь список и повторите попытку.',
}, hebrew={
    _UNPAIRED: 'לא ניתן לאמת שאריחי RAW שייכים להכנה זו. בדקו את שני קובצי המניפסט.',
    _INVALID_IDS: 'הזינו מספרי אריחים חיוביים והפרידו ביניהם בפסיקים. לטווח השתמשו במקף, למשל 4, 12-18.',
    _MISSING_IDS: 'חלק ממספרי האריחים חסרים במערך הזה. בדקו את הרשימה המלאה ונסו שוב.',
})


def _undo_move(source, destination, original):
    """Handle interruptions on either side of rename without moving a replacement file."""
    try:
        current = source.lstat()
    except FileNotFoundError:
        if not os.path.samestat(destination.lstat(), original):
            raise FileExistsError(destination) from None
        destination.rename(source)
    else:
        if not os.path.samestat(current, original):
            raise FileExistsError(source)


class TileManager:
    """
    Operational Tile Exclusion Engine.
    Relocates unverified, out-of-channel, or scale-bar tiles into 'excluded_tiles/'
    subfolders. Automatically skips raw tiles if raw saving was toggled off.
    """

    def __init__(self, project_root: Optional[str] = None, output_dir=None, raw_output_dir=None,
                 *, before_write=None, implicit_raw=False, rollback=None):
        self.before_write = before_write
        self.rollback = rollback
        self.implicit_raw = implicit_raw or raw_output_dir is None
        # Keep the original positional project_root argument working.
        self.project_root = Path(project_root).resolve() if project_root else Path(__file__).resolve().parents[1]
        self.output_dir = self._rooted(output_dir if output_dir is not None else config.OUTPUT_DIR)
        self.raw_output_dir = self._rooted(raw_output_dir) if raw_output_dir is not None else (self._rooted(config.RAW_OUTPUT_DIR) if output_dir is None else None)

    def _rooted(self, value):
        path = Path(value)
        return path.resolve() if path.is_absolute() else (self.project_root/path).resolve()

    def _dataset(self, root, dataset_name):
        if not valid_dataset_name(dataset_name):
            raise ValueError('Dataset name must be a safe directory name')
        return dataset_path(root, dataset_name)

    @staticmethod
    def parse_specs(specs: Union[List[Union[int, str]], str, int], *, available_ids=None) -> Set[int]:
        """Validate every ID and inclusive range before planning any moves."""
        try:
            intervals = tile_ranges(specs)
        except ValueError as error:
            raise ValueError(tr(_INVALID_IDS)) from error
        ids = set()
        for low, high in intervals:
            if available_ids is not None and high - low + 1 > len(available_ids):
                raise ValueError(tr(_MISSING_IDS))
            for ident in range(low, high + 1):
                if available_ids is not None and ident not in available_ids:
                    raise ValueError(tr(_MISSING_IDS))
                ids.add(ident)
        return ids

    def exclude(self, dataset_name: str, tile_specs: List[Union[int, str]]) -> int:
        return self._move(dataset_name, tile_specs, restore=False)

    def restore(self, dataset_name: str, tile_specs: List[Union[int, str]]) -> int:
        return self._move(dataset_name, tile_specs, restore=True)

    def list_excluded(self, dataset_name):
        base = self._dataset(self.output_dir, dataset_name)
        excluded = dataset_path(base, 'excluded_tiles')
        return sorted(ident for ident, filename in self._filenames(base, dataset_name).items()
                      if dataset_path(excluded, filename).is_file())

    @staticmethod
    def _filenames(base, dataset_name):
        """Resolve stable IDs from the manifest or legacy filenames."""
        manifests = sorted((base/'overview').glob('*_tiles_coords.json'))
        if len(manifests) > 1:
            raise ValueError('Multiple dataset manifests found')
        result = {}
        if manifests:
            records = read_manifest(manifests[0]).get('tiles', [])
            for record in records:
                ident, filename = record.get('id'), record.get('filename')
                path = dataset_path(base, filename)
                match = re.fullmatch(r'[^/\\]+_tile_(\d+)\.png', filename)
                if path.parent != base or not isinstance(ident, int) or ident <= 0 or not match or int(match.group(1)) != ident or ident in result:
                    raise ValueError('Invalid tile filename or ID in manifest')
                result[ident] = filename
        else:
            for folder in (base, base/'excluded_tiles'):
                for path in folder.glob('*.png'):
                    match = re.fullmatch(re.escape(dataset_name)+r'_tile_(\d+)\.png', path.name)
                    if match:
                        result[int(match.group(1))] = path.name
        return result

    @staticmethod
    def _paired_raw(base, raw):
        """Both outputs of one preparation carry the same source, timestamp and tile map."""
        try:
            manifest = read_manifest(find_dataset_manifest(base))
            info = manifest.get('run_info')
            if not isinstance(info, dict) or not info.get('created_at'):
                return False
            source, settings = info.get('source'), info.get('settings')
            if not (isinstance(settings, dict) and settings.get('save_raw_tiles') is True
                    and isinstance(source, dict) and re.fullmatch('[0-9a-fA-F]{64}', str(source.get('sha256')))):
                return False
            return read_manifest(find_dataset_manifest(raw)) == manifest
        except (OSError, ValueError):
            return False

    def _move(self, dataset_name, tile_specs, restore, state=None):
        """Plan the batch first and roll back completed renames on failure."""
        base = self._dataset(self.output_dir, dataset_name)
        filenames = self._filenames(base, dataset_name)
        ids = self.parse_specs(tile_specs, available_ids=filenames)
        if not ids:
            return 0
        roots = [base]
        if self.raw_output_dir is not None:
            raw = self._dataset(self.raw_output_dir, dataset_name)
            if raw.is_dir() and raw != base:
                if self._paired_raw(base, raw):
                    roots.append(raw)
                elif not self.implicit_raw:
                    raise ValueError(tr(_UNPAIRED))
        # Move models only. Native crops and validity masks remain at the
        # stable paths referenced by the manifest.
        planned = []
        moved_ids = set()
        for ident in sorted(ids):
            filename = filenames[ident]
            for root in roots:
                active = dataset_path(root, filename)
                excluded = dataset_path(root, 'excluded_tiles/'+filename)
                source, destination = (excluded, active) if restore else (active, excluded)
                if not source.is_file():
                    if root == base and not destination.is_file():
                        raise ValueError(tr(_MISSING_IDS))
                    continue
                if destination.exists():
                    raise FileExistsError('Tile destination already exists: '+str(destination))
                if source.is_symlink():
                    raise ValueError('Tile files must not be symlinks')
                planned.append((source, destination))
                if root == base:
                    moved_ids.add(ident)
        if not planned and state is None:
            return 0
        if self.before_write:
            self.before_write(planned)
        with (ExitStack() if self.rollback is None else nullcontext(self.rollback)) as changes:
            for source, destination in planned:
                if not destination.parent.exists():
                    destination.parent.mkdir()
                    changes.callback(destination.parent.rmdir)
                # Both locations are inside the same checked dataset directory.
                changes.callback(_undo_move, source, destination, source.lstat())
                source.rename(destination)
            from src.black_tiles import exclusion_state, save_exclusion_state, pixel_revision
            from src.tile_edits import effective_tile_record
            if state is None:
                state = exclusion_state(base)
                manifests = sorted((base/'overview').glob('*_tiles_coords.json'))
                records = read_manifest(manifests[0])['tiles'] if manifests else []
                for record in records:
                    if record['id'] in moved_ids:
                        effective = effective_tile_record(base,record)
                        state['tiles'][str(record['id'])] = dict(
                            kind='restored' if restore else 'manual',revision=pixel_revision(base,effective))
            save_exclusion_state(base,state)
            # A project operation must also publish its history before these
            # moves become final. A standalone move ends with the sidecar.
            if self.rollback is None:
                changes.pop_all()
        return len(moved_ids)

    def exclude_black(self, dataset_name, progress=None, cancelled=None):
        """Exclude exact-zero native tiles while retaining their bytes and IDs."""
        from src.black_tiles import inspect_black_tiles, save_exclusion_state
        base = self._dataset(self.output_dir,dataset_name)
        ids,state = inspect_black_tiles(base,progress,cancelled)
        count = self._move(dataset_name,ids,restore=False,state=state) if ids else 0
        if not ids:
            if self.before_write:
                self.before_write([])
            save_exclusion_state(base,state)
        return dict(count=count,tile_ids=ids)
