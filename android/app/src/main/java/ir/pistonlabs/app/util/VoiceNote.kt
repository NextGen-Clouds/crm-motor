package ir.pistonlabs.app.util

import android.content.Context
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import android.os.SystemClock
import java.io.File

/** ضبط یادداشت صوتی کوتاه (AAC تک‌کاناله، حدود ۲۴۰ کیلوبایت در دقیقه) در پوشه موقت برنامه */
class VoiceRecorder(private val context: Context) {
    private var recorder: MediaRecorder? = null
    private var file: File? = null
    private var startedAt = 0L

    val recording get() = recorder != null
    val seconds get() = if (startedAt == 0L) 0 else ((SystemClock.elapsedRealtime() - startedAt) / 1000).toInt()

    fun start(): Boolean {
        if (recording) return true
        val target = File(context.cacheDir, "voice-rec.m4a").apply { delete() }
        val r = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(context) else @Suppress("DEPRECATION") MediaRecorder()
        return runCatching {
            r.setAudioSource(MediaRecorder.AudioSource.MIC)
            r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            r.setAudioChannels(1)
            r.setAudioSamplingRate(22_050)
            r.setAudioEncodingBitRate(32_000)
            r.setOutputFile(target.path)
            r.prepare()
            r.start()
            recorder = r
            file = target
            startedAt = SystemClock.elapsedRealtime()
        }.onFailure { runCatching { r.release() } }.isSuccess
    }

    /** فایل ضبط‌شده و مدتش؛ null اگر خیلی کوتاه بود یا ضبط خراب شد */
    fun stop(): Pair<File, Int>? {
        val r = recorder ?: return null
        val ms = SystemClock.elapsedRealtime() - startedAt
        recorder = null
        startedAt = 0L
        val ok = runCatching { r.stop() }.isSuccess
        runCatching { r.release() }
        val f = file ?: return null
        if (!ok || ms < 800 || f.length() < 200) { f.delete(); return null }
        return f to maxOf(1, Math.round(ms / 1000f))
    }

    fun cancel() { stop()?.first?.delete() }

    companion object { const val MAX_SECONDS = 180 }
}

/** پخش یک صدا در هر لحظه */
class VoicePlayer {
    private var player: MediaPlayer? = null

    fun play(file: File, onEnd: () -> Unit): Boolean {
        stop()
        val p = MediaPlayer()
        return runCatching {
            p.setDataSource(file.path)
            p.setOnCompletionListener { stop(); onEnd() }
            p.prepare()
            p.start()
            player = p
        }.onFailure { runCatching { p.release() } }.isSuccess
    }

    val position get() = runCatching { (player?.currentPosition ?: 0) / 1000f }.getOrDefault(0f)

    fun stop() {
        player?.let { runCatching { it.stop() }; runCatching { it.release() } }
        player = null
    }
}
