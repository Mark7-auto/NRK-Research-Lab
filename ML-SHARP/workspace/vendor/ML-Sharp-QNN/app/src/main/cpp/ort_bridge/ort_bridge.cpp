#include <jni.h>
#include <onnxruntime_c_api.h>
#include <sys/stat.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {

const OrtApi* getApi() { return OrtGetApiBase()->GetApi(ORT_API_VERSION); }

std::string jstr(JNIEnv* env, jstring s) {
    if (!s) return {};
    const char* p = env->GetStringUTFChars(s, nullptr);
    if (!p) return {};
    std::string out(p);
    env->ReleaseStringUTFChars(s, p);
    return out;
}

std::vector<std::string> jstrArray(JNIEnv* env, jobjectArray arr) {
    std::vector<std::string> out;
    if (!arr) return out;
    jsize n = env->GetArrayLength(arr);
    out.reserve((size_t)n);
    for (jsize i = 0; i < n; ++i) {
        jstring s = (jstring)env->GetObjectArrayElement(arr, i);
        out.push_back(jstr(env, s));
        if (s) env->DeleteLocalRef(s);
    }
    return out;
}

jstring jerr(JNIEnv* env, const std::string& err) {
    if (err.empty()) return nullptr;
    return env->NewStringUTF(err.c_str());
}

std::string sanitize(const std::string& name) {
    std::string r = name;
    for (char& c : r) {
        if (c == '/' || c == '\\' || c == ':') c = '_';
    }
    return r;
}

bool fileExists(const std::string& path) {
    struct stat st {};
    return stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode);
}

bool mkdirs(const std::string& path) {
    if (path.empty()) return false;
    std::string cur;
    size_t i = 0;
    if (path[0] == '/') {
        cur = "/";
        i = 1;
    }
    while (i <= path.size()) {
        size_t j = path.find('/', i);
        if (j == std::string::npos) j = path.size();
        if (j > i) {
            if (!cur.empty() && cur.back() != '/') cur += '/';
            cur += path.substr(i, j - i);
            if (mkdir(cur.c_str(), 0755) != 0 && errno != EEXIST) return false;
        }
        if (j == path.size()) break;
        i = j + 1;
    }
    return true;
}

std::string takeStatus(OrtStatus* status, const std::string& what) {
    if (!status) return {};
    const char* msg = getApi()->GetErrorMessage(status);
    std::string out = what + ": " + (msg ? msg : "unknown error");
    getApi()->ReleaseStatus(status);
    return out;
}

struct RawBuf {
    void* p = nullptr;
    size_t n = 0;
    RawBuf() = default;
    RawBuf(const RawBuf&) = delete;
    RawBuf& operator=(const RawBuf&) = delete;
    RawBuf(RawBuf&& o) noexcept : p(o.p), n(o.n) {
        o.p = nullptr;
        o.n = 0;
    }
    RawBuf& operator=(RawBuf&& o) noexcept {
        if (this != &o) {
            if (p) free(p);
            p = o.p;
            n = o.n;
            o.p = nullptr;
            o.n = 0;
        }
        return *this;
    }
    ~RawBuf() { if (p) free(p); }
};

bool readRawFile(const std::string& path, RawBuf& buf, std::string& err) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) {
        err = "cannot open input file: " + path;
        return false;
    }
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        err = "fseek failed: " + path;
        return false;
    }
    long sz = ftell(f);
    if (sz < 0) {
        fclose(f);
        err = "ftell failed: " + path;
        return false;
    }
    rewind(f);
    buf.p = malloc((size_t)sz);
    if (!buf.p && sz > 0) {
        fclose(f);
        err = "out of memory reading: " + path;
        return false;
    }
    buf.n = (size_t)sz;
    size_t got = (sz > 0) ? fread(buf.p, 1, (size_t)sz, f) : 0;
    fclose(f);
    if (got != (size_t)sz) {
        err = "short read: " + path;
        return false;
    }
    return true;
}

bool writeRawFile(const std::string& path, const void* data, size_t bytes, std::string& err) {
    FILE* f = fopen(path.c_str(), "wb");
    if (!f) {
        err = "cannot open output file: " + path;
        return false;
    }
    size_t put = bytes ? fwrite(data, 1, bytes, f) : 0;
    bool closeOk = fclose(f) == 0;
    if (put != bytes || !closeOk) {
        err = "failed writing output file: " + path;
        return false;
    }
    return true;
}

