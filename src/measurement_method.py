"""Method identity shared by extraction and lightweight project readers."""

LOCAL_OTSU_METHOD = 'native-valid-v2'


def uses_current_method(run):
    """Corrections inherit the root extraction mode and may retain untouched objects."""
    # Exact manual publications bypass thresholding, including in older projects.
    return (run.get('labels_mode') == 'exact_training_masks'
            or run.get('local_otsu_method') == LOCAL_OTSU_METHOD)
