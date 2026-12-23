package com.sharp.qnn.ui.preview

import android.webkit.WebView
import android.util.Log

// Only invoked by a dedicated lab fixture under filesDir.
internal fun runSpatialBenchmark(view: WebView) {
    val start = android.os.SystemClock.elapsedRealtime()
    val ready = """(() => {
        const a=window.__nrkControls;
        if(!a || a.sampleInfo().status!=='ready') return false;
        a.controller.setPreset('strong');
        a.controller.setAutoEnabled(true);
        a.controller.setRoute('slide');
        a.refreshUI();
        a.startTelemetry();
        return [a.sampleInfo().vertexCount,a.controller.nearDepth,a.controller.limits,a.controller.pushCap];
    })()"""
    fun report(route: String) {
        if (!view.isAttachedToWindow) return
        view.evaluateJavascript("""(() => {
            const a=window.__nrkControls, t=a.telemetry;
            const points=t.filter(r=>r.t>t[0].t+.75).map(r=>r.pose);
            const spans=[0,1,2,3,4].map(i=>Math.max(...points.map(p=>p[i]))-Math.min(...points.map(p=>p[i])));
            const result=[a.controller.route,t.length,spans,document.visibilityState];
            a.controller.setRoute('$route');
            a.refreshUI();
            a.startTelemetry();
            return result;
        })()""") { Log.i("SpatialLab","motion=$it") }
    }
    fun poll() {
        if (!view.isAttachedToWindow) return
        view.evaluateJavascript(ready) { res ->
            val ms=android.os.SystemClock.elapsedRealtime()-start
            if (res.startsWith("[")) {
                Log.i("SpatialLab","readyMs=$ms scene=$res")
                view.postDelayed({ report("push") }, 10500)
                view.postDelayed({ report("orbit") }, 21000)
            } else if (ms<45000) view.postDelayed({ poll() }, 250)
            else Log.w("SpatialLab","timeout")
        }
    }
    view.postDelayed({ poll() }, 250)
}