void freeName(const OrtApi* api, OrtAllocator* alloc, char* name) {
    if (!name) return;
    OrtStatus* st = api->AllocatorFree(alloc, name);
    if (st) api->ReleaseStatus(st);
}

struct TensorDesc {
    std::vector<int64_t> dims;
    size_t elems = 1;
    ONNXTensorElementDataType type = ONNX_TENSOR_ELEMENT_DATA_TYPE_UNDEFINED;
};

bool describeTypeInfo(const OrtApi* api, const OrtTypeInfo* ti, TensorDesc& desc, std::string& err) {
    const OrtTensorTypeAndShapeInfo* tsi = nullptr;
    std::string e = takeStatus(api->CastTypeInfoToTensorInfo(ti, &tsi), "CastTypeInfoToTensorInfo");
    if (!e.empty()) { err = e; return false; }
    if (!tsi) { err = "not a tensor type"; return false; }
    size_t rank = 0;
    e = takeStatus(api->GetDimensionsCount(tsi, &rank), "GetDimensionsCount");
    if (!e.empty()) { err = e; return false; }
    desc.dims.resize(rank);
    if (rank > 0) {
        e = takeStatus(api->GetDimensions(tsi, desc.dims.data(), rank), "GetDimensions");
        if (!e.empty()) { err = e; return false; }
    }
    e = takeStatus(api->GetTensorElementType(tsi, &desc.type), "GetTensorElementType");
    if (!e.empty()) { err = e; return false; }
    desc.elems = 1;
    for (int64_t d : desc.dims) {
        if (d <= 0) { err = "unsupported dynamic dimension"; return false; }
        desc.elems *= (size_t)d;
    }
    return true;
}

struct SessionHandle {
    const OrtApi* api = nullptr;
    OrtEnv* env = nullptr;
    OrtSessionOptions* opts = nullptr;
    OrtMemoryInfo* mem = nullptr;
    OrtSession* sess = nullptr;
    OrtAllocator* alloc = nullptr;

    ~SessionHandle() {
        if (!api) return;
        if (sess) api->ReleaseSession(sess);
        if (mem) api->ReleaseMemoryInfo(mem);
        if (opts) api->ReleaseSessionOptions(opts);
        if (env) api->ReleaseEnv(env);
    }
};

bool openSession(const std::string& modelPath, int threads, SessionHandle& h, std::string& err) {
    h.api = getApi();
    if (!h.api) { err = "OrtGetApiBase returned null"; return false; }
    std::string e;
    e = takeStatus(h.api->CreateEnv(ORT_LOGGING_LEVEL_WARNING, "sharp_ort", &h.env), "CreateEnv");
    if (!e.empty()) { err = e; return false; }
    e = takeStatus(h.api->CreateSessionOptions(&h.opts), "CreateSessionOptions");
    if (!e.empty()) { err = e; return false; }
    e = takeStatus(h.api->SetIntraOpNumThreads(h.opts, threads > 0 ? threads : 4), "SetIntraOpNumThreads");
    if (!e.empty()) { err = e; return false; }
    e = takeStatus(h.api->SetSessionGraphOptimizationLevel(h.opts, ORT_ENABLE_ALL), "SetSessionGraphOptimizationLevel");
    if (!e.empty()) { err = e; return false; }
    e = takeStatus(h.api->CreateSession(h.env, modelPath.c_str(), h.opts, &h.sess), "CreateSession(" + modelPath + ")");
    if (!e.empty()) { err = e; return false; }
    e = takeStatus(h.api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &h.mem), "CreateCpuMemoryInfo");
    if (!e.empty()) { err = e; return false; }
    e = takeStatus(h.api->GetAllocatorWithDefaultOptions(&h.alloc), "GetAllocatorWithDefaultOptions");
    if (!e.empty()) { err = e; return false; }
    return true;
}

