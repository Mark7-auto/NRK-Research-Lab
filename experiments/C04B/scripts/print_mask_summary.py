import csv
from pathlib import Path

rows = list(csv.DictReader(open(r'G:\NRK-Spatial\experiments\C04B\data\C04B_RENDER_BENCHMARK.csv', encoding='utf-8-sig')))
print('=== 3% h_right T0..T4 real WebGL dual-bg mask ===')
for s in ['test_10_portrait', 'test_02_macro', '06_architecture_blue_sky', 'heic_landscape', 'heic_portrait']:
    sub = [r for r in rows if r['sample'] == s and r['viewport'] == 'desktop_1264x805' and r['name'].startswith('cmp3pct_')]
    line = ' | '.join(
        f"{r['traj']}:ach={float(r['achieved'])*100:.2f}% edge={r['boundaryExposedPct']}% hole={r['internalHolePct']}%"
        for r in sub
    )
    print(f"{s}: {line}")

print('\n=== T0 vs T4safe (h_right 2/3/4/6% & v_up 3%) real WebGL dual-bg mask ===')
for s in ['test_10_portrait', 'test_02_macro', '06_architecture_blue_sky', 'heic_landscape', 'heic_portrait']:
    print(f'--- {s} ---')
    for nm in ['base_F0', 'base_F1exact', 'T0_h_right_2pct', 'T4safe_h_right_2pct', 'T0_h_right_3pct', 'T4safe_h_right_3pct', 'T0_h_right_4pct', 'T4safe_h_right_4pct', 'T0_h_right_6pct', 'T4safe_h_right_6pct', 'T0_v_up_3pct', 'T4safe_v_up_3pct']:
        m = [r for r in rows if r['sample'] == s and r['viewport'] == 'desktop_1264x805' and r['name'] == nm]
        if m:
            r = m[0]
            print(f"  {nm:22s}: ach={float(r['achieved'])*100:5.2f}% rot={float(r['rot_deg']):5.2f}° edge={r['boundaryExposedPct']:>6s}% hole={r['internalHolePct']:>5s}% semi={r['semiTransparentPct']:>5s}% hf={r['hfLapVarRatio']}")
