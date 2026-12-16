from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PROTOTYPE_ROOT = Path(__file__).resolve().parents[1]
B01_RUN_DEFAULT = REPO_ROOT / "outputs" / "b01-depth" / "b01_main_fp32_20261216"
B02_OUTPUT_ROOT = REPO_ROOT / "outputs" / "b02-depth-refinement"
RESEARCH_DIR = REPO_ROOT / "research" / "spatial" / "freeze-motion"
LIBRARY_DIR = Path(r"G:\NRK-Spatial\ML-SHARP\test-library\images")

SAMPLE_IDS = ["10", "02", "06", "19", "20", "09"]
SAMPLE_DIRS = {
    "10": "10_portrait_by_car",
    "02": "02_macro_pine_droplets",
    "06": "06_architecture_blue_sky",
    "19": "19_flash_facecream_portrait",
    "20": "20_flash_dorm_portrait",
    "09": "09_christmas_room",
}
SAMPLE_FILES = {
    "10": "10_portrait_by_car.jpg",
    "02": "02_macro_pine_droplets.jpg",
    "06": "06_architecture_blue_sky.jpg",
    "19": "19_flash_facecream_portrait.jpg",
    "20": "20_flash_dorm_portrait.jpg",
    "09": "09_christmas_room.jpg",
}

ALGORITHM_IDS = ["R0", "R1", "R2", "R3", "R4", "R5"]
ALGORITHM_NAMES = {
    "R0": "B-01 aligned depth (reference)",
    "R1": "Bilinear upsampling of depth_raw",
    "R2": "Bicubic upsampling of depth_raw",
    "R3": "Self-guided filter (luma guide)",
    "R4": "Joint bilateral filter (RGB guide)",
    "R5": "Median filter (3x3)",
}
ALGORITHM_PARAMS = {
    "R0": {},
    "R1": {"mode": "bilinear", "align_corners": False},
    "R2": {"mode": "bicubic", "align_corners": False},
    "R3": {"radius": 4, "eps": 1e-4, "kernel": "7x7 box (radius 3)"},
    "R4": {"radius": 2, "sigma_rgb": 0.08, "sigma_space": 1.5},
    "R5": {"radius": 1, "kernel": "3x3"},
}
ALGORITHM_PARAM_NOTES = {
    "R3": "Self-guided filter on depth normalized to [0,1] with RGB luma as guide; radius=4, eps=1e-4.",
    "R4": "Joint bilateral on normalized depth; RGB distance sigma_rgb=0.08 (0..1 luma channels, 3-channel L2), spatial sigma_space=1.5 px, radius=2 (5x5).",
    "R5": "3x3 median of normalized depth (reflect padding).",
}

# ROI centers are fractions of the aligned image size; boxes are clamped to image bounds.
ROI_SPECS = {
    "10": [
        {"roi_id": "roi1_hair_face_edge", "center": (0.48, 0.40), "size": 640, "focus": "hair/face edge against strong bokeh"},
        {"roi_id": "roi2_car_bokeh_boundary", "center": (0.24, 0.40), "size": 640, "focus": "car/bokeh background and foreground boundary"},
    ],
    "02": [
        {"roi_id": "roi1_branch_needles", "center": (0.52, 0.26), "size": 640, "focus": "branch and needle edges against bokeh"},
        {"roi_id": "roi2_droplets_detail", "center": (0.52, 0.62), "size": 640, "focus": "water droplets and fine needle details"},
    ],
    "06": [
        {"roi_id": "roi1_arch_columns", "center": (0.45, 0.56), "size": 640, "focus": "arch/column straight edges and wall planes"},
        {"roi_id": "roi2_spire_sky", "center": (0.42, 0.18), "size": 640, "focus": "thin spire against sky"},
    ],
    "19": [
        {"roi_id": "roi1_face_cream", "center": (0.56, 0.38), "size": 640, "focus": "face cream, hair and background boundary"},
        {"roi_id": "roi2_jacket_desk", "center": (0.46, 0.72), "size": 640, "focus": "jacket/bottle/desk object edges"},
    ],
    "20": [
        {"roi_id": "roi1_face_shelf", "center": (0.50, 0.38), "size": 640, "focus": "face/hand edge against shelf background"},
        {"roi_id": "roi2_books_shelf", "center": (0.32, 0.20), "size": 640, "focus": "books and shelf object edges"},
    ],
    "09": [
        {"roi_id": "roi1_tree_wall", "center": (0.42, 0.32), "size": 640, "focus": "tree branches/needles against wall"},
        {"roi_id": "roi2_sled_gifts", "center": (0.30, 0.72), "size": 640, "focus": "foreground sled/gift arrangement"},
    ],
}

REPROJECTION_PARAMS = {
    "work_height": 720,
    "vfov_deg": 50.0,
    "depth_map": "B-01 relative inverse depth (larger = nearer); p1..p99 linearly mapped to inverse depth 1/Z_far..1/Z_near; Z near=1.0, Z far=10.0 scene units (not metres). Values clipped to p1..p99.",
    "z_near": 1.0,
    "z_far": 10.0,
    "anchor": "median Z of central 30% x 30% crop of the R0 work-resolution depth; orbit radius = anchor depth, camera aims at anchor.",
    "views_deg": [0.0, 1.0, -1.0, 2.0, -2.0, 4.0, -4.0],
    "conflict_rel_anchor": 0.05,
    "hole_classes": "border-connected holes; interior components area<=4 px = sampling; interior components area>4 px = disocclusion_or_tearing",
    "camera_pose": "C=(R*sin(theta),0,Z_anchor*(1-cos(theta))), forward=(-sin(theta),0,cos(theta)), right=normalize(cross(forward,(0,-1,0))), up=cross(right,forward), R_c2w=[right,up,forward] as columns.",
}

BUDGET_GIB = 3.0