bool querySession(const SessionHandle& h, std::vector<std::string>& inNames,
                  std::vector<TensorDesc>& inDescs, std::vector<std::string>& outNames,
                  std::string& err) {
    const OrtApi* api = h.api;
    size_t inCount = 0;
    size_t outCount = 0;
    std::string e = takeStatus(api->SessionGetInputCount(h.sess, &inCount), "SessionGetInputCount");
    if (!e.empty()) { err = e; return false; }
    inNames.resize(inCount);
    inDescs.resize(inCount);
    for (size_t i = 0; i < inCount; ++i) {
        char* name = nullptr;
        e = takeStatus(api->SessionGetInputName(h.sess, i, h.alloc, &name), "SessionGetInputName");
        if (!e.empty()) { err = e; return false; }
        inNames[i] = name ? name : "";
        freeName(api, h.alloc, name);
        OrtTypeInfo* ti = nullptr;
        e = takeStatus(api->SessionGetInputTypeInfo(h.sess, i, &ti), "SessionGetInputTypeInfo");
        if (!e.empty()) { err = e; return false; }
        bool ok = describeTypeInfo(api, ti, inDescs[i], err);
        api->ReleaseTypeInfo(ti);
        if (!ok) return false;
    }
    e = takeStatus(api->SessionGetOutputCount(h.sess, &outCount), "SessionGetOutputCount");
    if (!e.empty()) { err = e; return false; }
    outNames.resize(outCount);
    for (size_t i = 0; i < outCount; ++i) {
        char* name = nullptr;
        e = takeStatus(api->SessionGetOutputName(h.sess, i, h.alloc, &name), "SessionGetOutputName");
        if (!e.empty()) { err = e; return false; }
        outNames[i] = name ? name : "";
        freeName(api, h.alloc, name);
    }
    return true;
}

std::string executeOnce(const SessionHandle& h, const std::vector<std::string>& inNames,
                        const std::vector<TensorDesc>& inDescs,
                        const std::vector<std::string>& inputPaths,
                        const std::vector<std::string>& outNames,
                        const std::string& outDir) {
    const OrtApi* api = h.api;
    if (!mkdirs(outDir)) return "cannot create output dir: " + outDir;
    const size_t nIn = inNames.size();
    if (inputPaths.size() != nIn) return "input path count mismatch";
    std::vector<RawBuf> bufs(nIn);
    std::vector<OrtValue*> inVals(nIn, nullptr);
    std::vector<const char*> inNamePtrs(nIn);
    std::vector<OrtValue*> outs(outNames.size(), nullptr);
    std::string e;

    for (size_t i = 0; i < nIn && e.empty(); ++i) {
        inNamePtrs[i] = inNames[i].c_str();
        std::string err;
        if (!readRawFile(inputPaths[i], bufs[i], err)) { e = err; break; }
        if (inDescs[i].type != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT) {
            e = "unsupported input type for " + inNames[i];
            break;
        }
        const size_t expected = inDescs[i].elems * sizeof(float);
        if (bufs[i].n != expected) {
            e = "input size mismatch for " + inNames[i] + " (" + std::to_string(bufs[i].n) +
                " vs " + std::to_string(expected) + ")";
            break;
        }
        e = takeStatus(api->CreateTensorWithDataAsOrtValue(
                h.mem, bufs[i].p, bufs[i].n, inDescs[i].dims.data(), inDescs[i].dims.size(),
                ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &inVals[i]),
            "CreateTensor(" + inNames[i] + ")");
    }

    std::vector<const char*> outNamePtrs;
    outNamePtrs.reserve(outNames.size());
    for (const auto& n : outNames) outNamePtrs.push_back(n.c_str());
    if (e.empty()) {
        e = takeStatus(api->Run(h.sess, nullptr, inNamePtrs.data(), inVals.data(), nIn,
                outNamePtrs.data(), outNames.size(), outs.data()), "Run");
    }

    if (e.empty()) {
        for (size_t j = 0; j < outNames.size(); ++j) {
            OrtTensorTypeAndShapeInfo* info = nullptr;
            e = takeStatus(api->GetTensorTypeAndShape(outs[j], &info), "GetTensorTypeAndShape");
            if (!e.empty()) break;
            ONNXTensorElementDataType t = ONNX_TENSOR_ELEMENT_DATA_TYPE_UNDEFINED;
            size_t elems = 0;
            void* data = nullptr;
            e = takeStatus(api->GetTensorElementType(info, &t), "GetTensorElementType");
            if (e.empty()) e = takeStatus(api->GetTensorShapeElementCount(info, &elems), "GetTensorShapeElementCount");
            if (e.empty()) e = takeStatus(api->GetTensorMutableData(outs[j], &data), "GetTensorMutableData");
            if (e.empty() && t != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT) {
                e = "unsupported output type for " + outNames[j];
            }
            if (e.empty()) {
                std::string path = outDir + "/" + sanitize(outNames[j]) + ".raw";
                std::string werr;
                if (!writeRawFile(path, data, elems * sizeof(float), werr)) e = werr;
            }
            api->ReleaseTensorTypeAndShapeInfo(info);
            if (!e.empty()) break;
        }
    }

    for (auto* v : outs) { if (v) api->ReleaseValue(v); }
    for (auto* v : inVals) { if (v) api->ReleaseValue(v); }
    return e;
}

