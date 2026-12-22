package ir.pistonlabs.app.util

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.NotFoundException
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer

/**
 * خواندن بارکد و QR از یک فریم دوربین (فقط لایه روشنایی)، روی خود گوشی و بدون اینترنت.
 * بارکد خطی باید دو بار پشت سر هم یکی خوانده شود؛ QR خودش تصحیح خطا دارد و همان بار اول قبول است.
 */
class CodeReader {
    private val reader = MultiFormatReader().apply {
        setHints(mapOf(
            DecodeHintType.POSSIBLE_FORMATS to listOf(
                BarcodeFormat.QR_CODE, BarcodeFormat.EAN_13, BarcodeFormat.EAN_8, BarcodeFormat.UPC_A, BarcodeFormat.UPC_E,
                BarcodeFormat.CODE_128, BarcodeFormat.CODE_39, BarcodeFormat.ITF),
            DecodeHintType.TRY_HARDER to true,
        ))
    }
    private var candidate = ""

    /** متن کد، یا null اگر در این فریم چیز مطمئنی نبود */
    fun read(luma: ByteArray, width: Int, height: Int, stride: Int = width, rotation: Int = 0): String? {
        val (data, w, h) = upright(luma, width, height, stride, rotation)
        val result = try {
            reader.decodeWithState(BinaryBitmap(HybridBinarizer(PlanarYUVLuminanceSource(data, w, h, 0, 0, w, h, false))))
        } catch (_: NotFoundException) {
            return null
        } catch (_: ReaderException) {
            return null
        } finally {
            reader.reset()
        }
        val text = result.text?.trim().orEmpty()
        if (text.isEmpty()) return null
        if (result.barcodeFormat == BarcodeFormat.QR_CODE) return text
        val sure = text == candidate
        candidate = text
        return if (sure) text else null
    }

    companion object {
        /** تصویر را همان‌طور که کاربر می‌بیند می‌چرخاند (دوربین گوشی معمولاً ۹۰ درجه خوابیده است) و مربع وسط را برمی‌دارد */
        fun upright(luma: ByteArray, width: Int, height: Int, stride: Int, rotation: Int): Triple<ByteArray, Int, Int> {
            val side = minOf(width, height)
            val x0 = (width - side) / 2
            val y0 = (height - side) / 2
            val out = ByteArray(side * side)
            for (y in 0 until side) {
                val row = (y0 + y) * stride + x0
                for (x in 0 until side) {
                    val target = when (((rotation % 360) + 360) % 360) {
                        90 -> x * side + (side - 1 - y)
                        180 -> (side - 1 - y) * side + (side - 1 - x)
                        270 -> (side - 1 - x) * side + y
                        else -> y * side + x
                    }
                    out[target] = luma[row + x]
                }
            }
            return Triple(out, side, side)
        }

        /** بارکد UPC دوازده‌رقمی همان EAN سیزده‌رقمی با صفر اول است */
        fun same(a: String, b: String): Boolean = norm(a).let { it.isNotEmpty() && it == norm(b) }

        private fun norm(code: String): String {
            val c = Fa.en(code).trim().lowercase()
            return if (c.length == 12 && c.all { it.isDigit() }) "0$c" else c
        }
    }
}
