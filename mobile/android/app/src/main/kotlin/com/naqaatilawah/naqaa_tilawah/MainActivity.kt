package com.naqaatilawah.naqaa_tilawah

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.core.content.FileProvider
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

class MainActivity : FlutterActivity() {
    private val ytChannelName = "com.naqaatilawah/yt_native"
    private val updaterChannelName = "com.naqaatilawah/app_updater"
    private val prefsName = "naqaa_yt_prefs"
    private val keyLastYtDlpUpdate = "last_ytdlp_update_ms"
    private val updateCooldownMs = 12L * 60L * 60L * 1000L

    private val executor = Executors.newCachedThreadPool()
    private val mainHandler = Handler(Looper.getMainLooper())
    private val initLock = Any()

    @Volatile
    private var ytInitialized = false

    private val activePullId = AtomicReference<String?>(null)
    private val activeMetaId = AtomicReference<String?>(null)
    private val pullCanceled = AtomicBoolean(false)

    private val modernUa =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"

    private fun isYouTubeUrl(url: String): Boolean {
        val low = url.lowercase()
        return low.contains("youtube.com") ||
            low.contains("youtu.be") ||
            low.contains("youtube-nocookie.com")
    }

    private fun isPythonRuntimeIntact(context: Context): Boolean {
        return try {
            val pythonLibDir = File(context.noBackupFilesDir, "youtubedl-android/packages/python/usr/lib")
            val libSupport = File(pythonLibDir, "libandroid-support.so")
            pythonLibDir.exists() &&
                pythonLibDir.isDirectory &&
                (libSupport.exists() || (pythonLibDir.listFiles()?.isNotEmpty() == true))
        } catch (_: Throwable) {
            false
        }
    }

    private fun resetInitializedFlag() {
        ytInitialized = false
        runCatching {
            val field = YoutubeDL::class.java.getDeclaredField("initialized")
            field.isAccessible = true
            try {
                field.set(null, false)
            } catch (_: Throwable) {
                field.set(YoutubeDL.getInstance(), false)
            }
        }
    }

    private fun repairNativeEnvironment(context: Context) {
        runCatching {
            val sharedPrefsDir = File(context.applicationInfo.dataDir, "shared_prefs")
            if (sharedPrefsDir.exists()) {
                sharedPrefsDir.listFiles()?.forEach { file ->
                    val name = file.name
                    if (name.contains("youtubedl", ignoreCase = true) ||
                        name.contains("yausername", ignoreCase = true)
                    ) {
                        val prefName = name.removeSuffix(".xml")
                        context.getSharedPreferences(prefName, Context.MODE_PRIVATE).edit().clear().commit()
                        file.delete()
                    }
                }
            }
            val packagesDir = File(context.noBackupFilesDir, "youtubedl-android/packages")
            if (packagesDir.exists()) {
                packagesDir.deleteRecursively()
            }
            File(context.cacheDir, "yt-dlp").deleteRecursively()
            resetInitializedFlag()
        }
    }

    private fun ensureYtInitialized() {
        synchronized(initLock) {
            if (ytInitialized && isPythonRuntimeIntact(applicationContext)) return
            if (!isPythonRuntimeIntact(applicationContext)) {
                repairNativeEnvironment(applicationContext)
            }
            try {
                YoutubeDL.getInstance().init(applicationContext)
                ytInitialized = true
            } catch (firstErr: Throwable) {
                // One clean self-heal retry modeled after V-Downloader UpgradeManager
                repairNativeEnvironment(applicationContext)
                try {
                    YoutubeDL.getInstance().init(applicationContext)
                    ytInitialized = true
                } catch (_: Throwable) {
                    ytInitialized = false
                    throw IllegalStateException("RUNTIME_INIT")
                }
            }
        }
    }

    private fun cancelTask(ref: AtomicReference<String?>) {
        val id = ref.getAndSet(null) ?: return
        runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
    }

