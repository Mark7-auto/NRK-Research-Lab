package com.sharp.qnn.ui.preview

import android.webkit.WebView

/** Same-session only. No photo or WebView storage. Validate the entire JS result as numbers. */
internal object PreviewPose {
    private val snapshot = """
(() => {
    const a = window.__nrkControls;
    if (!a) return null;
    const c = a.controller, p = c.currentPose;
    const pos = p.position, ang = p.angles;
    const route = ['orbit','push','low','rise','slide'].indexOf(c.route);
    const power = ['light','natural','strong'].indexOf(c.preset);
    const resume = c.__comparisonResume ?? (c.autoEnabled && !c.gyroEnabled);
    const v = [pos.x,pos.y,pos.z,ang.x,ang.y,ang.z,p.distance,p.fov,
               route,power,c.progress,c.steering,c.travelSign,resume ? 1 : 0];
    return v.every(Number.isFinite) && route >= 0 && power >= 0 ? v : null;
})()

    """
    private val restore = """
((v) => {
    const a = window.__nrkControls;
    if (!a || !['ready','failed'].includes(a.sampleInfo().status)) return 0;
    const c = a.controller;
    if (c.__comparisonHeld) return 1;
    const [x,y,z,ax,ay,az,distance,fov,routeIdx,preset,progress,steering,sign,resume] = v;
    const target = () => ({position:{x,y,z}, angles:{x:ax,y:ay,z:az},distance,fov});
    const route = ['orbit','push','low','rise','slide'][routeIdx];
    c.setAutoEnabled(false);
    c.setGyroEnabled(false);
    c.setPreset(['light','natural','strong'][preset]);
    c.setRoute(route);
    c.autoIntensity = 0;
    c.gyroIntensity = 0;
    c.autoIdleTimer = 0;
    c.recenterState.active = false;
    c.transition = null;
    c.progress = progress;
    c.steering = steering;
    c.travelSign = sign;
    if (c.route === 'orbit') c.basePose = target();
    else {
        // Undo a different per-layer parallax estimate before returning control.
        const origin = c.initialPose.position, mid = route === 'slide' ? .5 : 0;
        const end = route === 'slide' && progress < .5 ? 0 : 1;
        c.progress = end;
        const dest = c._flightPose(0).position;
        const u = [dest.x-origin.x,dest.y-origin.y,dest.z-origin.z];
        const span = u[0]*u[0]+u[1]*u[1]+u[2]*u[2];
        const proj = (x-origin.x)*u[0]+(y-origin.y)*u[1]+(z-origin.z)*u[2];
        c.progress = span > 1e-12 ? mid+(end-mid)*Math.min(1,Math.max(0,proj/span)) : progress;
    }
    c.calibrationDirty = c.gyroCalibrationDirty = true;
    c.currentPose = target();
    c.writeToCamera(a.cameraManager.camera);
    c.__comparisonResume = !!resume;
    c.__comparisonHeld = true;
    const update = c.update;
    c.update = function() { return this.currentPose = target(); };
    const events = ['pointerdown','wheel','keydown','click'];
    function release() {
        for (const event of events) window.removeEventListener(event,release,true);
        c.update = update;
        c.autoEnabled = c.__comparisonResume;
        c.autoIdleTimer = 0;
        delete c.__comparisonResume;
        delete c.__comparisonHeld;
        if(c.route !== 'orbit') c.transition = {from:target(),time:0};
        a.refreshUI();
    }
    for (const event of events) window.addEventListener(event,release,true);
    a.refreshUI();
    a.viewer.global.app.renderNextFrame = true;
    return 1;
})(__POSE__)

    """
    fun parse(input: String?): String? {
        val s=input?.trim() ?: return null
        if (s.length !in 27..640 || !s.startsWith('[') || !s.endsWith(']')) return null
        val v=s.drop(1).dropLast(1).split(',').map { it.trim().toDoubleOrNull() ?: return null }
        if(v.size!=14 || v.any { !it.isFinite() || kotlin.math.abs(it)>1.0e7 }) return null
        if(v[6]<=0.0 || v[7] !in 1.0..179.999) return null
        if(v[8] !in 0.0..4.0 || v[8]%1.0!=0.0 || v[9] !in 0.0..2.0 || v[9]%1.0!=0.0) return null
        if(v[10] !in 0.0..1.0 || v[11] !in -1.0..1.0) return null
        if(kotlin.math.abs(v[12])!=1.0 || v[13] !in listOf(0.0,1.0)) return null
        return v.joinToString(",", "[", "]")
    }
    fun capture(web: WebView, ready: (String?)->Unit) {
        var done=false
        fun complete(v: String?) {
            if (done) return
            done=true
            if(web.isAttachedToWindow) ready(parse(v))
        }
        web.postDelayed({complete(null)},1500L)
        web.evaluateJavascript(snapshot) { complete(it) }
    }
    fun apply(web: WebView, saved: String, ready: (Boolean)->Unit) {
        val arg=parse(saved)
        if(arg==null){ready(false);return}
        val script=restore.replace("__POSE__",arg)
        var done=false
        fun finish(ok:Boolean) {
            if(done)return
            done=true
            if(web.isAttachedToWindow)ready(ok)
        }
        fun poll(){
            if(done || !web.isAttachedToWindow)return
            web.evaluateJavascript(script) { value ->
                if(!done && web.isAttachedToWindow){
                    when(value){
                        "1" -> web.postOnAnimation {web.postOnAnimation { finish(true) }}
                        "0" -> web.postDelayed({poll()},70L)
                        else -> finish(false)
                    }
                }
            }
        }
        web.postDelayed({finish(false)},12000L)
        poll()
    }
}
