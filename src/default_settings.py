"""Versioned factory settings, independent of projects and mutable config.

Change the corresponding catalog version when changing factory behavior.
Values are immutable; callers receive a separate dict for editable state.
"""
from types import MappingProxyType


DEFAULTS_VERSION = 4
AI_HELP_DEFAULTS = MappingProxyType({
    'version': 3,
    'model': 'gpt-5.6-terra',
    'model_label': 'GPT-5.6 Terra',
    'embedding_model': 'text-embedding-3-small',
    'embedding_dimensions': 512,
    'embedding_rate': 20,
    'hybrid': True,
    'history_turns': 3,
    'max_steps': 8,
    'image_token_reserve': 8192,
    'budget_usd': 20,
    'reserve_usd': 2,
    'warn_usd': (10, 15),
    'max_output_tokens': 1500,
    'question_length': 1200,
    'input_bytes': 40000,
    # Standard tier, nanodollars per token, default 30-minute cache lifetime.
    'input_rate': 2000,
    'cached_input_rate': 200,
    'cache_write_rate': 2500,
    'output_rate': 12000,
})
AUTO_PROTECTION = MappingProxyType({
    'version': 1,
    'high_factor': 0.25,
    'low_factor': 0.20,
    'anchor_area': 100,
    'aspect': 3.0,
})
EDITOR_DEFAULTS_VERSION = 3
EDITOR_DEFAULTS = MappingProxyType({
    'erase_radius': 60,
    'paint_radius': 3,
    'background_radius': 12,
    'gamma': 1.0,
})
MASK_EDITOR_DEFAULTS_VERSION = 1
MASK_EDITOR_DEFAULTS = MappingProxyType({
    'connection_width': 3,
    'brush_width': 7,
    'search_margin': 48,
    'path_intensity_weight': 4.0,
    'max_route_pixels': 1_000_000,
    'max_editor_pixels': 32_000_000,
})
RANDOM_SEED = 42
MODEL_DEFAULTS_VERSION = 2
MODEL_DEFAULTS = MappingProxyType({
    'seed': RANDOM_SEED,
    'forest_tree_count': 200,
    'split_mode': 'group',
    # Candidate order also resolves ties. The first combination is used with
    # cross-validation off.
    'split_criteria': ('gini', 'entropy'),
    'tree_candidate_limits': ((3, 2), (5, 2), (8, 5), (3, 5)),  # depth, leaf size
    'forest_candidate_limits': (('sqrt', None, 2), ('sqrt', 5, 2),
                                (None, None, 2), ('sqrt', None, 5)),  # features, depth, leaf size
})
PIXEL_SEGMENTATION_DEFAULTS_VERSION = 2
# Persisted feature schema is independent of changes to training defaults.
PIXEL_FEATURE_VERSION = 1
PIXEL_SEGMENTATION_DEFAULTS = MappingProxyType({
    'seed': RANDOM_SEED,
    'local_radii': (2, 6),
    'background_margin': 8,
    'samples_per_label': 4096,
    'max_tile_pixels': 32_000_000,
})
APPEARANCE_DEFAULTS_VERSION = 1
APPEARANCE_DEFAULTS = MappingProxyType({
    'button_colors': True,
})
ANNOTATION_DEFAULTS_VERSION = 6
TILE_PAIR_DEFAULTS_VERSION = 1
TILE_PAIR_DEFAULTS = MappingProxyType({
    'compare_tile_pixels': False,
    'confirm_on_both_tiles': False,
})
SYNTHETIC_DEFAULTS_VERSION = 1
SYNTHETIC_DEFAULTS = MappingProxyType({
    'auto_add': False, 'width': 1500, 'height': 1500, 'min_side': 32, 'max_side': 4096,
    'count': 1, 'max_count': 10000, 'seed': 42, 'max_seed': 2147483647,
    'mode': 'add', 'max_layers': 64, 'max_layer_pixels': 128_000_000, 'alpha': .5, 'axis_fraction': .5,
    'crossing_angle': 60, 'crossing_probability': 1.0, 'angle_range': (-180, 180),
    'gain': 1.0, 'min_gain': 0.1, 'max_gain': 3.0, 'gain_jitter': 0.0,
    'random_count': (2, 5), 'placement_attempts': 64, 'angle_tolerance_deg': 5.,
})
SEGMENTATION_TRAINING_DEFAULTS_VERSION = 1
SEGMENTATION_TRAINING_DEFAULTS = MappingProxyType({
    'device': 'cpu', 'epochs': 10, 'patience': 3, 'learning_rate': 0.0001, 'seed': RANDOM_SEED,
})
ANNOTATION_DEFAULTS = MappingProxyType({
    'annotate_native_tiles': False,
    'export_native_dataset': False,
    'region_size': 2048,
    'max_region_side': 4096,
    'max_sam_pixels': 4_194_304,
    'max_proposal_pixels': 128 * 1024**2,
    'brush_width': 7,
    'max_undo_bytes': 128 * 1024**2,
    'sam_device': 'cpu',
    'sam_profile': 'vit_b',
    'sam_auto_preview': True,
    'sam_mask_visible': True,
    'sam_mask_opacity': 70,
    'amg_points_per_side': 16,
    'amg_points_per_batch': 4,
    'max_proposals': 256,
})
MICROSCOPY_DEFAULTS_VERSION = 1
MICROSCOPY_DEFAULTS = MappingProxyType({
    'object_kind': 'nucleus',
    'percentile_contrast': True,
    'contrast_percentiles': (1.0, 99.8),
    'sam_profile': 'vit_b_lm',
})
FIBER_DEFAULTS_VERSION = 1
FIBER_DEFAULTS = MappingProxyType({
    'step': 2,
    'radius': 32,
    'max_step': 100,
    'max_radius': 512,
    'max_vertices': 10_000,
    'max_crop_pixels': 4_000_000,
    'max_skeleton_pixels': 50_000,
    'max_sections': 25_000,
    'max_strip_pixels': 4_000_000,
    'orientation_bins': 36,
})
ROI_DEFAULTS_VERSION = 1
ROI_DEFAULTS = MappingProxyType({
    'width': 1,
    'interpolation': 'bilinear',
    'color': '#16b69a',
})
TIFF_VIEW_DEFAULTS_VERSION = 1
TIFF_VIEW_DEFAULTS = MappingProxyType({
    'preview_side': 2400,
    'preview_sides': (2400, 4000, 6000),
    'region_pixels': 36_000_000,
})
TILE_VIEW_DEFAULTS_VERSION = 2
TILE_VIEW_DEFAULTS = MappingProxyType({
    'mode': 'auto',
    'native_pixels': 32_000_000,
    'exclude_boundary_tiles': True,
})
STRAIGHT_SHIFT_FIELDS = ('straight_shift_left', 'straight_shift_right')
FACTORY_DEFAULTS = MappingProxyType({
    'target_size': 1500,
    'search_window_end': None,  # Derive the exclusive edge from the tile size.
    'straight_shift_left': None,
    'straight_shift_right': 0,
    'overview_size': 6000,
    'save_raw_tiles': False,
    'enable_animations': False,
    'channel': 0,
    'plane': 0,
    'pixel_size_um': None,
    'bilateral_d': 9,
    'bilateral_sigma_color': 45,
    'bilateral_sigma_space': 15,
    'tophat_radius': 85,
    'gamma': 1.2,
    'otsu_safety_factor': 0.25,
    'auto_protection': False,
    'bridge_kernel_size': 17,
    'buffer_kernel_size': 5,
    'tier2_threshold_factor': 0.70,
    'min_clean_threshold': 25,
    'min_sub_object_area': 30,
    'min_corridor_width': 15,
    'oversized_policy': 'preserve',
    'seam_repulsion_power': 1.5,
    'save_coverage_masks': False,
    'animation_max_trial_frames': 24,
    'enable_bilateral': True,
    'enable_tophat': True,
    'enable_gamma': True,
    'enable_closing': True,
    'enable_dilation': True,
})


def factory_defaults():
    """Return editable settings without exposing the factory baseline."""
    return dict(FACTORY_DEFAULTS)