    private fun classifyYtError(raw: String): String {
        val low = raw.lowercase()
        return when {
            pullCanceled.get() || low.contains("canceled") || low.contains("interrupted") -> "CANCELED"
            low.contains("runtime_init") || low.contains("python") || low.contains("libandroid-support") -> "RUNTIME_INIT"
            low.contains("no space left") || low.contains("enospc") -> "DISK_FULL"
            low.contains("larger than max-filesize") || low.contains("file is larger") -> "FILE_TOO_LARGE"
            low.contains("sign in") || low.contains("not a bot") || low.contains("confirm you") || low.contains("cookies") -> "BOT_CHECK"
            low.contains("private") || low.contains("unavailable") || low.contains("removed") || low.contains("age-restricted") -> "PRIVATE_UNAVAILABLE"
            low.contains("requested format is not available") || low.contains("no video formats") -> "FORMAT_UNAVAILABLE"
            low.contains("403") || low.contains("forbidden") -> "HTTP_403"
            low.contains("timed out") || low.contains("timeout") || low.contains("failed to resolve") || low.contains("connection reset") -> "NETWORK_TIMEOUT"
            else -> "UNKNOWN"
        }
    }

    private fun canRunSelfUpdate(): Boolean {
        val prefs = getSharedPreferences(prefsName, Context.MODE_PRIVATE)
        val last = prefs.getLong(keyLastYtDlpUpdate, 0L)
        return (System.currentTimeMillis() - last) >= updateCooldownMs
    }

