from pathlib import Path
D=Path(__file__).resolve().parent
A=D.parents[1]/'ML-SHARP/workspace/vendor/ML-Sharp-QNN/app'
V=A/'src/main/assets/viewer'
def get(name):return (D/'before'/name).read_text(encoding='utf-8')
def change(old,new):
 global s
 assert s.count(old)==1,old
 s=s.replace(old,new)
s=get('virtual-camera.js')
change('export const AUTO_PERIOD_SEC', '''export const ROUTES = { orbit: '环绕', push: '推进', low: '低飞', rise: '升起' };
const FLIGHT_RANGE = { light: .23, natural: .40, strong: .58 };

// Conservative depth scale from visible splats. Avoid using the fixed orbit radius.
export function flightDepth(samples, pose, view) {
    const depths = [];
    if (!samples) return 0;
    for (let i = 0; i + 2 < samples.length; i += 3) {
        const p = projectPoint(pose, view, samples[i], samples[i+1], samples[i+2]);
        if (p && Math.abs(p.u) <= 1 && Math.abs(p.v) <= 1 && Number.isFinite(p.depth)) depths.push(p.depth);
    }
    if (depths.length < 32) return 0;
    depths.sort((a,b) => a-b);
    return Math.min(depths[Math.floor(depths.length * .05)], 1.3 * depths[Math.floor(depths.length * .01)]);
}

export const AUTO_PERIOD_SEC''')
change('        this.samples = options.samples || null;', '''        this.samples = options.samples || null;
        this.route = 'orbit';
        this.nearDepth = flightDepth(this.samples, this.initialPose, this.view);
        this.progress = 0;
        this.travelSign = 1;
        this.steering = 0;
        this.transition = null;''')
change('    setSamples(samples) {','''    _blendRoute() {
        this.transition = { from: clonePose(this.currentPose), time: 0 };
    }

    setRoute(route) {
        if (!Object.hasOwn(ROUTES, route) || route === this.route) return;
        if (route !== 'orbit' && !this.nearDepth) return;
        this._blendRoute();
        if (this.route === 'orbit' || route === 'orbit') {
            this.recenterState.active = false;
            this._finishRecenter();
            this.progress = this.steering = 0;
            this.travelSign = 1;
            this.autoIntensity = 0;
        }
        if (route !== 'orbit') {
            this.setGyroEnabled(false);
            this.gyroFade = null;
        }
        this.route = route;
    }

    scrub(delta, turn = 0) {
        if (this.route === 'orbit') return;
        this.progress = clamp(this.progress + delta, 0, 1);
        this.steering = clamp(this.steering + turn, -1, 1);
        if (delta) this.travelSign = Math.sign(delta);
        this.autoIdleTimer = 0;
    }

    _flightPose(step) {
        if (this.joystickActive) this.scrub(-this.joyY * step * .6, this.joyX * step);
        if (this.interacting || !this.autoEnabled || this.transition) {
            this.autoIdleTimer = 0;
        } else {
            this.autoIdleTimer += step;
            if (this.autoIdleTimer > AUTO_RESUME_DELAY_SEC) {
                const ramp = smoothstep01((this.autoIdleTimer - AUTO_RESUME_DELAY_SEC) / .45);
                // Invert the ease curve so resuming from a manual position never jumps.
                let phase = Math.acos(1 - 2 * this.progress) / Math.PI;
                phase += this.travelSign * step * ramp / 5;
                if (phase >= 1 || phase <= 0) {
                    phase = phase >= 1 ? 2 - phase : -phase;
                    this.travelSign *= -1;
                }
                this.progress = (1 - Math.cos(Math.PI * phase)) / 2;
            }
        }
        const pose = clonePose(this.initialPose);
        const f = forwardVec(pose.angles), r = rightVec(pose.angles), up = upVec(f, r);
        const distance = this.nearDepth * FLIGHT_RANGE[this.preset] * this.progress;
        const { tanH, tanV } = viewTans(this.view);
        const slope = this.route === 'low' ? -.24 : this.route === 'rise' ? .32 : 0;
        const height = distance * slope * Math.min(tanV, .65);
        const side = distance * (.12 * this.steering + (this.route === 'low' ? .16 : 0)) * Math.min(tanH, .6);
        for (const [i, key] of ['x','y','z'].entries()) {
            pose.position[key] += f[i] * distance + up[i] * height + r[i] * side;
        }
        pose.angles.x = clamp(pose.angles.x - Math.atan2(height, this.nearDepth * 1.8) / DEG, -MAX_PITCH, MAX_PITCH);
        pose.angles.y += Math.atan2(side, this.nearDepth * 1.8) / DEG;
        return pose;
    }

    setSamples(samples) {
        this.nearDepth = flightDepth(samples, this.initialPose, this.view);
        if (!this.nearDepth) this.setRoute('orbit');''')
change('        this.preset = name;',"""        if (this.route !== 'orbit') this._blendRoute();
        this.preset = name;""")
change('        this.horizontalFov = h;',"""        this.horizontalFov = h;
        if (this.route !== 'orbit') this._blendRoute();
        this.nearDepth = flightDepth(this.samples, this.initialPose, this.view);
        if (!this.nearDepth) this.setRoute('orbit');""")
change('            if (this.gyroEnabled) return;',"""            this.setRoute('orbit');
            if (this.gyroEnabled) return;""")
change('    recenter() {',"""    recenter() {
        if (this.route !== 'orbit') {
            this._blendRoute();
            this.progress = this.steering = this.autoIdleTimer = 0;
            this.travelSign = 1;
            return;
        }""")
change('        if (this.joystickActive && !this.recenterState.active) {',"""        if (this.route === 'orbit' && this.joystickActive && !this.recenterState.active) {""")
change('        const autoWanted = this.autoEnabled',"""        const autoWanted = this.route === 'orbit' && this.autoEnabled""")
change('            this.autoIdleTimer = 0;\n        }\n\n        this._updateGyro(step);\n        this.currentPose = this._computeOutput();',"""            if (this.route === 'orbit') this.autoIdleTimer = 0;
        }

        this._updateGyro(step);
        const next = this.route === 'orbit' ? this._computeOutput() : this._flightPose(step);
        if (this.transition) {
            const tr = this.transition;
            tr.time += step;
            const t = smoothstep01(Math.min(1, tr.time / .48));
            for (const key of ['x','y','z']) {
                next.position[key] = lerp(tr.from.position[key], next.position[key], t);
                next.angles[key] = lerp(tr.from.angles[key], next.angles[key], t);
            }
            if (t >= 1) this.transition = null;
        }
        this.currentPose = next;""")
change('            mode: this.gyroEnabled ?',"""            route: this.route, progress: this.progress, nearDepth: this.nearDepth,
            mode: this.gyroEnabled ?""")
(V/'virtual-camera.js').write_text(s,encoding='utf8')

