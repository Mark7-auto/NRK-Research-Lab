"""Fixed B-03A configuration derived from the B-02.6 baseline."""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
B01_RUN_ID = "b01_main_fp32_20261216"
B01_RUN_ROOT = REPO_ROOT / "outputs" / "b01-depth" / B01_RUN_ID
B02_PARAMS_PATH = REPO_ROOT / "outputs" / "b02-depth-refinement" / "b02_refine_20261216b" / "params.json"
B026_PARAMS_PATH = REPO_ROOT / "research" / "spatial" / "freeze-motion" / "B026_PARAMETERS.json"
LIBRARY_DIR = Path(r"F:\ML-SHARP\test-library\images")
LIBRARY_MANIFEST = Path(r"F:\ML-SHARP\test-library\manifest.json")
OUTPUT_ROOT = REPO_ROOT / "outputs" / "b03a-freeze-motion"
RESEARCH_DIR = REPO_ROOT / "research" / "spatial" / "freeze-motion"
FFMPEG_DEFAULT = Path(
    r"F:\ML-SHARP\workspace\.venv-cuda\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe"
)

SAMPLE_FILES = {
    "10": "10_portrait_by_car.jpg",
    "19": "19_flash_facecream_portrait.jpg",
    "06": "06_architecture_blue_sky.jpg",
    "02": "02_macro_pine_droplets.jpg",
    "09": "09_christmas_room.jpg",
    "20": "20_flash_dorm_portrait.jpg",
}
SAMPLE_DIRS = {
    "10": "10_portrait_by_car",
    "19": "19_flash_facecream_portrait",
    "06": "06_architecture_blue_sky",
    "02": "02_macro_pine_droplets",
    "09": "09_christmas_room",
    "20": "20_flash_dorm_portrait",
}
SAMPLE_NAMES = {
    "10": "portrait_by_car",
    "19": "flash_facecream_portrait",
    "06": "architecture_blue_sky",
    "02": "macro_pine_droplets",
    "09": "christmas_room",
    "20": "flash_dorm_portrait",
}
CORE_SAMPLES = ["10", "19", "06"]
SUPP_SAMPLES = ["02", "09", "20"]
ALL_SAMPLES = CORE_SAMPLES + SUPP_SAMPLES

VARIANTS = {
    "M1": {"target": 0.005, "code": "005", "label": "0.5%", "samples": CORE_SAMPLES},
    "M2": {"target": 0.010, "code": "010", "label": "1.0%", "samples": ALL_SAMPLES},
    "M3": {"target": 0.015, "code": "015", "label": "1.5%", "samples": CORE_SAMPLES},
    "M4": {"target": 0.020, "code": "020", "label": "2.0%", "samples": CORE_SAMPLES},
}

DEPTH_SHORT = 720
CROP_FACTOR = 1.05
PRE_SHORT = int(round(DEPTH_SHORT * CROP_FACTOR))
VFOV_DEG = 50.0
DEPTH_MAPPING = "D3_LOG"
ANCHOR_STRATEGY = "A1"
RENDER_METHOD = "P1"
FPS = 30
FRAME_COUNT = 90
DURATION_S = 3.0
CRF = 17
PRESET = "medium"
FFPROBE_FRAME_TOLERANCE = 0.02
KEYFRAME_INDICES = [0, 22, 45, 67, 89]
CENTER_FRAME = 45

VIDEO_COLUMNS = [
    "video_id", "sample_id", "sample_name", "variant", "target_parallax_pct",
    "sample_file", "input_sha256", "input_width", "input_height",
    "pre_width", "pre_height", "video_width", "video_height",
    "crop_factor_requested", "crop_factor_x_actual", "crop_factor_y_actual",
    "crop_x0", "crop_y0", "crop_x1", "crop_y1",
    "depth_raw_shape", "depth_pre_shape", "depth_mapping", "anchor_strategy",
    "anchor_depth", "anchor_world_x", "anchor_world_y", "anchor_world_z",
    "render_method", "theta_max_deg", "theta_min_deg", "theta_max_positive_deg",
    "solver_reached", "solver_iterations", "actual_parallax_full_fraction",
    "actual_parallax_visible_fraction", "actual_parallax_visible_pct",
    "ffmpeg_version", "codec", "pix_fmt", "color_range", "color_space", "color_primaries", "color_transfer",
    "fps_requested", "fps_actual", "frame_count", "duration_s",
    "render_mean_ms", "render_median_ms", "render_p95_ms", "render_total_s",
    "encode_total_s", "end_to_end_s", "process_peak_ram_mb", "gpu_name", "gpu_backend",
    "video_bytes", "video_sha256", "ffmpeg_exit_code",
    "center_mae_rgb", "center_psnr_db", "center_coverage",
    "frame45_decode_mae_rgb", "frame45_decode_max_abs",
    "audio_tracks", "encoded_metadata_raw",
]

FRAME_COLUMNS = [
    "video_id", "sample_id", "variant", "target_parallax_pct", "frame_index", "time_s",
    "t", "s", "theta_deg", "camera_C_x", "camera_C_y", "camera_C_z",
    "rotation_axis", "rotation_angle_deg", "R00", "R01", "R02", "R10", "R11", "R12", "R20", "R21", "R22",
    "target_parallax_full_fraction", "actual_parallax_full_fraction",
    "actual_parallax_visible_fraction", "actual_parallax_visible_pct",
    "anchor_pixel_x", "anchor_pixel_y", "anchor_drift_px", "anchor_in_frame",
    "render_ms", "uncovered_full", "border_full", "internal_full",
    "uncovered_crop", "border_crop", "internal_crop", "covered_crop",
    "sharpness_crop", "conflict_crop", "video_width", "video_height",
]