std::string runOnceImpl(const std::string& modelPath,
                        const std::vector<std::string>& explicitNames,
                        const std::vector<std::string>& explicitPaths,
                        const std::vector<std::string>& searchDirs,
                        const std::string& outDir, int threads) {
    SessionHandle h;
    std::string err;
    if (!openSession(modelPath, threads, h, err)) return err;
    std::vector<std::string> inNames;
    std::vector<TensorDesc> inDescs;
    std::vector<std::string> outNames;
    if (!querySession(h, inNames, inDescs, outNames, err)) return err;

    std::vector<std::string> paths(inNames.size());
    for (size_t i = 0; i < inNames.size(); ++i) {
        std::string path;
        for (size_t k = 0; k < explicitNames.size(); ++k) {
            if (explicitNames[k] == inNames[i]) {
                path = explicitPaths[k];
                break;
            }
        }
        if (path.empty()) {
            for (const auto& d : searchDirs) {
                std::string cand = d + "/" + sanitize(inNames[i]) + ".raw";
                if (fileExists(cand)) { path = cand; break; }
            }
        }
        if (path.empty()) return "missing input " + inNames[i] + " for model " + modelPath;
        paths[i] = path;
    }
    return executeOnce(h, inNames, inDescs, paths, outNames, outDir);
}

std::string runPatchesImpl(const std::string& modelPath, const std::string& workDir,
                           const std::string& outPeDir, int threads,
                           JNIEnv* env, jobject callback) {
    SessionHandle h;
    std::string err;
    if (!openSession(modelPath, threads, h, err)) return err;
    std::vector<std::string> inNames;
    std::vector<TensorDesc> inDescs;
    std::vector<std::string> outNames;
    if (!querySession(h, inNames, inDescs, outNames, err)) return err;
    if (inNames.size() != 1) {
        return "patch encoder expects 1 input, got " + std::to_string(inNames.size());
    }
    jmethodID mid = nullptr;
    if (callback) {
        jclass cbCls = env->GetObjectClass(callback);
        mid = env->GetMethodID(cbCls, "onProgress", "(II)V");
        env->DeleteLocalRef(cbCls);
        if (!mid) {
            env->ExceptionClear();
            return "callback method onProgress(II)V not found";
        }
    }
    const int total = 35;
    for (int i = 0; i < total; ++i) {
        char pbuf[64];
        snprintf(pbuf, sizeof(pbuf), "/patch_p%04d.raw", i);
        std::string inputPath = workDir + pbuf;
        std::string subDir = outPeDir + "/Result_" + std::to_string(i);
        std::string e = executeOnce(h, inNames, inDescs, {inputPath}, outNames, subDir);
        if (!e.empty()) return e;
        if (callback) {
            env->CallVoidMethod(callback, mid, i + 1, total);
            if (env->ExceptionCheck()) {
                env->ExceptionDescribe();
                env->ExceptionClear();
                return "progress callback threw";
            }
        }
    }
    return {};
}

}  // namespace

extern "C" JNIEXPORT jstring JNICALL
Java_com_sharp_qnn_pipeline_OrtBridge_nativeRunOnce(
    JNIEnv* env, jobject, jstring jModelPath, jobjectArray jExplicitNames,
    jobjectArray jExplicitPaths, jobjectArray jSearchDirs, jstring jOutDir, jint threads) {
    const std::string modelPath = jstr(env, jModelPath);
    const auto explicitNames = jstrArray(env, jExplicitNames);
    const auto explicitPaths = jstrArray(env, jExplicitPaths);
    const auto searchDirs = jstrArray(env, jSearchDirs);
    const std::string outDir = jstr(env, jOutDir);
    if (explicitNames.size() != explicitPaths.size()) {
        return jerr(env, "explicitNames/explicitPaths length mismatch");
    }
    return jerr(env, runOnceImpl(modelPath, explicitNames, explicitPaths, searchDirs, outDir, threads));
}

extern "C" JNIEXPORT jstring JNICALL
Java_com_sharp_qnn_pipeline_OrtBridge_nativeRunPatches(
    JNIEnv* env, jobject, jstring jModelPath, jstring jWorkDir, jstring jOutPeDir,
    jint threads, jobject callback) {
    const std::string modelPath = jstr(env, jModelPath);
    const std::string workDir = jstr(env, jWorkDir);
    const std::string outPeDir = jstr(env, jOutPeDir);
    return jerr(env, runPatchesImpl(modelPath, workDir, outPeDir, threads, env, callback));
}
