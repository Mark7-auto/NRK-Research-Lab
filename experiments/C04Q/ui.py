from pathlib import Path
D=Path(__file__).resolve().parent
A=D.parents[1]/'ML-SHARP/workspace/vendor/ML-Sharp-QNN/app'
V=A/'src/main/assets/viewer'
def read(name):return (D/'before'/name).read_text(encoding='utf8')
s=read('controls.js')
def edit(a,b):
 global s
 assert s.count(a)==(2 if '<h1>' in a else 1),a
 s=s.replace(a,b)
edit('    VirtualCamera,','    VirtualCamera, ROUTES,')
edit('        \'    <button id="nrk-auto-toggle"',"""        '    <button id="nrk-route" type="button"></button>',
        '    <button id="nrk-auto-toggle" """.rstrip())
edit('    const autoToggle =',"""    const routeButton = document.getElementById('nrk-route');
    const autoToggle =""")
edit('    function hintText() {',"""    function hintText() {
        if (controller.route !== 'orbit') return '上下滑进退 · 左右微调 · 关闭自动可定格';""")
edit("        modeToggle.textContent =", """        const flying = controller.route !== 'orbit';
        routeButton.textContent = '路线 · ' + ROUTES[controller.route];
        routeButton.classList.toggle('nrk-on', flying);
        modeToggle.hidden = flying;
        modeToggle.textContent =""")
edit("    autoToggle.addEventListener('click', (e) => {","""    routeButton.addEventListener('click', (e) => {
        e.stopPropagation();
        if (!controller.nearDepth) {
            showHint(2300, sampleInfo.status === 'loading' ? '正在读取场景深度' : '可用深度不足，保留环绕');
            return;
        }
        const routes = Object.keys(ROUTES);
        const next = routes[(routes.indexOf(controller.route) + 1) % routes.length];
        if (controller.gyroEnabled) disableGyro();
        controller.setRoute(next);
        refreshButtons();
        showHint(2600);
    });

    autoToggle.addEventListener('click', (e) => {""")
edit('        const pct =',"""        if (controller.route !== 'orbit') {
            showHint(1800, '飞行距离 · ' + AUTO_PRESET_LABELS[next]);
            return;
        }
        const pct =""")
edit("                if (panButton || singleMode === 'pan') {","""                if (controller.route !== 'orbit') {
                    controller.scrub(-dy * 1.7 / canvas.clientHeight, dx * 2 / canvas.clientWidth);
                } else if (panButton || singleMode === 'pan') {""")
edit('''                controller.panByPixels(g.mid.x - lastMid.x, g.mid.y - lastMid.y, canvas.clientHeight || window.innerHeight);
                controller.zoomByScale(g.dist / lastDist);''','''                if (controller.route !== 'orbit') {
                    controller.scrub(Math.log(g.dist / lastDist), 2 * (g.mid.x - lastMid.x) / canvas.clientWidth);
                } else {
                    controller.panByPixels(g.mid.x - lastMid.x, g.mid.y - lastMid.y, canvas.clientHeight || window.innerHeight);
                    controller.zoomByScale(g.dist / lastDist);
                }''')
edit('        controller.zoomByScale(Math.exp(-e.deltaY * 0.0015));',"""        if (controller.route !== 'orbit') controller.scrub(-e.deltaY * .0015);
        else controller.zoomByScale(Math.exp(-e.deltaY * 0.0015));""")
edit("            '<h1>预览操作</h1>',","""            '<h1>预览操作</h1>',
            '<div class="control-item"><span class="control-action">路线</span><span class="control-key">环绕 / 推进 / 低飞 / 升起</span></div>',
            '<div class="control-item"><span class="control-action">飞行时</span><span class="control-key">上下滑或捏合进退，左右微调</span></div>',""")
(V/'controls.js').write_text(s,encoding='utf8')
s=read('controls.css')+"""
#nrk-tools button[hidden] { display: none; }
@media (orientation: landscape) and (max-height: 450px) {
    html:not(.nrk-collapsed) #nrk-dock { flex-direction: row-reverse; align-items: flex-end; justify-content: flex-end; }
    #nrk-tools { flex: 1; }
    #nrk-joystick-base { flex-shrink: 0; }
}
"""
(V/'controls.css').write_text(s,encoding='utf8')
s=read('build.gradle.kts')
edit('versionCode = 3','versionCode = 4')
edit('versionName = "1.2.2"','versionName = "1.3.0-preview"')
(A/'build.gradle.kts').write_text(s,encoding='utf8')

