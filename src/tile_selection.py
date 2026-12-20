"""Check dataset names and range syntax without loading imaging dependencies."""
import re


INVALID_IDS = 'Enter positive tile IDs separated by commas. Use a hyphen for ranges, such as 4, 12-18.'


def valid_dataset_name(name):
    return (isinstance(name, str) and bool(name.strip()) and name not in ('.', '..')
            and not any(char in name for char in '/\\:\0'))


def tile_ranges(specs):
    """Return interval bounds only. Expansion requires the dataset's actual IDs."""
    if isinstance(specs, (str, int)):
        specs = [specs]
    if not isinstance(specs, (list, tuple, set)):
        raise ValueError(INVALID_IDS)
    ranges = []
    for item in specs:
        if not isinstance(item, (str, int)) or isinstance(item, bool):
            raise ValueError(INVALID_IDS)
        for token in str(item).split(','):
            match = re.fullmatch(r'([0-9]+)(?:\s*-\s*([0-9]+))?', token.strip())
            if not match:
                raise ValueError(INVALID_IDS)
            try:
                low, high = sorted((int(match[1]), int(match[2] or match[1])))
            except ValueError as error:
                raise ValueError(INVALID_IDS) from error
            if low <= 0:
                raise ValueError(INVALID_IDS)
            ranges.append((low, high))
    return ranges
