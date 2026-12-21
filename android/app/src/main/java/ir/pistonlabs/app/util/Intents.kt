package ir.pistonlabs.app.util

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast

/** تماس، پیامک، واتساپ و اشتراک‌گذاری؛ اگر برنامه‌اش نبود پیام کوتاه می‌دهد. */
object Intents {
    private fun start(context: Context, intent: Intent, fallback: String) {
        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: ActivityNotFoundException) {
            Toast.makeText(context, fallback, Toast.LENGTH_SHORT).show()
        }
    }

    fun call(context: Context, phone: String) =
        start(context, Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone")), "برنامه تلفن پیدا نشد.")

    fun sms(context: Context, phone: String, text: String) {
        val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$phone")).putExtra("sms_body", text)
        start(context, intent, "برنامه پیامک پیدا نشد.")
    }

    /** 0912… → 98912… */
    fun whatsapp(context: Context, phone: String, text: String = "") {
        val intl = if (phone.startsWith("0")) "98" + phone.drop(1) else phone
        val url = "https://wa.me/$intl" + if (text.isNotBlank()) "?text=" + Uri.encode(text) else ""
        start(context, Intent(Intent.ACTION_VIEW, Uri.parse(url)), "واتساپ نصب نیست.")
    }

    fun share(context: Context, text: String, title: String = "فرستادن با") {
        val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
        start(context, Intent.createChooser(send, title), "برنامه‌ای برای فرستادن پیدا نشد.")
    }

    fun open(context: Context, url: String) =
        start(context, Intent(Intent.ACTION_VIEW, Uri.parse(url)), "مرورگر پیدا نشد.")
}
