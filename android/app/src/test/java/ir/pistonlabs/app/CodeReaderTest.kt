package ir.pistonlabs.app

import com.google.zxing.BarcodeFormat
import com.google.zxing.MultiFormatWriter
import ir.pistonlabs.app.util.CodeReader
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** خواندن کد از فریم خام دوربین: با چرخش‌های مختلف گوشی و ردیف‌های پهن‌تر از تصویر (rowStride) */
class CodeReaderTest {
    private val w = 1280
    private val h = 720
    private val stride = 1344

    /** کد را در وسط فریم می‌کشد؛ [rotation] همان مقداری است که دوربین اعلام می‌کند */
    private fun frame(text: String, format: BarcodeFormat, cw: Int, ch: Int, rotation: Int): ByteArray {
        val m = MultiFormatWriter().encode(text, format, cw, ch)
        val out = ByteArray(stride * h) { 0x7f }
        fun put(x: Int, y: Int, v: Byte) { out[y * stride + x] = v }
        for (y in 0 until ch) for (x in 0 until cw) {
            val v: Byte = if (m.get(x, y)) 0x10 else 0xEB.toByte()
            val dx = x - cw / 2
            val dy = y - ch / 2
            // عکس چرخش ساعتگرد rotation
            val (fx, fy) = when (rotation) { 90 -> dy to -dx; 180 -> -dx to -dy; 270 -> -dy to dx; else -> dx to dy }
            put(w / 2 + fx, h / 2 + fy, v)
        }
        return out
    }

    @Test
    fun qrLabelInEveryRotation() {
        val url = "https://kavir-javadieh.pistonlabs.ir/b/0123456789ab/"
        for (r in listOf(0, 90, 180, 270)) {
            assertEquals("rotation $r", url, CodeReader().read(frame(url, BarcodeFormat.QR_CODE, 360, 360, r), w, h, stride, r))
        }
    }

    @Test
    fun barcodeNeedsTwoEqualReads() {
        val f = frame("6260123456786", BarcodeFormat.EAN_13, 480, 200, 90)
        val reader = CodeReader()
        assertNull(reader.read(f, w, h, stride, 90))
        assertEquals("6260123456786", reader.read(f, w, h, stride, 90))
        val code128 = frame("PST-1001", BarcodeFormat.CODE_128, 480, 160, 0)
        assertNull(reader.read(code128, w, h, stride, 0))   // کد تازه: دوباره دو بار
        assertEquals("PST-1001", reader.read(code128, w, h, stride, 0))
    }

    @Test
    fun emptyFrameIsNothing() = assertNull(CodeReader().read(ByteArray(stride * h) { 0x50 }, w, h, stride, 90))

    @Test
    fun upcAndPersianDigitsAreTheSameCode() {
        assertTrue(CodeReader.same("036000291452", "0036000291452"))
        assertTrue(CodeReader.same("۶۲۶۰۱۲۳۴۵۶۷۸۶", "6260123456786"))
        assertFalse(CodeReader.same("1001", "1002"))
        assertFalse(CodeReader.same("", ""))
    }
}
