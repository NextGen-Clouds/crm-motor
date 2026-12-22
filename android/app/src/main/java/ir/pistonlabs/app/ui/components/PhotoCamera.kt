package ir.pistonlabs.app.ui.components

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import ir.pistonlabs.app.util.Images

/**
 * عکس گرفتن با برنامه دوربین گوشی. خروجی را صدا بزنید تا دوربین باز شود.
 *
 * چون برنامه برای اسکن بارکد اجازه CAMERA را اعلام کرده، اندروید باز کردن دوربین گوشی را هم تا وقتی این اجازه
 * داده نشده رد می‌کند (SecurityException)؛ پس اول اجازه گرفته می‌شود.
 */
@Composable
fun rememberPhotoCamera(onPhoto: (Uri) -> Unit): () -> Unit {
    val context = LocalContext.current
    var target by rememberSaveable { mutableStateOf<Uri?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok -> if (ok) target?.let(onPhoto) }

    fun open() {
        val uri = Images.newCaptureUri(context)
        target = uri
        runCatching { camera.launch(uri) }.onFailure {
            Toast.makeText(context, "برنامه دوربین باز نشد؛ عکس را از گالری انتخاب کنید.", Toast.LENGTH_LONG).show()
        }
    }

    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) open() else Toast.makeText(context, "بدون اجازه دوربین، عکس را از گالری انتخاب کنید.", Toast.LENGTH_LONG).show()
    }
    return {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) open()
        else ask.launch(Manifest.permission.CAMERA)
    }
}
