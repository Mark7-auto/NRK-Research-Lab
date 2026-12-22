"""Build overview sheets for the absolute-angle P0 sweep."""
import c04a_common as c
from make_overview_sheets import sheet

FIG = c.EXP / "figures"


def main():
    for sample in c.SAMPLES:
        def f(name):
            return c.RENDERS / f"{sample}__{name}.png"

        # horizontal 0-6 deg
        row1 = [("初始 0°", f("base"))] + [(f"左 {d}°", f(f"sweep_h_left_{d}deg")) for d in ("1", "2", "3", "5", "6")]
        row2 = [("初始 0°", f("base"))] + [(f"右 {d}°", f(f"sweep_h_right_{d}deg")) for d in ("1", "2", "3", "5", "6")]
        sheet(row1 + row2, 6, FIG / f"{sample}__sweep_h_0_6deg.png", title=f"{sample} 水平环绕 0–6°")
        # horizontal 8/12
        row1 = [("初始 0°", f("base")), ("左 8°", f("sweep_h_left_8deg")), ("左 12°", f("sweep_h_left_12deg")),
                ("右 8°", f("sweep_h_right_8deg")), ("右 12°", f("sweep_h_right_12deg"))]
        sheet(row1, 5, FIG / f"{sample}__sweep_h_8_12deg.png", title=f"{sample} 水平环绕 8°/12°")
        # vertical 0-6 deg
        row1 = [("初始 0°", f("base"))] + [(f"上仰 {d}°", f(f"sweep_v_pitchpos_{d}deg")) for d in ("1", "2", "3", "5", "6")]
        row2 = [("初始 0°", f("base"))] + [(f"下俯 {d}°", f(f"sweep_v_pitchneg_{d}deg")) for d in ("1", "2", "3", "5", "6")]
        sheet(row1 + row2, 6, FIG / f"{sample}__sweep_v_0_6deg.png", title=f"{sample} 垂直环绕 0–6°")
        row1 = [("初始 0°", f("base")), ("上仰 8°", f("sweep_v_pitchpos_8deg")), ("上仰 12°", f("sweep_v_pitchpos_12deg")),
                ("下俯 8°", f("sweep_v_pitchneg_8deg")), ("下俯 12°", f("sweep_v_pitchneg_12deg"))]
        sheet(row1, 5, FIG / f"{sample}__sweep_v_8_12deg.png", title=f"{sample} 垂直环绕 8°/12°")


if __name__ == "__main__":
    main()