    private fun markSelfUpdateAttempted() {
        getSharedPreferences(prefsName, Context.MODE_PRIVATE)
            .edit()
            .putLong(keyLastYtDlpUpdate, System.currentTimeMillis())
            .apply()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        val ytChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, ytChannelName)
        ytChannel.setMethodCallHandler { call, result ->
            when (call.method) {
                "cancelMeta" -> {
                    cancelTask(activeMetaId)
                    result.success(true)
                }
                "cancelPull" -> {
                    pullCanceled.set(true)
                    cancelTask(activePullId)
                    cancelTask(activeMetaId)
                    result.success(true)
                }
                "fetchMetadata" -> {
                    val url = call.argument<String>("url")?.trim().orEmpty()
                    if (url.isEmpty()) {
                        result.error("ARG_ERR", "URL required", null)
                        return@setMethodCallHandler
                    }
                    executor.execute {
                        try {
                            ensureYtInitialized()
                            val meta = fetchVideoMetadataNative(url)
                            mainHandler.post { result.success(meta) }
                        } catch (e: Throwable) {
                            mainHandler.post {
                                result.error("META_ERR", classifyYtError(e.message.orEmpty()), null)
                            }
                        }
                    }
                }
                "pullAudio" -> {
                    val url = call.argument<String>("url")?.trim().orEmpty()
                    val outDir = call.argument<String>("outDir")?.trim().orEmpty()
                    val maxMb = call.argument<Int>("maxMb") ?: 120
                    if (url.isEmpty() || outDir.isEmpty()) {
                        result.error("ARG_ERR", "Missing arguments", null)
                        return@setMethodCallHandler
                    }
                    // Ensure any pending metadata request doesn't contend with the real download
                    cancelTask(activeMetaId)
                    pullCanceled.set(false)
                    executor.execute {
                        try {
                            ensureYtInitialized()
                            val out = pullAudioNative(url, outDir, maxMb) { prog, msg ->
                                mainHandler.post {
                                    ytChannel.invokeMethod(
                                        "onPullProgress",
                                        mapOf("progress" to prog, "status" to msg)
                                    )
                                }
                            }
                            mainHandler.post { result.success(out) }
                        } catch (e: Throwable) {
                            val code = classifyYtError(e.message.orEmpty())
                            mainHandler.post {
                                result.error("PULL_ERR", code, null)
                            }
                        }
                    }
                }
                else -> result.notImplemented()
            }
        }

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, updaterChannelName)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "getDeviceAbi" -> {
                        val primary = Build.SUPPORTED_ABIS.firstOrNull() ?: "arm64-v8a"
                        result.success(primary)
                    }
                    "installApk" -> {
                        val path = call.argument<String>("filePath")?.trim().orEmpty()
                        if (path.isEmpty()) {
                            result.error("ARG_ERR", "Missing APK path", null)
                            return@setMethodCallHandler
                        }
                        val apkFile = File(path)
                        if (!apkFile.exists() || apkFile.length() < 1024 * 1024) {
                            result.error("FILE_ERR", "APK file incomplete", null)
                            return@setMethodCallHandler
                        }
                        try {
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
                                !packageManager.canRequestPackageInstalls()
                            ) {
                                val permIntent = Intent(
                                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                    Uri.parse("package:$packageName")
                                ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                                startActivity(permIntent)
                                result.success("needs_permission")
                                return@setMethodCallHandler
                            }
                            val uri = FileProvider.getUriForFile(
                                this,
                                "$packageName.fileprovider",
                                apkFile
                            )
                            val installIntent = Intent(Intent.ACTION_VIEW).apply {
                                setDataAndType(uri, "application/vnd.android.package-archive")
                                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                            }
                            startActivity(installIntent)
                            result.success("started")
                        } catch (_: Throwable) {
                            result.error("INSTALL_ERR", "Could not start installer", null)
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun applyNetworkHeaders(req: YoutubeDLRequest, url: String) {
        req.addOption("--add-header", "Accept-Language: en-US,en;q=0.9,ar;q=0.8")
        // Critical V-Downloader parity: YouTube MUST keep yt-dlp's native per-client UA!
        if (!isYouTubeUrl(url)) {
            req.addOption("--user-agent", modernUa)
            req.addOption("--add-header", "Sec-Fetch-Mode: navigate")
        }
    }

    private fun fetchVideoMetadataNative(url: String): Map<String, Any> {
        val isYt = isYouTubeUrl(url)
        val chains = if (isYt) {
            listOf(
                "youtube:player_client=android_vr,tv,default",
                "youtube:player_client=ios,mweb,android_vr,default",
                "youtube:player_client=web,mweb,android,default"
            )
        } else {
            listOf("")
        }
        for ((idx, clientArgs) in chains.withIndex()) {
            val taskId = "naqaa_meta_${System.currentTimeMillis()}_$idx"
            activeMetaId.set(taskId)
            try {
                val req = YoutubeDLRequest(url).apply {
                    addOption("--ignore-config")
                    addOption("--no-playlist")
                    addOption("--no-warnings")
                    addOption("--no-check-certificates")
                    addOption("--no-cache-dir")
                    addOption("--skip-download")
                    addOption("--dump-single-json")
                    addOption("--geo-bypass")
                    addOption("--socket-timeout", "15")
                    applyNetworkHeaders(this, url)
                    if (clientArgs.isNotEmpty()) {
                        addOption("--extractor-args", clientArgs)
                    }
                }
                val resp = YoutubeDL.getInstance().execute(req, taskId, null)
                val raw = resp.out.trim().lineSequence().firstOrNull { it.trim().startsWith("{") }
                if (!raw.isNullOrEmpty()) {
                    val json = JSONObject(raw)
                    return mapOf(
                        "title" to json.optString("title", ""),
                        "author" to json.optString("uploader", json.optString("channel", "")),
                        "duration_sec" to json.optInt("duration", 0)
                    )
                }
            } catch (_: Throwable) {
                // Try next client chain
            } finally {
                activeMetaId.compareAndSet(taskId, null)
            }
        }
        return emptyMap()
    }

    private fun findDownloadedAudio(outDir: File, hintedPath: String): File? {
        if (hintedPath.isNotEmpty()) {
            val f = File(hintedPath)
            if (f.exists() && f.isFile && f.length() > 4096) return f
        }
        return outDir.listFiles()
            ?.filter {
                it.isFile &&
                    !it.name.endsWith(".part") &&
                    !it.name.endsWith(".ytdl") &&
                    !it.name.endsWith(".tmp") &&
                    !it.name.endsWith(".json") &&
                    it.length() > 4096
            }
            ?.maxByOrNull { it.length() }
    }

    private fun pullAudioNative(
        url: String,
        outDirPath: String,
        maxMb: Int,
        onProgress: (Double, String) -> Unit
    ): Map<String, Any> {
        val outDir = File(outDirPath).apply { mkdirs() }
        val isYt = isYouTubeUrl(url)
        val chains = if (isYt) {
            listOf(
                "youtube:player_client=android_vr,tv,default",
                "youtube:player_client=ios,mweb,android_vr,default",
                "youtube:player_client=tv_embedded,android_sdkless,web_embedded,default",
                "youtube:player_client=web,mweb,android,default"
            )
        } else {
            listOf("")
        }
        val formatSelectors = listOf(
            "ba[ext=m4a]/ba[ext=webm]/ba/b",
            "bestaudio/best"
        )

        var lastErrorCode = "UNKNOWN"

        fun runPass(allowSelfUpdate: Boolean): Map<String, Any>? {
            for ((idx, clientArgs) in chains.withIndex()) {
                if (pullCanceled.get()) throw IllegalStateException("CANCELED")
                for ((fIdx, fmtSel) in formatSelectors.withIndex()) {
                    if (pullCanceled.get()) throw IllegalStateException("CANCELED")
                    outDir.listFiles()?.forEach { runCatching { it.delete() } }
                    onProgress(
                        0.04,
                        when {
                            fIdx > 0 -> "اختيار جودة صوت بديلة تلقائياً..."
                            idx == 0 -> "جاري سحب الصوت محلياً عبر محرك yt-dlp الأصلي..."
                            else -> "تجربة مسار استخراج بديل (${idx + 1}/${chains.size})..."
                        }
                    )
                    val titleOut = StringBuilder()
                    val fileOut = StringBuilder()
                    val outTmpl = "${outDir.absolutePath}/audio.%(ext)s"
                    val taskId = "naqaa_pull_${System.currentTimeMillis()}_${idx}_$fIdx"
                    activePullId.set(taskId)

                    val req = YoutubeDLRequest(url).apply {
                        addOption("--ignore-config")
                        addOption("--no-playlist")
                        addOption("--no-warnings")
                        addOption("--no-mtime")
                        addOption("--no-part")
                        addOption("--no-cache-dir")
                        addOption("--no-check-certificates")
                        addOption("--no-simulate")
                        addOption("--newline")
                        addOption("--geo-bypass")
                        applyNetworkHeaders(this, url)
                        addOption("--socket-timeout", "25")
                        addOption("--retries", "8")
                        addOption("--fragment-retries", "8")
                        addOption("--file-access-retries", "3")
                        addOption("--max-filesize", "${maxMb}M")
                        addOption("-f", fmtSel)
                        if (clientArgs.isNotEmpty()) {
                            addOption("--extractor-args", clientArgs)
                        }
                        addOption("--print", "after_move:NAQAA_TITLE:%(title)s")
                        addOption("--print", "after_move:NAQAA_FILE:%(filepath)s")
                        addOption("-o", outTmpl)
                    }
                    try {
                        val resp = YoutubeDL.getInstance().execute(req, taskId) { prog, _, line ->
                            val clean = line.trim()
                            if (clean.startsWith("NAQAA_TITLE:")) {
                                titleOut.clear().append(clean.removePrefix("NAQAA_TITLE:").trim())
                            } else if (clean.startsWith("NAQAA_FILE:")) {
                                fileOut.clear().append(clean.removePrefix("NAQAA_FILE:").trim())
                            }
                            if (prog in 0f..100f) {
                                onProgress(
                                    (prog / 100.0).coerceIn(0.02, 0.98),
                                    "جاري سحب الصوت محلياً (${prog.toInt()}%)..."
                                )
                            }
                        }
                        resp.out.lineSequence().forEach { line ->
                            val clean = line.trim()
                            if (clean.startsWith("NAQAA_TITLE:")) {
                                titleOut.clear().append(clean.removePrefix("NAQAA_TITLE:").trim())
                            } else if (clean.startsWith("NAQAA_FILE:")) {
                                fileOut.clear().append(clean.removePrefix("NAQAA_FILE:").trim())
                            }
                        }
                        val picked = findDownloadedAudio(outDir, fileOut.toString())
                        if (picked != null) {
                            return mapOf(
                                "filePath" to picked.absolutePath,
                                "title" to titleOut.toString().ifBlank { "تلاوة من يوتيوب" },
                                "sizeBytes" to picked.length()
                            )
                        }
                        lastErrorCode = classifyYtError(resp.err + "\n" + resp.out)
                    } catch (e: Throwable) {
                        if (pullCanceled.get()) throw IllegalStateException("CANCELED")
                        val raw = e.message.orEmpty()
                        val code = classifyYtError(raw)
                        lastErrorCode = code
                        if (code == "DISK_FULL" || code == "FILE_TOO_LARGE" || code == "PRIVATE_UNAVAILABLE") {
                            throw IllegalStateException(code)
                        }
                        // Retry second format selector only when format unavailable
                        if (code != "FORMAT_UNAVAILABLE") {
                            break
                        }
                    } finally {
                        activePullId.compareAndSet(taskId, null)
                    }
                }
            }
            if (allowSelfUpdate && !pullCanceled.get() && canRunSelfUpdate()) {
                markSelfUpdateAttempted()
                onProgress(0.02, "جاري تحديث محرك السحب المحلي تلقائياً...")
                runCatching {
                    YoutubeDL.getInstance().updateYoutubeDL(applicationContext, YoutubeDL.UpdateChannel.STABLE)
                }
                return runPass(false)
            }
            return null
        }

        return runPass(true) ?: throw IllegalStateException(lastErrorCode)
    }
}
