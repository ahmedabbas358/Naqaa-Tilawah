package com.naqaatilawah.naqaa_tilawah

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

class MainActivity : FlutterActivity() {
    private val ytChannelName = "com.naqaatilawah/yt_native"
    private val updaterChannelName = "com.naqaatilawah/app_updater"
    private val executor = Executors.newCachedThreadPool()
    private val mainHandler = Handler(Looper.getMainLooper())

    @Volatile
    private var ytInitialized = false
    @Volatile
    private var ytSelfUpdated = false

    private val modernUa =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"

    private fun ensureYtInitialized() {
        if (ytInitialized) return
        synchronized(this) {
            if (!ytInitialized) {
                YoutubeDL.getInstance().init(applicationContext)
                ytInitialized = true
            }
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        val ytChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, ytChannelName)
        ytChannel.setMethodCallHandler { call, result ->
            when (call.method) {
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
                                result.error("META_ERR", "Metadata unavailable", null)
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
                            mainHandler.post {
                                result.error("PULL_ERR", e.message ?: "Native pull failed", null)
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
                        } catch (e: Throwable) {
                            result.error("INSTALL_ERR", "Could not start installer", null)
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun fetchVideoMetadataNative(url: String): Map<String, Any> {
        val chains = listOf(
            "youtube:player_client=android_vr,tv,default",
            "youtube:player_client=ios,mweb,android_vr,default",
            "youtube:player_client=web,mweb,android,default"
        )
        for (clientArgs in chains) {
            try {
                val req = YoutubeDLRequest(url).apply {
                    addOption("--ignore-config")
                    addOption("--no-playlist")
                    addOption("--no-warnings")
                    addOption("--dump-single-json")
                    addOption("--geo-bypass")
                    addOption("--socket-timeout", "15")
                    addOption("--user-agent", modernUa)
                    addOption("--add-header", "Accept-Language: en-US,en;q=0.9,ar;q=0.8")
                    addOption("--extractor-args", clientArgs)
                }
                val resp = YoutubeDL.getInstance().execute(req, "naqaa_meta", null)
                val raw = resp.out.trim().lineSequence().firstOrNull { it.trim().startsWith("{") }
                if (!raw.isNullOrEmpty()) {
                    val json = JSONObject(raw)
                    return mapOf(
                        "title" to json.optString("title", ""),
                        "author" to json.optString("uploader", json.optString("channel", "")),
                        "duration_sec" to json.optInt("duration", 0)
                    )
                }
            } catch (_: Throwable) {}
        }
        return emptyMap()
    }

    private fun pullAudioNative(
        url: String,
        outDirPath: String,
        maxMb: Int,
        onProgress: (Double, String) -> Unit
    ): Map<String, Any> {
        val outDir = File(outDirPath).apply { mkdirs() }
        val chains = listOf(
            "youtube:player_client=android_vr,tv,default",
            "youtube:player_client=ios,mweb,android_vr,default",
            "youtube:player_client=web,mweb,android,default",
            "youtube:player_client=tv_embedded,android_sdkless,web_embedded,default"
        )

        fun runPass(allowSelfUpdate: Boolean): Map<String, Any>? {
            for ((idx, clientArgs) in chains.withIndex()) {
                outDir.listFiles()?.forEach { runCatching { it.delete() } }
                onProgress(
                    0.04,
                    if (idx == 0) "جاري سحب الصوت محلياً عبر محرك yt-dlp الأصلي..."
                    else "تجربة مسار استخراج بديل (${idx + 1}/${chains.size})..."
                )
                val titleOut = StringBuilder()
                val fileOut = StringBuilder()
                val outTmpl = "${outDir.absolutePath}/audio.%(ext)s"
                val req = YoutubeDLRequest(url).apply {
                    addOption("--ignore-config")
                    addOption("--no-playlist")
                    addOption("--no-warnings")
                    addOption("--no-mtime")
                    addOption("--no-part")
                    addOption("--newline")
                    addOption("--geo-bypass")
                    addOption("--user-agent", modernUa)
                    addOption("--add-header", "Accept-Language: en-US,en;q=0.9,ar;q=0.8")
                    addOption("--add-header", "Sec-Fetch-Mode: navigate")
                    addOption("--socket-timeout", "25")
                    addOption("--retries", "5")
                    addOption("--fragment-retries", "5")
                    addOption("--file-access-retries", "3")
                    addOption("--max-filesize", "${maxMb}M")
                    addOption("-f", "ba[ext=m4a]/ba[ext=webm]/ba/b")
                    addOption("--extractor-args", clientArgs)
                    addOption("--print", "after_move:NAQAA_TITLE:%(title)s")
                    addOption("--print", "after_move:NAQAA_FILE:%(filepath)s")
                    addOption("-o", outTmpl)
                }
                try {
                    val resp = YoutubeDL.getInstance().execute(req, "naqaa_pull_$idx") { prog, _, line ->
                        val clean = line.trim()
                        if (clean.startsWith("NAQAA_TITLE:")) {
                            titleOut.clear().append(clean.removePrefix("NAQAA_TITLE:").trim())
                        } else if (clean.startsWith("NAQAA_FILE:")) {
                            fileOut.clear().append(clean.removePrefix("NAQAA_FILE:").trim())
                        }
                        if (prog in 0f..100f) {
                            onProgress((prog / 100.0).coerceIn(0.02, 0.98), "جاري سحب الصوت محلياً (${prog.toInt()}%)...")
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
                    var picked: File? = fileOut.toString().takeIf { it.isNotEmpty() }?.let { File(it) }
                        ?.takeIf { it.exists() && it.length() > 8192 }
                    if (picked == null) {
                        picked = outDir.listFiles()
                            ?.filter { it.isFile && !it.name.endsWith(".part") && it.length() > 8192 }
                            ?.maxByOrNull { it.length() }
                    }
                    if (picked != null) {
                        return mapOf(
                            "filePath" to picked.absolutePath,
                            "title" to titleOut.toString().ifBlank { "تلاوة من يوتيوب" },
                            "sizeBytes" to picked.length()
                        )
                    }
                } catch (_: Throwable) {
                    // Try next strategy chain
                }
            }
            if (allowSelfUpdate && !ytSelfUpdated) {
                ytSelfUpdated = true
                onProgress(0.02, "جاري تحديث محرك السحب المحلي تلقائياً...")
                runCatching {
                    YoutubeDL.getInstance().updateYoutubeDL(applicationContext, YoutubeDL.UpdateChannel.STABLE)
                }
                return runPass(false)
            }
            return null
        }

        return runPass(true) ?: throw IllegalStateException("تعذر سحب المقطع من يوتيوب محلياً.")
    }
}
